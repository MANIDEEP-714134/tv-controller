#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -eq 0 ]]; then
    set -- "$PROJECT_DIR/demo.mp4" --camera 0 --loop
fi

exec "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/raspberry_pi_video_demo.py" "$@"
