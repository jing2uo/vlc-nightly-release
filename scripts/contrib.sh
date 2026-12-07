#!/usr/bin/env bash
# Sourced by build.sh. Keep dependency build flags/toolchain overrides here;
# this file's digest is part of the dependency cache compatibility key.
build_contrib() {
  local jobs=${1:?job count required}
  local SOURCE_DATE_EPOCH=$DEPS_SOURCE_DATE_EPOCH
  export SOURCE_DATE_EPOCH
  deps=/work/deps/$CACHE_KEY
  cache_hit=false
  [[ ! -f $deps/complete ]] || cache_hit=true
  export CC=gcc CXX=g++
  triplet=$(gcc -dumpmachine)
  mkdir -p "$deps/extras" /work/deps/tarballs
  if [[ ! -d $deps/contrib ]]; then
    cp -a /work/source/contrib "$deps/contrib"
    cp -a /work/source/extras/tools "$deps/extras/tools"
    # Upstream tracks only .gitignore in this directory. Source archives live
    # outside the compatibility tree; checksum/completion stamps do not.
    rm "$deps/contrib/tarballs/.gitignore"
    rmdir "$deps/contrib/tarballs"
    ln -s /work/deps/tarballs "$deps/contrib/tarballs"
  fi
  export PATH="$deps/extras/tools/build/bin:$PATH"
  if [[ $cache_hit == true ]]; then
    echo "Reusing completed contrib cache: $CACHE_KEY"
    return
  fi
  cd "$deps/extras/tools" || return
  if [[ ! -f Makefile ]]; then stage tools-bootstrap ./bootstrap; fi
  stage tools make -j"$jobs" all
  mkdir -p "$deps/contrib/linux"
  cd "$deps/contrib/linux" || return
  if [[ ! -f config.mak ]]; then
    stage contrib-bootstrap ../bootstrap --host="$triplet" --enable-sections --enable-libdsm --enable-dvdcss
  fi
  # Keep the target SDK's coherent desktop platform graph. In particular old
  # contrib GLib/X11 .pc files must not shadow Pango/Cairo's newer requirements.
  # Only packages actually detected by upstream as available in the SDK qualify.
  # Keep glslang with the SDK's shared SPIRV library so libplacebo uses matching
  # headers and libraries. Build remaining multimedia dependencies from source.
  pkg-config --exists glib-2.0 gthread-2.0 gobject-2.0 libffi pangocairo
  local system_packages
  system_packages=$(make -s -f Makefile -f - print-sdk-packages <<'MAKE'
print-sdk-packages:
	@echo $(sort $(filter glib ffi fontconfig freetype2 harfbuzz fribidi libxml2 cairo pixman pango iconv gettext xproto xcb-proto xcb xau xorg-macros pthread-stubs wayland wayland-protocols wayland-scanner vulkan-headers vulkan-loader egl opengl glslang,$(PKGS_FOUND)))
MAKE
  )
  printf 'SDK platform packages: %s\n' "$system_packages"
  # WORKAROUND(vlc 391a3bf87302): libsmb2 7.0.0 winreg-tui fails to link libtinfo.
  # Remove when upstream fixes the contrib build; keep SMB2 and security fixes.
  local smb2_rules=../src/smb2/rules.mak
  if grep -Eq '^SMB2_VERSION[[:space:]]*:=[[:space:]]*7\.0\.0[[:space:]]*$' "$smb2_rules" &&
     ! grep -Eq -- '-DENABLE_UTILS(=|:BOOL=)' "$smb2_rules" &&
     grep -Eq '^SMB2_CONF[[:space:]]*:=[[:space:]]*-DENABLE_LIBKRB5=OFF[[:space:]]*$' "$smb2_rules"; then
    sed -i '/^SMB2_CONF[[:space:]]*:=[[:space:]]*-DENABLE_LIBKRB5=OFF[[:space:]]*$/s/$/ -DENABLE_UTILS=OFF/' "$smb2_rules" || return 1
    echo 'Workaround: disabled libsmb2 7.0.0 utilities'
  fi
  stage contrib-list make "PKGS_FOUND=$system_packages" list
  stage contrib-fetch make -j"$jobs" "PKGS_FOUND=$system_packages" fetch
  stage contrib make -j"$jobs" "PKGS_FOUND=$system_packages"
  if find "$deps/contrib/$triplet" -name 'libQt6*' -print -quit | read -r _; then
    echo 'Unexpected contrib Qt library'; return 1
  fi
  touch "$deps/complete"
}
