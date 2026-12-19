#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
    --maest) set -- default maest ;;
    --all) set -- all ;;
esac
exec "${PYTHON:-python3}" "$(dirname "$0")/tag_music.py" --download "$@"
