#!/usr/bin/env bash
# Build the two edited test videos from barbell_side_heavy_5reps.mp4 (30 fps;
# rep bottoms at frames 190, 358, 576, 846, 1108). Uses the ffmpeg bundled
# with imageio-ffmpeg, so no system ffmpeg is needed.
#
#   synth_midrep_cut.mp4   5.6-34.5 s of the original: starts halfway down
#                          rep 1, so the first movement must be partial.
#   synth_long_pause.mp4   the rep-2 bottom frame (358) held for 90 frames
#                          (3 s): still 5 reps, rep 2 must contain the pause.
#
# Run from the repo root: bash evidence/make_synthetic_videos.sh
set -euo pipefail
cd "$(dirname "$0")/videos"
PY=../../backend/.venv/Scripts/python
[ -x "$PY" ] || PY=../../backend/.venv/bin/python
FF=$("$PY" -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())")
IN=barbell_side_heavy_5reps.mp4

"$FF" -y -loglevel error -ss 5.6 -to 34.5 -i "$IN" -an \
  -c:v libx264 -preset veryfast -crf 20 synth_midrep_cut.mp4
"$FF" -y -loglevel error -i "$IN" -an \
  -vf "loop=loop=90:size=1:start=358,setpts=N/FRAME_RATE/TB" \
  -c:v libx264 -preset veryfast -crf 20 synth_long_pause.mp4
echo "made synth_midrep_cut.mp4 and synth_long_pause.mp4"
