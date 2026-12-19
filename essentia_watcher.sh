#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ -n "${VENV_PATH:-}" ]]; then
    export PYTHON="$VENV_PATH/bin/python"
fi
exec "${PYTHON:-python3}" docker-entrypoint.py watch "$@"
