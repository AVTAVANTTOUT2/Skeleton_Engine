#!/bin/zsh
set -euo pipefail

PROJECT_DIR="${0:A:h}"
cd "$PROJECT_DIR"

if [[ -x .venv/bin/gesture-command ]]; then
  .venv/bin/gesture-command service-uninstall || true
  .venv/bin/gesture-command stop || true
fi

print "Service removed and daemon stopped."
print "Local data was preserved in ~/Library/Application Support/SkeletonEngine."
print "Delete that directory manually only if you also want to erase configuration and logs."
