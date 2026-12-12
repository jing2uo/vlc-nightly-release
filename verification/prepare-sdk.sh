#!/usr/bin/env bash
# Runs in the KDE SDK: build the libvlc probe and an H.264 + AAC test file.
set -euo pipefail
verify=${1:?verification source directory}
mkdir -p /app/verify/fixtures
# Literal $ORIGIN is a loader token, not a shell variable.
# shellcheck disable=SC2016
cc -std=c17 -Wall -Wextra -Werror -I/app/extra/include "$verify/probe.c" \
  -L/app/extra/lib -Wl,-rpath,'$ORIGIN/../extra/lib' -lvlc -ldl -o /app/verify/probe
ffmpeg -nostdin -y -hide_banner -loglevel error -i /app/verify/fixtures/reference.mp4 \
  -f lavfi -i 'sine=frequency=997:sample_rate=48000' -t 8 -map 0:v:0 -map 1:a:0 \
  -c:v copy -c:a aac -movflags +faststart /app/verify/fixtures/h264-aac.mp4
codecs=$(ffprobe -v error -show_entries stream=codec_name -of csv=p=0 /app/verify/fixtures/h264-aac.mp4 | paste -sd,)
[[ $codecs == h264,aac ]] || { echo "Unexpected fixture codecs: $codecs" >&2; exit 1; }
