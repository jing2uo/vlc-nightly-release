#!/usr/bin/env python3
"""Build inputs: `resolve OUT` writes inputs.json, `env INPUTS ARCH` prints shell assignments."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SOURCE = '/work/source'
sys.path.insert(0, str(ROOT / 'scripts'))
from qt_identity import release_identity, validate_inputs  # noqa: E402


def git(*args):
    return subprocess.check_output(['git', '-C', SOURCE, *args], text=True).strip()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def recipe_sha256(root=ROOT):
    """Everything that shapes the shipped bytes. Any change here rebuilds."""
    h = hashlib.sha256()
    files = [*(root / 'scripts').iterdir(), *(root / 'patches').iterdir(), root / 'container/Containerfile']
    for path in sorted(p for p in files if p.is_file() and p.suffix != '.pyc'):
        h.update(str(path.relative_to(root)).encode() + b'\0' + path.read_bytes())
    return h.hexdigest()


def series(configure_ac):
    """Release series (e.g. 4.0) from the VERSION_MAJOR/MINOR lines of configure.ac."""
    major = re.search(r'^VERSION_MAJOR=(\d+)$', configure_ac, re.M)
    minor = re.search(r'^VERSION_MINOR=(\d+)$', configure_ac, re.M)
    if not (major and minor):
        raise ValueError('configure.ac lacks VERSION_MAJOR/VERSION_MINOR')
    return f'{major[1]}.{minor[1]}'


def build_key(inputs):
    return digest([inputs['upstream_sha'], inputs['qt_identity'], inputs['recipe_sha256']])


def resolve(output):
    branch = os.environ['KDE_BRANCH']
    sha = git('rev-parse', 'HEAD')
    data = dict(
        schema=2,
        series=series(Path(SOURCE, 'configure.ac').read_text()),
        version=git('describe', '--always', 'HEAD'),
        upstream_sha=sha,
        source_url='https://code.videolan.org/videolan/vlc.git',
        source_epoch=int(git('show', '-s', '--format=%ct', 'HEAD')),
        deps_epoch=int(git('log', '-1', '--format=%ct', 'HEAD', '--', 'contrib', 'extras/tools')),
        contrib_tree=git('rev-parse', 'HEAD:contrib'),
        tools_tree=git('rev-parse', 'HEAD:extras/tools'),
        kde_branch=branch,
        sdk=f'org.kde.Sdk//{branch}',
        runtime=f'org.kde.Platform//{branch}',
        recipe_sha256=recipe_sha256(),
        recipe_commit=os.getenv('GITHUB_SHA', 'local'),
        architectures={},
        qt_abi={},
    )
    for arch in ('x86_64', 'aarch64'):
        pins = {f'{name.lower()}_commit': Path(f'/work/{name}-{arch}.commit').read_text().strip()
                for name in ('Sdk', 'Platform')}
        if not all(re.fullmatch('[0-9a-f]{64}', value) for value in pins.values()):
            raise ValueError(f'Invalid {arch} SDK/Platform commit')
        data['architectures'][arch] = pins
        data['qt_abi'][arch] = json.loads(Path(f'/work/qt-{arch}.json').read_text())
        validate_inputs(data['qt_abi'][arch], arch, pins)
    data['qt_identity'] = release_identity(data['qt_abi'])
    data['build_key'] = build_key(data)
    Path(output).write_text(json.dumps(data, indent=2) + '\n')
    print(f"Resolved VLC {data['version']} (series {data['series']}), Qt {data['qt_identity'][:16]}",
          file=sys.stderr)


def env(path, arch):
    d = json.loads(Path(path).read_text())
    pins = d['architectures'][arch]
    # Contrib output depends only on these; VLC itself is rebuilt every time.
    cache_key = digest([arch, d['sdk'], pins, d['contrib_tree'], d['tools_tree'], d['deps_epoch'],
                        hashlib.sha256((ROOT / 'scripts/contrib.sh').read_bytes()).hexdigest()])
    values = dict(VLC_SHA=d['upstream_sha'], VERSION=d['version'], SERIES=d['series'],
                  KDE_BRANCH=d['kde_branch'], SDK_COMMIT=pins['sdk_commit'],
                  RUNTIME_COMMIT=pins['platform_commit'], SOURCE_DATE_EPOCH=d['source_epoch'],
                  DEPS_SOURCE_DATE_EPOCH=d['deps_epoch'], CACHE_KEY=cache_key)
    for name, value in values.items():
        print(f'{name}={shlex.quote(str(value))}')


if __name__ == '__main__':
    mode, *args = sys.argv[1:]
    {'resolve': resolve, 'env': env}[mode](*args)
