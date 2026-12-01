#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -lt 1 ]]; then
    echo "Usage: ./run_demo.sh /path/to/video.mp4 [demo options]" >&2
    exit 2
fi

exec "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/raspberry_pi_video_demo.py" "$@"
