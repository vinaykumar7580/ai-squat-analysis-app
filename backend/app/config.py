"""Settings for the API. All can be changed with environment variables."""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
JOBS_DIR = Path(os.environ.get("JOBS_DIR", BACKEND_DIR / "jobs"))
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", BACKEND_DIR.parent / "frontend" / "dist"))

MAX_UPLOAD_MB = float(os.environ.get("MAX_UPLOAD_MB", 200))
MAX_DURATION_S = float(os.environ.get("MAX_DURATION_S", 180))
MIN_DURATION_S = 1.0
JOB_TTL_HOURS = float(os.environ.get("JOB_TTL_HOURS", 24))   # uploads are deleted after this

# Video prepared for analysis and playback: H.264 MP4, constant frame rate,
# long side at most this many pixels, rotation applied.
PREP_MAX_SIDE = 1280
PREP_MAX_FPS = 30

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
CORS_ORIGINS = [o for o in os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",") if o]
