#!/usr/bin/env python3
"""Release gate for one native archive, run against the pinned KDE Platform (not the SDK).

Extracts dist/vlc-nightly-<series>-<arch>.tar.zst into a Flatpak build directory and
checks: ELF architecture, loader paths, build-path strings, Qt private ABI, symbol
resolution of every shared object, executable dependencies, startup/version,
plugin enumeration and real H.264/AAC decoding. Writes dist/verification-<arch>.json.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import urllib.request

p = argparse.ArgumentParser()
p.add_argument('--work', type=Path, required=True)
p.add_argument('--arch', choices=['x86_64', 'aarch64'], required=True)
a = p.parse_args()
work = a.work.resolve()
arch = a.arch
root = Path(__file__).resolve().parent
lock = json.loads((work / 'inputs.json').read_text())
branch = lock['kde_branch']
dist = work / 'dist'
archive = dist / f"vlc-nightly-{lock['series']}-{arch}.tar.zst"
out = work / 'verification/results' / arch
app = work / 'verification' / f'app-{arch}'
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
checks = []

# Build paths that may legitimately stay in contrib binaries: compiled-in
# defaults that VLC never reaches or that the launcher overrides.
KNOWN_BUILD_PATHS = (
    r'etc/gnutls/config',            # GnuTLS policy; launcher sets GNUTLS_SYSTEM_PRIORITY_FILE
    r'etc',                          # libgpg-error SYSCONFDIR, unused by VLC
    r'share/libmysofa/default\.sofa',  # mysofa NULL fallback; VLC always passes its own file
)


def check(name, ok, detail=''):
    checks.append(dict(name=name, status='pass' if ok else 'fail', detail=detail))
    print(f"{'PASS' if ok else 'FAIL'}: {name}: {detail}", flush=True)
    return ok


def run(name, argv, timeout=60):
    log = out / f'{name}.log'
    with log.open('w') as f:
        f.write('$ ' + shlex.join(map(str, argv)) + '\n')
        f.flush()
        try:
            code = subprocess.run(list(map(str, argv)), stdout=f, stderr=subprocess.STDOUT, timeout=timeout).returncode
            return check(name, code == 0, f'exit={code}; log={log.name}')
        except subprocess.TimeoutExpired:
            return check(name, False, f'timeout after {timeout}s')


def fp(argv, sdk=False):
    """Run in the app directory: Platform by default, the SDK for helper tools."""
    call = ['flatpak', 'build', '--die-with-parent', '--share=network']
    if sdk:
        call += [f'--filesystem={root}:ro', f'--filesystem={runtime_root}:ro',
                 f'--filesystem={work / "inputs.json"}:ro']
    else:
        call += ['--runtime', '--readonly']
    return call + [str(app)] + list(map(str, argv))


def vlc_env(argv):
    """Same environment as the shipped launcher, for tools that load libvlc directly."""
    prefix = '/app/extra'
    env = dict(LD_LIBRARY_PATH=f'{prefix}/lib:{prefix}/lib/vlc', VLC_PLUGIN_PATH=f'{prefix}/lib/vlc/plugins',
               VLC_DATA_PATH=f'{prefix}/share/vlc', VLC_LIB_PATH=f'{prefix}/lib/vlc',
               VLC_LIBEXEC_PATH=f'{prefix}/lib/vlc', XDG_CONFIG_HOME='/tmp/vlc-config',
               XDG_DATA_HOME='/tmp/vlc-data', XDG_CACHE_HOME='/tmp/vlc-cache')
    return ['env', *(f'{k}={v}' for k, v in env.items()), *map(str, argv)]


def verify():
    global runtime_root
    for name, key in (('Sdk', 'sdk_commit'), ('Platform', 'platform_commit')):
        got = subprocess.check_output(['flatpak', 'info', '--user', '--show-commit',
                                       f'org.kde.{name}/{arch}/{branch}'], text=True).strip()
        if not check(f'{name.lower()}-pin', got == lock['architectures'][arch][key], got):
            return
    runtime_root = Path(subprocess.check_output(['flatpak', 'info', '--user', '--show-location',
                                                 f'org.kde.Platform/{arch}/{branch}'], text=True).strip()) / 'files'
    # A fresh app directory each time: earlier payloads must not mask anything.
    shutil.rmtree(app, ignore_errors=True)
    subprocess.run(['flatpak', 'build-init', f'--arch={arch}', str(app), 'org.flatpark.VLCVerify',
                    'org.kde.Sdk', 'org.kde.Platform', branch], check=True)
    files = app / 'files'
    # GNU tar refuses absolute and ../ member names by default.
    if not run('extract', ['tar', '--zstd', '--no-same-owner', '-xf', archive, '-C', files]):
        return
    check('single-extra-tree', [x.name for x in files.iterdir()] == ['extra'])

    machine = {'x86_64': 62, 'aarch64': 183}[arch]
    wrong = []
    for path in (files / 'extra').rglob('*'):
        if path.is_file() and not path.is_symlink():
            with path.open('rb') as f:
                header = f.read(20)
            if header[:4] == b'\x7fELF' and int.from_bytes(header[18:20], 'little') != machine:
                wrong.append(str(path.relative_to(files)))
    check('elf-architecture', not wrong, ', '.join(wrong[:5]))

    fixture = json.loads((root / 'fixtures.json').read_text())
    cache = work / 'verification/fixtures/reference.mp4'
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        with urllib.request.urlopen(fixture['url'], timeout=60) as response, cache.open('wb') as dest:
            shutil.copyfileobj(response, dest)
    if not check('fixture-checksum', hashlib.sha256(cache.read_bytes()).hexdigest() == fixture['sha256']):
        return
    (files / 'verify/fixtures').mkdir(parents=True)
    shutil.copy2(cache, files / 'verify/fixtures/reference.mp4')
    if not run('prepare-sdk', fp(['/bin/bash', root / 'prepare-sdk.sh', root], sdk=True), timeout=180):
        return

    if not run('elf-static', fp(['/usr/bin/python3', root / 'elf.py', '/app/extra', '/app/verify/elf.json'],
                                sdk=True), timeout=180):
        return
    elf = json.loads((files / 'verify/elf.json').read_text())
    shutil.copy2(files / 'verify/elf.json', out / 'elf.json')
    unknown = []
    for hit in elf['temporary_strings']:
        for line in hit['strings']:
            value = re.sub(r'^\[.*?\]\s*', '', line)
            if not re.fullmatch(r"/(?:work|tmp|home/runner)/\S*/(?:share|etc)(?:/\S*)?", value):
                continue  # assertion/__FILE__ text, not a runtime lookup
            if not re.fullmatch(r'/work/deps/[0-9a-f]{64}/contrib/[^/]+/(?:%s)' % '|'.join(KNOWN_BUILD_PATHS), value):
                unknown.append(f"{hit['path']}: {value}")
    check('build-path-strings', not unknown, '; '.join(unknown[:5]))

    run('qt-private-abi', fp(['/usr/bin/python3', root / 'qt_abi.py', '--payload', '/app/extra',
                              '--runtime', runtime_root, '--arch', arch, '--inputs', work / 'inputs.json',
                              '--output', '/app/verify/qt-abi.json'], sdk=True), timeout=120)

    core = sorted((files / 'extra/lib').glob('libvlccore.so.*[0-9]'))
    shared = ['/app/extra/' + x['path'] for x in elf['objects'] if x['shared']]
    run('symbol-resolution', fp(vlc_env(['/app/verify/probe', 'load',
                                         f'/app/extra/lib/{core[-1].name}', *shared])), timeout=180)
    executables = [x for x in elf['objects'] if not x['shared']]
    run('executable-dependencies', fp(vlc_env(['/bin/bash', '-ec', '; '.join(
        shlex.join([x['interpreter'], '--list', '/app/extra/' + x['path']]) for x in executables)])))
    if run('startup-version', fp(vlc_env(['/app/extra/bin/vlc', '--version']))):
        check('version-matches-inputs', lock['version'] in (out / 'startup-version.log').read_text(), lock['version'])
    run('plugin-enumeration', fp(vlc_env(['/app/extra/bin/vlc', '-I', 'dummy', '--ignore-config', '--list'])))
    run('decode-h264-aac', fp(vlc_env(['/app/verify/probe', 'decode', '/app/verify/fixtures/h264-aac.mp4'])),
        timeout=30)


runtime_root = None
try:
    if not archive.is_file():
        check('archive-present', False, str(archive))
    else:
        verify()
except Exception as error:  # report, never crash without a report
    check('verification-driver', False, repr(error))
digest = hashlib.sha256(archive.read_bytes()).hexdigest() if archive.is_file() else None
passed = bool(checks) and all(c['status'] == 'pass' for c in checks)
report = dict(architecture=arch, status='pass' if passed else 'fail', version=lock['version'],
              upstream_sha=lock['upstream_sha'], build_key=lock['build_key'], archive=archive.name,
              sha256=digest, size=archive.stat().st_size if digest else None, checks=checks)
(dist / f'verification-{arch}.json').write_text(json.dumps(report, indent=2) + '\n')
with (out / 'summary.md').open('w') as f:
    f.write(f"### {arch}: {'PASS' if passed else 'FAIL'}\n\n| Check | Result | Detail |\n|---|---|---|\n")
    for c in checks:
        f.write(f"| {c['name']} | {c['status']} | {c['detail'].replace('|', '/')} |\n")
raise SystemExit(0 if passed else 1)
