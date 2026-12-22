#!/usr/bin/env bash
# Re-downloads the test videos into evidence/videos/ (the .mp4 files are not
# committed because they are third-party content). Run from the repo root:
#   bash evidence/download_videos.sh
# Needs the backend venv (yt-dlp + imageio-ffmpeg installed).
set -euo pipefail

PY=backend/.venv/Scripts/python
[ -x "$PY" ] || PY=backend/.venv/bin/python
YTDLP="$PY -m yt_dlp"
FF=$($PY -c "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())")
OUT=evidence/videos
mkdir -p "$OUT"

# Common sample. Video-only stream: audio is not needed, and the combined/DASH
# formats return HTTP 403. Format 232 = 720p H.264 over HLS.
$YTDLP -q --ffmpeg-location "$FF" -f "232/136/bv*[height<=720]" \
  -o "$OUT/common_sample.mp4" "https://www.youtube.com/watch?v=YaXPRqUwItQ"

# Main barbell test (vertical Short)
$YTDLP -q --ffmpeg-location "$FF" -f "bv*[height<=1280][vcodec^=avc1]/bv*[height<=1280]/b" \
  -o "$OUT/barbell_side_heavy_5reps.mp4" "https://www.youtube.com/shorts/Xl0UPu31eM8"

# Unsuitable recording (legs only)
$YTDLP -q --ffmpeg-location "$FF" -f "bv*[height<=720][vcodec^=avc1]/bv*[height<=720]/b" \
  -o "$OUT/unsuitable_legs_only.mp4" "https://www.youtube.com/watch?v=Uc8ZzUfS7dE"

ls -la "$OUT"
