# VLC nightly builds

Unofficial Linux builds of VLC's development branch (`master`, currently
4.0), for x86_64 and aarch64. Not a VideoLAN release. Built for FlatPark's
[`org.videolan.VLCNightly`](https://flatpark.org/apps/org.videolan.VLCNightly/):

```sh
flatpak remote-add --user --if-not-exists flatpark https://dl.flatpark.org/flatpark.flatpakrepo
flatpak install --user flatpark org.videolan.VLCNightly
```

Report problems [here](https://github.com/jing2uo/vlc-nightly-release/issues)
first, and go to VideoLAN only with a bug you've confirmed upstream.

## Releases

Each release is tagged `<series>-<date>` (e.g. `4.0-20261212`); only the two newest
are kept. A release contains:

| File | |
|---|---|
| `vlc-nightly-<series>-<arch>.tar.zst` | the app tree, one top-level `extra/` directory meant for `/app/extra` |
| `SHA256SUMS`, `release.json` | checksums and sizes; VLC version, commit and runtime |
| `inputs.json` | every build input: VLC commit, KDE SDK/Platform commits, Qt identity |
| `verification-<arch>.json` | results of the release checks |

The series follows VLC's `configure.ac`, so when master moves to 5.0 the
assets become `vlc-nightly-5.0-*` with no change here. Verify downloads with
`sha256sum -c SHA256SUMS` and `gh attestation verify <file> --repo jing2uo/vlc-nightly-release`.

## How it's built

A daily workflow ([build.yml](.github/workflows/build.yml)) resolves its inputs and
compares them with the latest release:

- **VLC source**: current master if the latest release is 5 or more days old,
  otherwise the commit that release used.
- **Runtime**: KDE SDK/Platform 6.11 from Flathub. VLC's Qt GUI uses private Qt
  API, so a content hash of the runtime's Qt libraries, private headers, QML
  modules and plugins is part of the inputs.
- **Recipe**: everything under `scripts/`, `patches/` and `container/`.

If nothing changed, nothing is built. Otherwise both architectures are built
natively in the KDE SDK inside rootless Podman, with VLC's own contrib
dependencies (Qt and KF6 come from the runtime), then checked against the
pinned Platform ([run.py](verification/run.py)): ELF architecture and loader
paths, Qt private ABI, symbol resolution of every library and plugin, startup
and version, plugin listing and decoding an H.264/AAC file. A release is
published only when both pass. One downstream patch is applied, see
[patches/](patches/README.md).

Locally:

```sh
scripts/run-container.sh resolve           # or: resolve <vlc-commit>
scripts/run-container.sh build x86_64      # native arch only
scripts/run-container.sh verify x86_64
```

`WORK_DIR` (default `./work`) keeps the source, contrib and Flatpak caches.

## License

The build scripts are MIT ([LICENSE](LICENSE)). VLC and its dependencies keep
their own licenses, shipped in each archive under `share/licenses`.
