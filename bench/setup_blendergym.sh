#!/usr/bin/env bash
# Set up the official BlenderGym harness for BlendLoop (Spike B).
#
# What this does, in order:
#   1. Clone BlenderGym-Open (master) into ./BlenderGym-Open (gitignored, never vendored).
#   2. Patch its SSH clone URLs (git@github.com:...) to HTTPS.
#   3. Install BlenderGym's Python deps into .venv (uv-managed Python 3.10.19; no conda).
#   4. Install our own TaskSolver plug-in (bench/fireworks_plugin.py -> fireworks.py) and
#      register it in agent.py. No BlenderGym source is copied into our repo.
#   5. Download Blender 3.6.0 (macOS arm64) directly into ./infinigen/blender/ instead
#      of running the full Infinigen install. Placement/Lighting tasks only need the
#      Blender 3.6 binary, never the Infinigen Python package (see bench/SPIKE_B_NOTES.md).
#   6. Download BG_bench_data via the repo's generate_benchdata.py into ./bench_data/.
#
# Usage: bash bench/setup_blendergym.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CLONE_DIR="$REPO_ROOT/BlenderGym-Open"
VENV_PY="$REPO_ROOT/.venv/bin/python"
BLENDER_DIR="$REPO_ROOT/infinigen/blender"
BLENDER_DMG_URL="https://download.blender.org/release/Blender3.6/blender-3.6.0-macos-arm64.dmg"
BENCH_DATA_URL="https://huggingface.co/datasets/richard-guyunqi/BG_bench_data/resolve/main/bench_data.zip"
REPO_URL="https://github.com/richard-guyunqi/BlenderGym-Open.git"

log() { printf '[setup_blendergym] %s\n' "$*"; }

if [ ! -x "$VENV_PY" ]; then
  echo "error: $VENV_PY not found. Create the uv .venv (Python 3.10) first." >&2
  exit 1
fi

# 1. Clone the official repo (never copied into git; BlenderGym-Open/ is ignored).
if [ ! -d "$CLONE_DIR/.git" ]; then
  log "Cloning $REPO_URL"
  git clone --branch master "$REPO_URL" "$CLONE_DIR"
else
  log "BlenderGym-Open already cloned; leaving it in place"
fi

# 2. Patch SSH clone URLs to HTTPS inside the clone.
log "Patching SSH clone URLs to HTTPS"
perl -pi -e 's{git\@github\.com:}{https://github.com/}g' \
  "$CLONE_DIR/starter_setup.sh"

# 3. Python deps into .venv. We skip the TaskSolver setup.py install_requires
#    (torch, flash_attn, decord, bitsandbytes ...) and install the subset that
#    actually imports on macOS arm64. flash_attn/decord have no arm64 wheels and
#    are only used by unused local-model backends.
log "Installing Python dependencies into .venv"
uv pip install --python "$VENV_PY" \
  "torch==2.4.1" "torchvision==0.19.1" "transformers==4.46.1" \
  "pillow" "numpy" "tqdm" "huggingface_hub" "pyyaml" \
  "loguru==0.7.2" "bson" "requests==2.32.3" \
  "openai==1.65.4" "anthropic==0.34.0" "google-generativeai" "ollama" \
  "qwen-vl-utils" "shortuuid==1.0.11" "matplotlib==3.9.2"
uv pip install --python "$VENV_PY" --no-deps -e "$CLONE_DIR/TaskSolver"

# 4. Install our Fireworks TaskSolver plug-in into the clone + patch the clone.
log "Installing bench/fireworks_plugin.py as TaskSolver/tasksolver/fireworks.py"
cp "$REPO_ROOT/bench/fireworks_plugin.py" "$CLONE_DIR/TaskSolver/tasksolver/fireworks.py"

log "Patching clone (agent.py registration, decord guard, task list, macOS Metal)"
"$VENV_PY" - "$CLONE_DIR" <<'PYEOF'
import re
import sys
from pathlib import Path

clone = Path(sys.argv[1])

# --- agent.py: register our FireworksModel branch -------------------------
agent_path = clone / "TaskSolver" / "tasksolver" / "agent.py"
agent = agent_path.read_text()
if "from .fireworks import" not in agent:
    agent = agent.replace(
        "from .intern import *\n",
        "from .intern import *\nfrom .fireworks import *\n",
        1,
    )
branch = (
    "        elif vision_model == 'fireworks' or vision_model.startswith('fireworks-'):\n"
    "            logger.info(f\"creating Fireworks Nexus-based agent of type: {vision_model}\")\n"
    "            self.visual_interface = FireworksModel(api_key, task=task, model=vision_model)\n\n"
)
marker = "        else:\n            raise ValueError(f'{vision_model} not matched with any avalable choices.')"
if "FireworksModel(api_key" not in agent:
    if marker not in agent:
        raise SystemExit("agent.py: registration marker not found")
    agent = agent.replace(marker, branch + marker, 1)
agent_path.write_text(agent)

# --- intern.py: decord has no macOS arm64 wheel (unused local model) ------
intern_path = clone / "TaskSolver" / "tasksolver" / "intern.py"
intern = intern_path.read_text()
if "except ImportError:  # decord" not in intern:
    intern = intern.replace(
        "from decord import VideoReader, cpu\n",
        "try:\n"
        "    from decord import VideoReader, cpu\n"
        "except ImportError:  # decord has no macOS arm64 wheel; Intern model unused\n"
        "    VideoReader = None\n"
        "    cpu = None\n",
        1,
    )
intern_path.write_text(intern)

# --- inference.py: enable all five task families --------------------------
inf_path = clone / "inference.py"
inf = inf_path.read_text()
counts = {
    "geometry": 45,
    "material": 40,
    "blendshape": 75,
    "placement": 40,
    "lighting": 40,
}
block = "task_instance_count_dict = {\n" + "".join(
    "    '{}': {},\n".format(name, count) for name, count in counts.items()
) + "}"
inf_new = re.sub(
    r"task_instance_count_dict\s*=\s*\{[^}]*\}",
    block,
    inf,
    count=1,
)
if inf_new == inf and block not in inf:
    raise SystemExit("inference.py: task_instance_count_dict not found")
inf_path.write_text(inf_new)

# --- render scripts: Cycles compute_device_type CUDA -> METAL on macOS ----
# Upstream hardcodes CUDA, which is not a valid Cycles enum on macOS.
render_scripts = [
    clone / "system" / "blender_base" / "pipeline_render_script.py",
    clone / "system" / "blender_base" / "standard.py",
    clone / "bench_data" / "pipeline_render_script.py",
    clone / "bench_data" / "all_render_script.py",
]
for script in render_scripts:
    if not script.is_file():
        continue
    text = script.read_text()
    patched = text.replace("compute_device_type = 'CUDA'", "compute_device_type = 'METAL'")
    patched = patched.replace('compute_device_type = "CUDA"', 'compute_device_type = "METAL"')
    if patched != text:
        script.write_text(patched)
print("patches applied")
PYEOF

# 5. Blender 3.6.0 binary only (no Infinigen Python package install).
if [ ! -x "$BLENDER_DIR/blender" ]; then
  mkdir -p "$BLENDER_DIR"
  if [ ! -f "$BLENDER_DIR/blender-3.6.0-macos-arm64.dmg" ]; then
    log "Downloading Blender 3.6.0 macOS arm64 dmg"
    curl -L --retry 5 -C - -o "$BLENDER_DIR/blender-3.6.0-macos-arm64.dmg" "$BLENDER_DMG_URL"
  fi
  log "Extracting Blender.app from dmg"
  MOUNT_DIR="$(mktemp -d)"
  hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT_DIR" \
    "$BLENDER_DIR/blender-3.6.0-macos-arm64.dmg" >/dev/null
  cp -R "$MOUNT_DIR/Blender.app" "$BLENDER_DIR/Blender.app"
  hdiutil detach "$MOUNT_DIR" >/dev/null
  rmdir "$MOUNT_DIR"
  ln -sf "Blender.app/Contents/MacOS/Blender" "$BLENDER_DIR/blender"
else
  log "Blender 3.6 already extracted at $BLENDER_DIR/blender"
fi
# Make inference.py's default `infinigen/blender/blender` resolve inside the clone.
if [ ! -e "$CLONE_DIR/infinigen" ]; then
  ln -s ../infinigen "$CLONE_DIR/infinigen"
fi
"$BLENDER_DIR/blender" --version | head -1

# 6. Benchmark data via the repo's own generator script.
if [ ! -d "$CLONE_DIR/bench_data" ]; then
  if [ ! -f "$CLONE_DIR/bench_data.zip" ]; then
    log "Downloading BG_bench_data (bench_data.zip)"
    curl -L --retry 5 -C - -o "$CLONE_DIR/bench_data.zip" "$BENCH_DATA_URL"
  fi
  log "Unzipping bench_data and copying per-instance blender files"
  (cd "$CLONE_DIR" && "$VENV_PY" generate_benchdata.py)
else
  log "bench_data already present"
fi

log "Done. BlenderGym harness ready at $CLONE_DIR"
