#!/usr/bin/env bash
# Strip the staged payload and pack it as dist/vlc-nightly-<series>-<arch>.tar.zst.
set -euo pipefail
script_dir=$(cd "$(dirname "$0")" && pwd)
payload=${1:?} arch=${2:?} series=${3:?}
name="vlc-nightly-$series-$arch.tar.zst"
cd "${DIST_DIR:-/work/dist}"
rm -f "$name"
# Strip ELF executables and shared objects (contrib libraries and VLC plugins
# included). --strip-unneeded keeps the dynamic symbols the loader needs.
python3 - "$payload" <<'PYSTRIP'
from pathlib import Path
import subprocess
import sys

for path in sorted(Path(sys.argv[1]).rglob('*')):
    if path.is_symlink() or not path.is_file():
        continue
    with path.open('rb') as file:
        header = file.read(18)
    if header[:4] != b'\x7fELF' or len(header) < 18:
        continue
    kind = int.from_bytes(header[16:18], 'little' if header[5] == 1 else 'big')
    if kind in (2, 3):  # ET_EXEC and ET_DYN (shared objects and PIE executables).
        subprocess.run(['strip', '--strip-unneeded', str(path)], check=True)
PYSTRIP
# Stable member order, ownership and timestamps.
tar --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner \
  -C "$(dirname "$payload")" -I 'zstd -T0 -19' -cf "$name" extra
# Extract it again and check the result, not just the listing.
check=$(mktemp -d /work/extract.XXXXXX)
trap 'rm -rf "$check"' EXIT
tar --zstd -xf "$name" -C "$check" --no-same-owner
"$script_dir/sanity.sh" "$check/extra" "$arch"
ls -l "$name"
