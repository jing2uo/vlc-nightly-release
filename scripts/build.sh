#!/usr/bin/env bash
# Runs inside the KDE SDK sandbox: contrib, VLC, payload, archive.
set -euo pipefail
arch=${1:?architecture required}
# shellcheck source=/dev/null
source /work/input.env
export SOURCE_DATE_EPOCH LC_ALL=C.UTF-8 TZ=UTC
umask 022
mkdir -p /work/logs /work/dist /work/deps
exec > >(tee -a /work/logs/build.log) 2>&1
[[ $(uname -m) == "$arch" && $(gcc -dumpmachine) == "$arch"-* ]]
[[ -f /usr/manifest.json ]] || { echo 'KDE SDK sandbox is required' >&2; exit 1; }
[[ $(git -C /work/source rev-parse HEAD) == "$VLC_SHA" ]]
git -C /work/source diff --quiet HEAD -- || { echo 'Source checkout is not clean' >&2; exit 1; }
[[ $(git -C /work/source describe --always HEAD) == "$VERSION" ]]

# Downstream patches: a patch that no longer applies stops the build for review.
for patch in /recipe/patches/*.patch; do
  git -C /work/source apply --check "$patch"
  git -C /work/source apply "$patch"
done

# /usr is exclusively the KDE SDK; drop host-controlled search paths.
unset CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LIBRARY_PATH LD_LIBRARY_PATH PKG_CONFIG_PATH CMAKE_PREFIX_PATH
export PATH=/usr/bin:/bin
export PKG_CONFIG_LIBDIR="/usr/lib/$arch-linux-gnu/pkgconfig:/usr/lib/pkgconfig:/usr/share/pkgconfig"
export CMAKE_PREFIX_PATH=/usr
export CC=gcc CXX=g++
# KDE SDK names its Qt 6 qmake simply qmake; upstream accepts QMAKE6 explicitly.
export QMAKE6=/usr/bin/qmake
# Keep upstream download URLs and checksums, but bound stalled transfers.
export CURL_HOME=/work/cache/curl
mkdir -p "$CURL_HOME"
cat > "$CURL_HOME/.curlrc" <<'CURLRC'
connect-timeout = 30
max-time = 900
speed-limit = 1024
speed-time = 120
retry-max-time = 300
no-progress-meter
show-error
CURLRC
jobs=${JOBS:-2}
[[ $jobs =~ ^[1-9][0-9]*$ ]] || { echo 'JOBS must be a positive integer' >&2; exit 2; }
export CMAKE_BUILD_PARALLEL_LEVEL=$jobs CARGO_BUILD_JOBS=$jobs
{
  gcc --version
  ld --version
  "$QMAKE6" -query
  pkg-config --modversion Qt6Core Qt6Quick Qt6QuickControls2 KF6WindowSystem glib-2.0
} > /work/logs/toolchain.log
[[ $("$QMAKE6" -query QT_INSTALL_PREFIX) == /usr ]]
python3 /work/source/buildsystem/check_qml_module.py --qmake "$QMAKE6" \
  --modules QtQml.Models= QtQml.WorkerScript= QtQuick.Layouts= QtQuick.Window= QtQuick.Controls=

# Each stage logs to /work/logs/<name>.log; the tail is printed on failure.
stage() {
  local name=$1 start=$SECONDS rc=0; shift
  echo "Starting $name; full output: /work/logs/$name.log"
  "$@" > "/work/logs/$name.log" 2>&1 || rc=$?
  printf '%s\t%s\t%s\n' "$name" "$((SECONDS-start))" "$rc" >> /work/logs/durations.tsv
  if (( rc )); then tail -n 70 "/work/logs/$name.log"; return "$rc"; fi
}
stage transport-regression python3 /recipe/verification/tfo-transport-test.py /work/source
# shellcheck source=scripts/contrib.sh
source /recipe/scripts/contrib.sh
build_contrib "$jobs"
# Native SDK tools have generic names, not the aliases configure searches for.
export BUILDCC='gcc -std=gnu17' OBJCOPY=/usr/bin/objcopy
cd /work/source
stage vlc-bootstrap ./bootstrap
build=/work/vlc-build/$CACHE_KEY
rm -rf "$build"
mkdir -p "$build"
cd "$build"
# libnfs exposes its TLS dependencies in Libs.private, while VLC links the
# contrib library statically. Include the full dependency chain for NFS.
NFS_LIBS="$(PKG_CONFIG_LIBDIR="$deps/contrib/$triplet/lib/pkgconfig:$PKG_CONFIG_LIBDIR" \
  pkg-config --static --libs libnfs gnutls)"
export NFS_LIBS
# /app/extra is where Flatpak's extra-data lands the payload.
stage configure /work/source/configure --host="$triplet" --prefix=/app/extra \
  --libdir=/app/extra/lib --libexecdir=/app/extra/lib --with-contrib="$deps/contrib/$triplet" \
  --enable-qt --enable-merge-ffmpeg --enable-extra-checks \
  --disable-qt-qml-cache --disable-pipewire || { cp config.log /work/logs/config.log; exit 1; }
export LD_LIBRARY_PATH="$build/src/.libs:$build/lib/.libs"
stage vlc make -j"$jobs"
rm -rf /work/stage
mkdir -p /work/stage
stage install make install DESTDIR=/work/stage
payload=/work/stage/app/extra
find "$payload" -name '*.la' -delete
# Contrib is normally static; ship any shared outputs and runtime data it built,
# but not Qt/KF (they come from the runtime) or build-system metadata.
find "$deps/contrib/$triplet/lib" -maxdepth 1 \( -type f -o -type l \) -name '*.so*' \
  -exec cp -a -t "$payload/lib/" {} +
if [[ -d $deps/contrib/$triplet/share ]]; then
  cp -a "$deps/contrib/$triplet/share/." "$payload/share/"
fi
rm -rf "$payload/share/aclocal" "$payload/share/pkgconfig" "$payload/share/cmake"
python3 /recipe/scripts/prepare-payload.py "$payload" /work/source "$VLC_SHA"
mkdir -p "$payload/share/vlc/build" "$payload/share/licenses"
cp /work/inputs.json /work/logs/toolchain.log "$payload/share/vlc/build/"
cp -a /recipe/patches "$payload/share/vlc/build/patches"
cp /work/source/COPYING* "$payload/share/licenses/"
stage qt-abi python3 /recipe/verification/qt_abi.py --payload "$payload" \
  --runtime "$TARGET_RUNTIME_ROOT" --arch "$arch" --inputs /work/inputs.json --output /work/logs/qt-abi.json
/recipe/scripts/sanity.sh "$payload" "$arch"
stage package /recipe/scripts/package.sh "$payload" "$arch" "$SERIES"
