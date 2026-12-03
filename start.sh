#!/usr/bin/env bash
# Next Class - one-command start (macOS / Linux): ./start.sh
set -e
cd "$(dirname "$0")"
[ -x backend/.venv/bin/python ] || python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -q --disable-pip-version-check -r backend/requirements.txt
[ -f frontend/node_modules/.package-lock.json ] || (cd frontend && npm install)
(cd backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
API=$!
trap 'kill $API 2>/dev/null' EXIT
echo "Web: http://localhost:5173   API: http://localhost:8000/docs"
cd frontend && npm run dev -- --host
