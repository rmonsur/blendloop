#!/usr/bin/env bash
# Manual GitHub Pages deploy: builds the explorer and publishes it to the
# gh-pages branch (alternative to the .github/workflows/pages.yml Action).
#
# Usage:
#   site/deploy.sh                 # bench/results if present, else site/mock_results
#   site/deploy.sh <results_dir>   # explicit results directory
#
# After the first run, enable Pages once in repo Settings > Pages:
#   Build and deployment > Source: Deploy from a branch > Branch: gh-pages / (root)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
if [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
fi

if [ "$#" -ge 1 ]; then
  RESULTS="$1"
elif [ -f "$ROOT/bench/results/summary.json" ]; then
  RESULTS="$ROOT/bench/results"
else
  RESULTS="$ROOT/site/mock_results"
fi

ADDON_ARGS=()
if [ -f "$ROOT/site/addon/blendloop-addon.zip" ]; then
  :
elif [ -f "$ROOT/dist/blendloop-addon.zip" ]; then
  ADDON_ARGS=(--addon-zip "$ROOT/dist/blendloop-addon.zip")
elif [ -f "$ROOT/scripts/package_addon.py" ]; then
  "$PYTHON" "$ROOT/scripts/package_addon.py" --out "$ROOT/dist/blendloop-addon.zip"
  ADDON_ARGS=(--addon-zip "$ROOT/dist/blendloop-addon.zip")
else
  ADDON_ARGS=(--no-addon)
fi

DEMO_ARGS=()
if [ -f "$ROOT/demo/voxel_diorama/out/voxel_diorama.json" ]; then
  DEMO_ARGS=(--demo-dir "$ROOT/demo/voxel_diorama/out")
else
  DEMO_ARGS=(--no-demo)
fi

"$PYTHON" "$ROOT/site/build_site.py" "$RESULTS" "$ROOT/site/dist" "${ADDON_ARGS[@]}" "${DEMO_ARGS[@]}"
touch "$ROOT/site/dist/.nojekyll"

REMOTE_URL="$(git -C "$ROOT" remote get-url origin)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if git ls-remote --exit-code --heads "$REMOTE_URL" gh-pages >/dev/null 2>&1; then
  git clone --branch gh-pages --single-branch "$REMOTE_URL" "$TMP/gh-pages"
else
  mkdir -p "$TMP/gh-pages"
  git -C "$TMP/gh-pages" init -b gh-pages
  git -C "$TMP/gh-pages" remote add origin "$REMOTE_URL"
fi

find "$TMP/gh-pages" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
cp -R "$ROOT/site/dist/." "$TMP/gh-pages/"
git -C "$TMP/gh-pages" add -A
if git -C "$TMP/gh-pages" diff --cached --quiet; then
  echo "gh-pages is already up to date"
  exit 0
fi
git -C "$TMP/gh-pages" commit -m "deploy(site): publish results explorer"
git -C "$TMP/gh-pages" push origin gh-pages
echo "Published to the gh-pages branch. Enable Pages (Source: gh-pages branch, / root) once in repo Settings."
