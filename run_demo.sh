#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -eq 0 ]]; then
    DRIVE_URL="https://drive.google.com/file/d/1-Wssj8ZzDBbsheW1zn2z8H0kPjn0Pnoe/view?usp=sharing"
    VIDEO_PATH="$PROJECT_DIR/drive_demo.mp4"
    TEMP_VIDEO="$VIDEO_PATH.part"

    if [[ ! -s "$VIDEO_PATH" || "${REFRESH_DRIVE_VIDEO:-0}" == "1" ]]; then
        echo "Downloading the demo video from Google Drive..."
        rm -f -- "$TEMP_VIDEO"
        "$PROJECT_DIR/.venv/bin/gdown" --fuzzy "$DRIVE_URL" -O "$TEMP_VIDEO"
        if [[ ! -s "$TEMP_VIDEO" ]]; then
            echo "Google Drive download failed or produced an empty file." >&2
            exit 1
        fi
        mv -- "$TEMP_VIDEO" "$VIDEO_PATH"
    fi

    set -- "$VIDEO_PATH" --camera 0 --loop
fi

exec "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/raspberry_pi_video_demo.py" "$@"
