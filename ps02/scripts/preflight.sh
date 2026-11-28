#!/usr/bin/env bash
# Preflight check for PS-02 Ripple live demo (prints GO / NO-GO).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PY:-python3}"
if [ -x .venv/bin/python ]; then
    PY=".venv/bin/python"
elif [ -x ../.venv/bin/python ]; then
    PY="../.venv/bin/python"
fi
exec "$PY" -m ripple preflight "$@"
