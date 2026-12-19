#!/usr/bin/env bash
# S1: Official BlenderGym AI-verifier run through our Fireworks Nexus plug-in.
#
# Usage (from anywhere):
#   BLENDLOOP_FW_KEY=... bash bench/run_s1_official.sh [instances_file] [run_name]
#
# Defaults: bench/eval_instances.txt (30 pre-registered P0 instances),
# run_name "s1". The harness is pinned to the commit verified in
# bench/SPIKE_B_NOTES.md by bench/setup_blendergym.sh.
#
# Notes:
#   - inference.py has no --vlm_only flag (the upstream README is stale).
#   - --tree_dims 3x4 is the BlenderGym default (12 candidates + AI judging per
#     instance); pass a smaller value via TREE_DIMS to smoke-test.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CLONE_DIR="$REPO_ROOT/BlenderGym-Open"
VENV_BIN="$REPO_ROOT/.venv/bin"
INSTANCES_FILE="${1:-$SCRIPT_DIR/eval_instances.txt}"
RUN_NAME="${2:-s1}"
TREE_DIMS="${TREE_DIMS:-3x4}"
GENERATOR="${GENERATOR:-fireworks-auto}"
VERIFIER="${VERIFIER:-fireworks-auto}"
# Fixed reasoning-budget control across S1-S4 (see bench/PROTOCOL.md).
export BLENDLOOP_REASONING_EFFORT="${REASONING_EFFORT:-low}"

if [ -z "${BLENDLOOP_FW_KEY:-}" ]; then
  echo "error: BLENDLOOP_FW_KEY is not set (needed for the Fireworks Nexus call)" >&2
  exit 1
fi
if [ ! -d "$CLONE_DIR/.git" ] || [ ! -x "$REPO_ROOT/infinigen/blender/blender" ]; then
  echo "error: run 'bash bench/setup_blendergym.sh' first" >&2
  exit 1
fi

INSTANCE_LIST="$(grep -v '^[[:space:]]*#' "$INSTANCES_FILE" | grep -v '^[[:space:]]*$' | paste -sd, -)"
if [ -z "$INSTANCE_LIST" ]; then
  echo "error: no instances in $INSTANCES_FILE" >&2
  exit 1
fi

echo "[run_s1_official] run=$RUN_NAME tree=$TREE_DIMS generator=$GENERATOR instances=$INSTANCE_LIST"
cd "$CLONE_DIR"
PATH="$VENV_BIN:$PATH" MPLBACKEND=Agg "$VENV_BIN/python" inference.py \
  --task test \
  --instances "$INSTANCE_LIST" \
  --generator_type "$GENERATOR" \
  --verifier_type "$VERIFIER" \
  --tree_dims "$TREE_DIMS" \
  --info_saving_dir_path "info_saved/$RUN_NAME"

LATEST_METADATA="$(ls -t "$CLONE_DIR"/info_saved/"$RUN_NAME"/intermediate_metadata_*.json | head -1)"
echo "[run_s1_official] metadata: $LATEST_METADATA"
echo "[run_s1_official] evaluate with:"
echo "  cd $CLONE_DIR && PATH=$VENV_BIN:\$PATH $VENV_BIN/python evaluation.py --inference_metadata_saved_path $LATEST_METADATA"
