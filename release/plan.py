#!/usr/bin/env python3
"""Release planning against this repository's latest GitHub release.

  plan.py source            VLC commit to build ('' = current master)
  plan.py decide INPUTS     'true' when the resolved inputs differ from the latest release
  plan.py release DIR       check both verified archives, write release.json + SHA256SUMS, print the tag
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

ARCHES = ('x86_64', 'aarch64')
# A new VLC snapshot at most this often; in between, only Qt runtime or recipe
# changes rebuild the snapshot already released.
SOURCE_INTERVAL = timedelta(days=5)


def api(path):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'vlc-nightly-release'}
    if os.getenv('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    request = urllib.request.Request('https://api.github.com/' + path, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def latest(repository):
    """(release, release.json) of the latest release, or (None, None)."""
    try:
        release = api(f'repos/{repository}/releases/latest')
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None, None
        raise
    asset = next((a for a in release['assets'] if a['name'] == 'release.json'), None)
    if asset is None:
        return release, None
    with urllib.request.urlopen(asset['browser_download_url'], timeout=30) as response:
        return release, json.load(response)


def source_pin(release, data, now, event, requested=''):
    if requested:
        if not re.fullmatch('[0-9a-f]{40}', requested):
            raise ValueError('upstream_sha must be a full 40-character commit SHA')
        return requested
    if event != 'schedule' or not data or data.get('schema') != 2:
        return ''
    published = datetime.fromisoformat(release['published_at'].replace('Z', '+00:00'))
    return '' if now - published >= SOURCE_INTERVAL else data['upstream_sha']


def decide(inputs, data, force=False):
    return force or not data or data.get('build_key') != inputs['build_key']


def tag_for(series, today, existing):
    base = f'{series}-{today:%Y%m%d}'
    if base not in existing:
        return base
    n = 1
    while f'{base}.{n}' in existing:
        n += 1
    return f'{base}.{n}'


def prepare(directory, today, existing_tags, run_id='local'):
    directory = Path(directory)
    inputs = json.loads((directory / 'inputs.json').read_text())
    assets, sums = {}, []
    for arch in ARCHES:
        report = json.loads((directory / f'verification-{arch}.json').read_text())
        name = f"vlc-nightly-{inputs['series']}-{arch}.tar.zst"
        path = directory / name
        if report['status'] != 'pass':
            raise ValueError(f'{arch} verification failed')
        if report['build_key'] != inputs['build_key'] or report['archive'] != name:
            raise ValueError(f'{arch} report belongs to different inputs')
        sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
        if sha256 != report['sha256']:
            raise ValueError(f'{arch} archive differs from the verified one')
        assets[arch] = dict(name=name, sha256=sha256, size=path.stat().st_size)
        sums.append(f'{sha256}  {name}\n')
    tag = tag_for(inputs['series'], today, existing_tags)
    release = dict(schema=2, tag=tag, series=inputs['series'], version=inputs['version'],
                   upstream_sha=inputs['upstream_sha'], build_key=inputs['build_key'],
                   qt_identity=inputs['qt_identity'], runtime=inputs['runtime'],
                   recipe_commit=inputs['recipe_commit'], build_run=str(run_id), assets=assets)
    (directory / 'release.json').write_text(json.dumps(release, indent=2) + '\n')
    (directory / 'SHA256SUMS').write_text(''.join(sums))
    return tag


def main(mode, *args):
    repository = os.environ.get('GITHUB_REPOSITORY', 'jing2uo/vlc-nightly-release')
    now = datetime.now(timezone.utc)
    if mode == 'source':
        release, data = latest(repository)
        print(source_pin(release, data, now, os.getenv('GITHUB_EVENT_NAME', ''), os.getenv('PIN', '')))
    elif mode == 'decide':
        inputs = json.loads(Path(args[0]).read_text())
        _, data = latest(repository)
        print(str(decide(inputs, data, os.getenv('FORCE') == 'true')).lower())
    elif mode == 'release':
        series = json.loads((Path(args[0]) / 'inputs.json').read_text())['series']
        refs = api(f'repos/{repository}/git/matching-refs/tags/{series}-{now:%Y%m%d}')
        existing = {ref['ref'].removeprefix('refs/tags/') for ref in refs}
        print(prepare(args[0], now.date(), existing, os.getenv('GITHUB_RUN_ID', 'local')))
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(*sys.argv[1:])
