#!/usr/bin/env bash
# ShiftCall one-command start for macOS / Linux.   ./run.sh        (start the app)
#                                                  ./run.sh test   (run the test suite)
# Needs Python 3.11+ and, for the web UI build, Node.js 20.19+.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/backend"

PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  echo "[ShiftCall] Creating virtual environment..."
  $PY -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# Re-install only when requirements.txt changes
if ! cmp -s requirements.txt .venv/.req_installed 2>/dev/null; then
  echo "[ShiftCall] Installing Python packages (first run takes a few minutes)..."
  python -m pip install --upgrade pip >/dev/null
  pip install -r requirements.txt
  cp requirements.txt .venv/.req_installed
fi

if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  echo "[ShiftCall] Created .env from .env.example (demo mode; add keys later if you want)."
fi

if [ "${1:-}" = "test" ]; then
  exec python -m pytest -q
fi

if [ -f "$ROOT/frontend/package.json" ] && [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  if command -v npm >/dev/null; then
    echo "[ShiftCall] Building the web UI..."
    (cd "$ROOT/frontend" && npm ci && npm run build)
  else
    echo "[ShiftCall] Node.js not found: the API will run, but install Node 20.19+ to build the web UI."
  fi
fi

echo
echo "[ShiftCall] Starting on http://localhost:8000  (Ctrl+C to stop)"
( sleep 3; (command -v open >/dev/null && open http://localhost:8000) || (command -v xdg-open >/dev/null && xdg-open http://localhost:8000) || true ) >/dev/null 2>&1 &
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
