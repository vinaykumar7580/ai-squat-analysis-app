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

# Harder videos added after Step 5 (rep counts confirmed by eye, see
# evidence/REPS_CHECK.md).
get() {  # get <out name> <url>
  $YTDLP -q --ffmpeg-location "$FF" -f "bv*[height<=1280][vcodec^=avc1]/bv*[height<=1280]/b" \
    -o "$OUT/$1" "$2"
}
get facing_left_1rep.mp4            "https://www.youtube.com/watch?v=sXRmhSlDLRw"  # clean, lifter faces left
get rack_occluded_225lb_5reps.mp4   "https://www.youtube.com/watch?v=Guijz7yhJtA"  # plate hides head+torso at the bottom
get paused_backlit_3reps.mp4        "https://www.youtube.com/watch?v=Yb-L5XW-ZVI"  # paused reps, strong backlight, bag in view
get rack_cluttered_80kg_5reps.mp4   "https://www.youtube.com/watch?v=8xxdbR72Tl8"  # selfie, walk-in, unrack, rack parts

# Edited copies of the main video (mid-rep start, 3 s pause)
bash evidence/make_synthetic_videos.sh

ls -la "$OUT"
