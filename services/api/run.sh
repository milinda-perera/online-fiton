#!/bin/sh
# Development only: API + dashboard on http://localhost:8000 and two workers (garment check, try-on simulation). Ctrl-C stops all.
cd "$(dirname "$0")" || exit 1
.venv/bin/python worker.py digitize & W=$!
.venv/bin/python worker.py preview & V=$!
trap 'kill $W $V 2>/dev/null' EXIT INT TERM
.venv/bin/uvicorn app:app --host 127.0.0.1 --port "${PORT:-8000}"
