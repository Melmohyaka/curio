#!/usr/bin/env bash
# One-command start for macOS/Linux: creates a virtualenv on first run, then serves on the LAN.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install --quiet -r requirements.txt
fi
exec .venv/bin/python app.py
