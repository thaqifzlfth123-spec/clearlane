#!/usr/bin/env bash
# One-step start on macOS / Linux: creates a virtualenv, installs, runs.
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
python -m clearlane.server
