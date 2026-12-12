#!/usr/bin/env bash
# Run scripts/environment.sh (resolve | build | verify) in the rootless builder container.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=${WORK_DIR:-$root/work}
mkdir -p "$work"
work=$(cd "$work" && pwd)
podman build -t localhost/vlc-nightly-builder -f "$root/container/Containerfile" "$root/container"
# Bubblewrap's proc mount needs an unmasked parent proc. On Fedora SELinux
# also denies that nested mount; disable labels for this one rootless container.
# Keep seccomp, namespaces and capability drops.
exec podman run --rm --userns=keep-id --cap-drop=ALL \
  --security-opt 'unmask=/proc/*' --security-opt label=disable \
  --volume "$root:/recipe:ro" --volume "$work:/work" \
  --env KDE_BRANCH="${KDE_BRANCH:-6.11}" --env JOBS="${JOBS:-2}" \
  --env GITHUB_SHA="${GITHUB_SHA:-local}" \
  localhost/vlc-nightly-builder "$@"
