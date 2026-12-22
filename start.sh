#!/usr/bin/env bash
# Starts Squat Check on this computer: one server, one port, frontend included.
# Run from the repo root (Git Bash on Windows, or any bash on macOS/Linux):
#   bash start.sh            # set up whatever is missing, then start
#   bash start.sh --rebuild  # also rebuild the frontend
#   PORT=9000 bash start.sh
# Then open http://localhost:${PORT:-8000}
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(pwd)
PORT=${PORT:-8000}

say() { printf '\n== %s\n' "$*"; }

# 1. Python environment
if [ -x backend/.venv/Scripts/python ]; then PY=backend/.venv/Scripts/python
elif [ -x backend/.venv/bin/python ]; then PY=backend/.venv/bin/python
else
  say "Creating the Python environment (first run only)"
  BASE_PY=$(command -v python3 || command -v python || command -v py) || { echo "Python 3.12 is needed: https://www.python.org/downloads/"; exit 1; }
  "$BASE_PY" -m venv backend/.venv
  if [ -x backend/.venv/Scripts/python ]; then PY=backend/.venv/Scripts/python; else PY=backend/.venv/bin/python; fi
  "$PY" -m pip install --upgrade pip -q
  "$PY" -m pip install -r backend/requirements.txt
fi
PY="$ROOT/$PY"

# 2. Pose models (~92 MB, not in git)
if [ ! -f backend/models/rtmpose/rtmpose_m_halpe26_256x192.onnx ] || [ ! -f backend/models/rtmpose/yolox_s_humanart.onnx ]; then
  say "Downloading the pose models (first run only)"
  PYTHON="$PY" bash backend/models/download_models.sh
fi

# 3. Frontend build (served by the backend at /)
if [ ! -f frontend/dist/index.html ] || [ "${1:-}" = "--rebuild" ]; then
  command -v npm >/dev/null || { echo "Node.js is needed to build the frontend: https://nodejs.org/"; exit 1; }
  say "Building the frontend"
  (cd frontend && { [ -d node_modules ] || npm ci; } && npm run build)
fi

# 4. AI feedback key (optional)
if [ ! -f backend/.env ] || ! grep -qE '^GEMINI_API_KEY=.+' backend/.env; then
  say "No GEMINI_API_KEY in backend/.env: feedback text will come from the rules document (copy backend/.env.example to set one)"
fi

say "Starting on http://localhost:$PORT  (Ctrl+C to stop)"
cd backend
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
