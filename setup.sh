#!/usr/bin/env bash
# Create a local venv with the deps z2mbind.py needs.
# Safe: only touches ./.venv, makes no network/z2m changes beyond pip install.
set -euo pipefail
cd "$(dirname "$0")"

python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install paho-mqtt pyyaml

echo
echo "Done. Run e.g.:"
echo "  ./.venv/bin/python z2mbind.py list"
echo "  ./.venv/bin/python z2mbind.py preset kitchen --dry-run"
