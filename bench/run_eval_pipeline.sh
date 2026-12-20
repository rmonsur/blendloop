#!/usr/bin/env bash
# Pre-registered eval pipeline (resumable; stops cleanly on 429/pause).
#
# Usage (from repo root, after `set -a; . ./.env.local; set +a`):
#   bash bench/run_eval_pipeline.sh [results_dir] [steps]
#   steps: comma list of s2b,s2a,s1,s3,s4,heldout,evaluate,summarize (default all)
#
# Every step is resumable: run_loop.py skips existing instances unless
# --force; S1 runs per instance and skips instances that already produced a
# metadata JSON with proposals; evaluate/summarize are idempotent.
set -uo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CLONE_DIR="$REPO_ROOT/BlenderGym-Open"
RESULTS_DIR="${1:-$REPO_ROOT/bench/results}"
mkdir -p "$RESULTS_DIR"
RESULTS_DIR="$(cd "$RESULTS_DIR" && pwd)"
STEPS="${2:-s2b,s2a,s1,s3,s4,heldout,evaluate,summarize}"
BLENDER="$REPO_ROOT/infinigen/blender/blender"
VENV_BIN="$REPO_ROOT/.venv/bin"
INSTANCES_FILE="$SCRIPT_DIR/eval_instances.txt"
BUDGET="${BUDGET:-60}"
EVAL_RENDER_DIR="$CLONE_DIR/eval_renders/blendloop_results"
# Logs contain model I/O and upstream error bodies: private 0700 dir, 0600
# files (umask 077 above). Default lives under the results dir; EVAL_LOG_DIR
# may override. Both paths are validated identically and unconditionally:
# no symlink components, directory owned by this user, chmod 700 must succeed.
mkdir -p "$RESULTS_DIR" || exit 1
LOG_DIR="${EVAL_LOG_DIR:-$RESULTS_DIR/logs}"
case "$LOG_DIR" in
  /*) LOG_ABS="$LOG_DIR" ;;
  *) LOG_ABS="$PWD/$LOG_DIR" ;;
esac
COMPONENT_PATH=""
_old_ifs="$IFS"
IFS='/'
for _part in $LOG_ABS; do
  [ -z "$_part" ] && continue
  COMPONENT_PATH="$COMPONENT_PATH/$_part"
  if [ -L "$COMPONENT_PATH" ]; then
    echo "error: symlink component in log path: $COMPONENT_PATH" >&2
    exit 1
  fi
done
IFS="$_old_ifs"
if [ ! -e "$LOG_ABS" ]; then
  mkdir -p "$LOG_ABS" || { echo "error: cannot create log dir: $LOG_ABS" >&2; exit 1; }
fi
if [ -L "$LOG_ABS" ] || [ ! -d "$LOG_ABS" ]; then
  echo "error: log dir must be a non-symlink directory: $LOG_ABS" >&2
  exit 1
fi
if [ "$(stat -f %u "$LOG_ABS" 2>/dev/null)" != "$(id -u)" ]; then
  echo "error: log dir is not owned by uid $(id -u): $LOG_ABS" >&2
  exit 1
fi
chmod 700 "$LOG_ABS" || { echo "error: cannot chmod 700 log dir: $LOG_ABS" >&2; exit 1; }
LOG_RESOLVED="$(cd "$LOG_ABS" && pwd -P)" || { echo "error: cannot resolve log dir" >&2; exit 1; }
if [ "$LOG_RESOLVED" != "$LOG_ABS" ]; then
  echo "error: log dir resolves through a symlink: $LOG_ABS -> $LOG_RESOLVED" >&2
  exit 1
fi
LOG_DIR="$LOG_ABS"

log() { printf '[eval %s] %s\n' "$(date +%H:%M:%S)" "$*"; }
wants() { case ",$STEPS," in *",$1,"*) return 0;; *) return 1;; esac; }

if [ -z "${BLENDLOOP_FW_KEY:-}" ]; then
  echo "error: source .env.local first (BLENDLOOP_FW_KEY not set)" >&2
  exit 1
fi
export BLENDLOOP_REASONING_EFFORT="${BLENDLOOP_REASONING_EFFORT:-low}"
export MPLBACKEND=Agg

FORCE_SYSTEMS="${FORCE_SYSTEMS:-}"
SYSTEM_RETRIES="${SYSTEM_RETRIES:-3}"
RETRY_DELAY_S="${RETRY_DELAY_S:-20}"
run_system() {
  local system="$1"
  local force_flag=""
  case ",$FORCE_SYSTEMS," in *",$system,"*) force_flag="--force" ;; esac
  local attempt=1
  local code=1
  while [ "$attempt" -le "$SYSTEM_RETRIES" ]; do
    log "system $system start${force_flag:+ (force)} attempt=$attempt"
    "$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python "$REPO_ROOT/bench/run_loop.py" -- \
      --system "$system" --instances "@$INSTANCES_FILE" \
      --results-dir "$RESULTS_DIR" --bench-data "$CLONE_DIR/bench_data" \
      --budget "$BUDGET" $force_flag > "$LOG_DIR/$system.log" 2>&1
    code=$?
    if [ "$code" -eq 0 ]; then break; fi
    if [ "$code" -eq 2 ]; then
      log "rate limited/paused during $system; stopping pipeline cleanly"
      exit 2
    fi
    force_flag=""
    attempt=$((attempt + 1))
    if [ "$attempt" -le "$SYSTEM_RETRIES" ]; then
      log "system $system failed (exit $code); resuming in ${RETRY_DELAY_S}s"
      sleep "$RETRY_DELAY_S"
    fi
  done
  log "system $system exit=$code"
  if [ "$code" -ne 0 ]; then
    log "system $system failed (exit $code) after $SYSTEM_RETRIES attempts; see $LOG_DIR/$system.log"
    exit "$code"
  fi
}

if wants s2b; then run_system S2b; fi
if wants s2a; then run_system S2a; fi
if wants s1; then
  log "S1 official start"
  mkdir -p "$CLONE_DIR/info_saved/s1"
  while IFS= read -r blender_id; do
    case "$blender_id" in ''|'#'*) continue;; esac
    run_dir="$CLONE_DIR/info_saved/s1/$blender_id"
    # Resume: skip instances that already produced proposals, or that were
    # classified as a normal zero-proposal miss (marker file).
    if [ -f "$run_dir/zero_proposal.marker" ]; then
      log "S1 skip $blender_id (recorded zero-proposal miss)"
      continue
    fi
    if [ -f "$run_dir/outcome" ] && [ "$(cat "$run_dir/outcome")" = "ok" ]; then
      log "S1 skip $blender_id (already has proposals)"
      continue
    fi
    mkdir -p "$run_dir"
    log "S1 instance $blender_id"
    (cd "$CLONE_DIR" && PATH="$VENV_BIN:$PATH" "$VENV_BIN/python" inference.py \
      --task test --instances "$blender_id" \
      --generator_type fireworks-auto --verifier_type fireworks-auto \
      --tree_dims 3x4 --info_saving_dir_path "info_saved/s1/$blender_id") \
      > "$LOG_DIR/s1_$blender_id.log" 2>&1
    code=$?
    if [ "$code" -ne 0 ]; then
      log "S1 instance $blender_id failed (exit $code); stopping"
      exit "$code"
    fi
    outcome="$(cd "$REPO_ROOT" && "$VENV_BIN/python" -m bench.s1_outcome "$run_dir" "$LOG_DIR/s1_$blender_id.log" 2>/dev/null || echo unknown)"
    echo "$outcome" > "$run_dir/outcome"
    case "$outcome" in
      ok)
        log "S1 instance $blender_id ok"
        ;;
      zero_proposal)
        # Legitimate S1 miss: no edits means the start scene is scored.
        touch "$run_dir/zero_proposal.marker"
        log "S1 instance $blender_id zero proposals (recorded as miss; continuing)"
        ;;
      *)
        log "S1 instance $blender_id rate limited/paused (outcome=$outcome); stopping"
        exit 3
        ;;
    esac
  done < "$INSTANCES_FILE"
  log "S1 official done"
fi

if wants s3; then run_system S3; fi
if wants s4; then run_system S4; fi

if wants heldout; then
  log "B6 held-out start"
  "$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python "$REPO_ROOT/bench/heldout_view.py" -- \
    --results-dir "$RESULTS_DIR" > "$LOG_DIR/heldout.log" 2>&1
  log "B6 held-out exit=$?"
fi

if wants evaluate; then
  log "export metadata + evaluation.py start"
  "$VENV_BIN/python" - "$REPO_ROOT" "$RESULTS_DIR" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from bench.export_metadata import export_from_results_dir
meta = export_from_results_dir(sys.argv[2], selected_only=True)
print("metadata instances:", sum(len(v) for k, v in meta.items() if isinstance(v, dict) and k not in ("output_dir_name", "generator_type", "verifier_type", "tree_dims")))
PY
  (cd "$CLONE_DIR" && PATH="$VENV_BIN:$PATH" "$VENV_BIN/python" evaluation.py \
    --inference_metadata_saved_path "$RESULTS_DIR/official_metadata.json" \
    --eval_render_save_dir "$EVAL_RENDER_DIR") > "$LOG_DIR/evaluation.log" 2>&1
  log "evaluation.py (S2) exit=$?"
  # S1: build official metadata from info_saved/s1, merge S1 B2, evaluate B1.
  "$VENV_BIN/python" -m bench.merge_s1 --results-dir "$RESULTS_DIR" \
    --clone-dir "$CLONE_DIR" --bench-data "$CLONE_DIR/bench_data" \
    --logs-dir "$LOG_DIR" >> "$LOG_DIR/s1_merge.log" 2>&1
  log "merge_s1 exit=$?"
  if [ -f "$RESULTS_DIR/s1_official_metadata.json" ]; then
    (cd "$CLONE_DIR" && PATH="$VENV_BIN:$PATH" "$VENV_BIN/python" evaluation.py \
      --inference_metadata_saved_path "$RESULTS_DIR/s1_official_metadata.json" \
      --eval_render_save_dir "$CLONE_DIR/eval_renders/outputs_s1") > "$LOG_DIR/evaluation_s1.log" 2>&1
    log "evaluation.py (S1) exit=$?"
  fi
fi

if wants summarize; then
  log "summarize start"
  "$VENV_BIN/python" "$REPO_ROOT/bench/summarize.py" "$RESULTS_DIR" \
    --eval-dir "$EVAL_RENDER_DIR" \
    --s1-eval-dir "$CLONE_DIR/eval_renders/outputs_s1" >> "$LOG_DIR/summarize.log" 2>&1
  log "summarize exit=$?"
fi

log "pipeline steps complete: $STEPS"
