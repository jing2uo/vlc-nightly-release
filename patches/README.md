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
