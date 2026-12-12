#!/usr/bin/env bash
# Container entry point: resolve [sha] | build <arch> | verify <arch>.
set -euo pipefail
# shellcheck source=scripts/download-retry.sh
source /recipe/scripts/download-retry.sh
mkdir -p /work/logs /work/cache
umask 022
mode=${1:?resolve, build or verify}
shift
retry_download flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo

# Check out a commit on VLC master with full history: git describe needs the tags.
checkout() {
  if [[ ! -d /work/source/.git ]]; then
    git clone --filter=blob:none --no-checkout https://code.videolan.org/videolan/vlc.git /work/source
  fi
  git -C /work/source fetch --tags origin master
  local sha=${1:-$(git -C /work/source rev-parse FETCH_HEAD)}
  [[ $sha =~ ^[0-9a-f]{40}$ ]] || { echo "Not a full commit SHA: $sha" >&2; exit 2; }
  git -C /work/source merge-base --is-ancestor "$sha" origin/master
  # A previous build leaves patched and regenerated tracked files behind.
  git -C /work/source reset --quiet --hard
  git -C /work/source checkout --quiet --detach "$sha"
}

if [[ $mode == resolve ]]; then
  checkout "${1:-}"
  for arch in x86_64 aarch64; do
    for component in Sdk Platform; do
      flatpak remote-info --user --arch="$arch" --show-commit flathub "org.kde.$component//$KDE_BRANCH" \
        > "/work/$component-$arch.commit"
    done
    python3 /recipe/scripts/qt_identity.py --repo "$XDG_DATA_HOME/flatpak/repo" --arch "$arch" \
      --sdk "$(cat "/work/Sdk-$arch.commit")" --platform "$(cat "/work/Platform-$arch.commit")" \
      --pull --output "/work/qt-$arch.json"
  done
  exec python3 /recipe/scripts/inputs.py resolve /work/inputs.json
fi

arch=${1:?architecture required}
[[ $(uname -m) == "$arch" ]] || { echo "Native architecture mismatch" >&2; exit 1; }
python3 /recipe/scripts/inputs.py env /work/inputs.json "$arch" > /work/input.env
# shellcheck source=/dev/null
source /work/input.env
for component in Sdk Platform; do
  ref="org.kde.$component/$arch/$KDE_BRANCH"
  if [[ $component == Sdk ]]; then commit=$SDK_COMMIT; else commit=$RUNTIME_COMMIT; fi
  if ! flatpak info --user "$ref" >/dev/null 2>&1; then
    retry_download flatpak install --user --noninteractive --assumeyes --no-related flathub "$ref"
  fi
  if [[ $(flatpak info --user --show-commit "$ref") != "$commit" ]]; then
    retry_download flatpak update --user --noninteractive --assumeyes --no-related --commit="$commit" "$ref"
  fi
  [[ $(flatpak info --user --show-commit "$ref") == "$commit" ]]
done
runtime_root=$(flatpak info --user --show-location "org.kde.Platform/$arch/$KDE_BRANCH")/files

if [[ $mode == verify ]]; then
  exec python3 /recipe/verification/run.py --work /work --arch "$arch"
fi
[[ $mode == build ]] || { echo "Expected resolve, build or verify" >&2; exit 2; }
checkout "$VLC_SHA"
python3 /recipe/scripts/qt_identity.py --repo "$XDG_DATA_HOME/flatpak/repo" \
  --arch "$arch" --sdk "$SDK_COMMIT" --platform "$RUNTIME_COMMIT" \
  --check-inputs /work/inputs.json --output /work/logs/qt-deployed.json
if [[ ! -f /work/sandbox/metadata ]]; then
  flatpak build-init --arch="$arch" /work/sandbox org.flatpark.VLCBuild org.kde.Sdk org.kde.Platform "$KDE_BRANCH"
fi
# Compilers, headers and Qt come only from the KDE SDK sandbox; the Platform is
# mounted read-only for the Qt ABI check against the runtime users will get.
exec flatpak build --die-with-parent --share=network --filesystem=/work \
  --filesystem="$runtime_root:ro" \
  --filesystem=/recipe:ro --env=TARGET_RUNTIME_ROOT="$runtime_root" --env=JOBS="${JOBS:-2}" \
  /work/sandbox /bin/bash /recipe/scripts/build.sh "$arch"
