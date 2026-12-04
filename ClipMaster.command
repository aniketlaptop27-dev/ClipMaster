#!/bin/bash
# macOS / Linux launcher: double-click (macOS) or run ./ClipMaster.command
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "Install FFmpeg first (macOS: brew install ffmpeg)"; read; exit 1; }
if [ ! -x .venv/bin/python ]; then
  echo "First run: setting up ClipMaster (one time)..."
  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt || { echo "Install failed"; read; exit 1; }
fi
.venv/bin/pip install -q -r requirements.txt
.venv/bin/python app.py
