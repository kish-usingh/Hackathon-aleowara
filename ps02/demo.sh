#!/usr/bin/env bash
# One-command demo launcher for PS-02 Ripple: ensures venv, runs preflight, starts Streamlit.
set -euo pipefail
cd "$(dirname "$0")"

if [ -x .venv/bin/python ]; then
    PY=".venv/bin/python"
elif [ -x ../.venv/bin/python ]; then
    PY="../.venv/bin/python"
else
    echo "Creating virtual environment in .venv ..."
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    PY=".venv/bin/python"
fi

echo "== Running preflight check =="
"$PY" -m ripple preflight

echo ""
echo "== Starting Ripple workspace UI on http://localhost:8501 =="
exec "$PY" -m streamlit run app.py
