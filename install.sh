#!/bin/zsh
set -euo pipefail

PROJECT_DIR="${0:A:h}"
cd "$PROJECT_DIR"

if command -v uv >/dev/null 2>&1; then
  uv sync --locked --python 3.12
else
  PYTHON_BIN=""
  for candidate in python3.12 python3.11; do
    if command -v "$candidate" >/dev/null 2>&1; then
      PYTHON_BIN="$candidate"
      break
    fi
  done
  if [[ -z "$PYTHON_BIN" ]]; then
    print -u2 "Python 3.11 or 3.12 is required. Install it, or install uv from https://docs.astral.sh/uv/."
    exit 1
  fi
  "$PYTHON_BIN" -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/pip install -e .
fi

if ! command -v npm >/dev/null 2>&1; then
  print -u2 "Node.js/npm is required to build the dashboard."
  exit 1
fi

npm --prefix frontend run build
.venv/bin/gesture-command config show >/dev/null
.venv/bin/gesture-command model-install

if [[ "${1:-}" == "--service" ]]; then
  .venv/bin/gesture-command service-install
fi

print ""
print "Skeleton Engine is installed."
print "1. System Settings > Privacy & Security > Camera: allow the Python/Terminal app used here."
print "2. System Settings > Privacy & Security > Accessibility: allow it for input control."
print "3. Run: .venv/bin/gesture-command doctor"
print "4. Start: .venv/bin/gesture-command start"
print "5. Dashboard: http://127.0.0.1:8765"
print "Use './install.sh --service' to install the per-user LaunchAgent."
