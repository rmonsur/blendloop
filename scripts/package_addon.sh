#!/usr/bin/env bash
# Build dist/blendloop-addon.zip for Blender:
#   Edit > Preferences > Add-ons > Install from Disk...
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi
exec "$PYTHON" "$ROOT/scripts/package_addon.py" "$@"
