#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if [[ "$(uname -m)" != "aarch64" ]]; then
    echo "This install expects 64-bit Raspberry Pi OS (aarch64)." >&2
    echo "Detected: $(uname -m)" >&2
    exit 1
fi

sudo apt update
sudo apt install -y python3-venv libgl1 libglib2.0-0 git-lfs
git lfs install
git lfs pull
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo "Setup complete. Run: ./run_demo.sh /path/to/video.mp4 --camera 0 --loop"
