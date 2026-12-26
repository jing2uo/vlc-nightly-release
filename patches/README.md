# Downstream patches

Every `*.patch` here is applied with `git apply` on top of the pinned VLC
commit. If a patch stops applying, the build fails and the patch needs review;
nothing is applied with fuzz. The patches are also shipped inside each archive
under `share/vlc/build/patches`.

## vlc-tfo-eacces.patch

In the Flatpak sandbox `sendmsg(..., MSG_FASTOPEN)` can fail with `EACCES`, and
VLC's HTTP transport then closed the socket instead of falling back, so HTTP
MP4 and HLS playback broke. `vlc_tls_ConnectWrite()` in `src/network/stream.c`
now treats `EACCES` like `EOPNOTSUPP`: it connects normally and writes. Partial
sends and `EINPROGRESS` are unchanged, and a normal TCP permission denial still
fails. No sandbox permission is widened. Not (yet) upstream.

`verification/tfo-transport-test.py` compiles the patched functions in the KDE
SDK during every build and checks Fast Open success, partial writes,
`EINPROGRESS`, `EOPNOTSUPP`, `EACCES` recovery, TCP denial and that no payload
is sent twice.

## vlc-wayland-pointer-warp.patch

Wayland 1.25 added the `warp` event to `wl_pointer`, and the KDE 6.12 SDK
(freedesktop 26.08) ships 1.26. `modules/video_output/wayland/input.c` leaves
the new member of `pointer_cbs` uninitialized, which `--enable-extra-checks`
turns into an error (`-Werror=missing-field-initializers`). The patch sets it
to `NULL` behind `WL_POINTER_WARP_SINCE_VERSION`, as upstream already does for
`axis_value120` and `axis_relative_direction`. The handler is never called:
VLC binds `wl_seat` at version 5 at most, and `warp` needs version 10. Not
(yet) upstream.
