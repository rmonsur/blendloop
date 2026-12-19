#!/usr/bin/env bash
# Set up the official BlenderGym harness for BlendLoop (Spike B).
#
# What this does, in order:
#   1. Clone BlenderGym-Open into ./BlenderGym-Open (gitignored, never vendored)
#      and pin it to the exact commit verified in bench/SPIKE_B_NOTES.md.
#   2. Patch its SSH clone URLs (git@github.com:...) to HTTPS.
#   3. Install BlenderGym's Python deps into .venv (uv-managed Python 3.10.19; no conda).
#   4. Copy our own TaskSolver plug-in (bench/fireworks_plugin.py -> fireworks.py).
#   5. Download Blender 3.6.0 (macOS arm64, SHA-256 pinned) directly into
#      ./infinigen/blender/ instead of running the full Infinigen install.
#      Placement/Lighting tasks only need the Blender 3.6 binary, never the
#      Infinigen Python package (see bench/SPIKE_B_NOTES.md).
#   6. Download BG_bench_data (SHA-256 pinned) via the repo's generate_benchdata.py
#      into ./bench_data/.
#   7. Patch the clone (agent.py registration, decord guard, task list, macOS
#      Metal, hardened blender_step flags).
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

# Pinned, verified supply-chain constants (see bench/SPIKE_B_NOTES.md).
BLENDERGYM_COMMIT="67c8b48bf8c548c701b6873db6fcc6527d756385"
BLENDER_DMG_SHA256="ab4e1793343b3d22d7481d30d7f2817b7eb19c9dbdc505db3765336545746e63"
BENCH_DATA_SHA256="119e94735c7b9f68aa75e4870d18581f3fe3a736fbb8b0d07589e972230e2bf2"

log() { printf '[setup_blendergym] %s\n' "$*"; }

verify_sha256() {
  local file="$1" expected="$2" label="$3" actual
  actual="$(shasum -a 256 "$file" | awk '{print $1}')"
  if [ "$actual" != "$expected" ]; then
    echo "error: $label SHA-256 mismatch for $file" >&2
    echo "  expected: $expected" >&2
    echo "  actual:   $actual" >&2
    return 1
  fi
  log "$label SHA-256 verified ($actual)"
}

if [ ! -x "$VENV_PY" ]; then
  echo "error: $VENV_PY not found. Create the uv .venv (Python 3.10) first." >&2
  exit 1
fi

# 1. Clone the official repo (never copied into git; BlenderGym-Open/ is ignored)
#    and pin it to the exact commit this harness was verified against.
if [ ! -d "$CLONE_DIR/.git" ]; then
  log "Cloning $REPO_URL"
  git clone --branch master "$REPO_URL" "$CLONE_DIR"
else
  log "BlenderGym-Open already cloned"
fi
log "Pinning BlenderGym-Open to commit $BLENDERGYM_COMMIT"
if ! git -C "$CLONE_DIR" cat-file -e "$BLENDERGYM_COMMIT^{commit}" 2>/dev/null; then
  git -C "$CLONE_DIR" fetch origin master
fi
if ! git -C "$CLONE_DIR" cat-file -e "$BLENDERGYM_COMMIT^{commit}" 2>/dev/null; then
  echo "error: pinned commit $BLENDERGYM_COMMIT is not available from origin" >&2
  exit 1
fi
git -C "$CLONE_DIR" checkout --detach --quiet "$BLENDERGYM_COMMIT"
ACTUAL_COMMIT="$(git -C "$CLONE_DIR" rev-parse HEAD)"
if [ "$ACTUAL_COMMIT" != "$BLENDERGYM_COMMIT" ]; then
  echo "error: could not pin BlenderGym-Open to $BLENDERGYM_COMMIT (HEAD=$ACTUAL_COMMIT)" >&2
  exit 1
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

# 4. Install our Fireworks TaskSolver plug-in into the clone.
log "Installing bench/fireworks_plugin.py as TaskSolver/tasksolver/fireworks.py"
cp "$REPO_ROOT/bench/fireworks_plugin.py" "$CLONE_DIR/TaskSolver/tasksolver/fireworks.py"

# 5. Blender 3.6.0 binary only (no Infinigen Python package install).
BLENDER_DMG="$BLENDER_DIR/blender-3.6.0-macos-arm64.dmg"
if [ ! -x "$BLENDER_DIR/blender" ]; then
  mkdir -p "$BLENDER_DIR"
  if [ ! -f "$BLENDER_DMG" ]; then
    log "Downloading Blender 3.6.0 macOS arm64 dmg"
    curl -fL --retry 5 -o "$BLENDER_DMG" "$BLENDER_DMG_URL"
  fi
  verify_sha256 "$BLENDER_DMG" "$BLENDER_DMG_SHA256" "Blender 3.6.0 dmg"
  log "Extracting Blender.app from dmg"
  MOUNT_DIR="$(mktemp -d)"
  hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT_DIR" "$BLENDER_DMG" >/dev/null
  cp -R "$MOUNT_DIR/Blender.app" "$BLENDER_DIR/Blender.app"
  hdiutil detach "$MOUNT_DIR" >/dev/null
  rmdir "$MOUNT_DIR"
  # Wrapper (not a symlink): Blender resolves its bundle resources from argv[0].
  cat > "$BLENDER_DIR/blender" <<'WRAPPER'
#!/bin/sh
DIR="$(cd "$(dirname "$0")" && pwd)"
exec "$DIR/Blender.app/Contents/MacOS/Blender" "$@"
WRAPPER
  chmod +x "$BLENDER_DIR/blender"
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
    curl -fL --retry 5 -o "$CLONE_DIR/bench_data.zip" "$BENCH_DATA_URL"
  fi
  verify_sha256 "$CLONE_DIR/bench_data.zip" "$BENCH_DATA_SHA256" "BG_bench_data zip"
  # Hardlink per-instance blender_file.blend to the shared source instead of
  # copying: the placement/lighting blends are up to 1 GB each and cp'ing them
  # per instance costs ~18 GB of disk.
  perl -pi -e 's{command = f"cp \{blender_file_path\}}{command = f"ln -f {blender_file_path}}' \
    "$CLONE_DIR/generate_benchdata.py"
  log "Unzipping bench_data and hardlinking per-instance blender files"
  (cd "$CLONE_DIR" && "$VENV_PY" generate_benchdata.py)
  rm -f "$CLONE_DIR/bench_data.zip"
else
  log "bench_data already present"
fi

# 7. Patch the clone (idempotent).
log "Patching clone (agent.py registration, decord guard, task list, macOS Metal, hardened blender_step)"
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

# --- inference.py: enable the task families we run ------------------------
inf_path = clone / "inference.py"
inf = inf_path.read_text()
counts = {
    "geometry": 55,
    "material": 45,
    "blendshape": 85,
    "placement": 50,
    "lighting": 50,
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

# --- inference.py: --instances <comma list> for the pre-registered split ---
inf = inf_path.read_text()
if "--instances" not in inf:
    arg_anchor = "    parser.add_argument('--tree_dims', \n"
    arg_line = (
        "    parser.add_argument('--instances',\n"
        "        type=str, default=None,\n"
        "        help=\"Comma-separated BlenderGym instance ids (placement11,lighting8); overrides --task selection.\")\n\n"
    )
    if arg_anchor not in inf:
        raise SystemExit("inference.py: --tree_dims anchor not found")
    inf = inf.replace(arg_anchor, arg_line + arg_anchor, 1)
    selection_anchor = "    # Load in instance dir paths\n    if 'all' in tasks:\n"
    selection_patch = (
        "    # Load in instance dir paths\n"
        "    if args.instances:\n"
        "        task_instance_dir_paths = {}\n"
        "        for item in [part.strip() for part in args.instances.split(',') if part.strip()]:\n"
        "            family = item.rstrip('0123456789')\n"
        "            task_instance_dir_paths.setdefault(family, []).append(os.path.join('bench_data', item))\n"
        "    elif 'all' in tasks:\n"
    )
    if selection_anchor not in inf:
        raise SystemExit("inference.py: instance selection anchor not found")
    inf = inf.replace(selection_anchor, selection_patch, 1)
    inf_path.write_text(inf)

# --- render scripts: macOS Metal + argv-index-independent arguments -------
# Upstream hardcodes CUDA (not a valid Cycles enum on macOS) and reads the
# script/render paths from sys.argv[6]/[7], which breaks once Blender is
# called with extra flags (--factory-startup --disable-autoexec).
render_scripts = sorted((clone / "bench_data").glob("*.py")) + sorted(
    (clone / "system" / "blender_base").glob("*.py")
)
for script in render_scripts:
    text = script.read_text()
    patched = text.replace("compute_device_type = 'CUDA'", "compute_device_type = 'METAL'")
    patched = patched.replace('compute_device_type = "CUDA"', 'compute_device_type = "METAL"')
    patched = patched.replace("sys.argv[6]", "sys.argv[-2]")
    patched = patched.replace("sys.argv[7]", "sys.argv[-1]")
    if patched != text:
        script.write_text(patched)

# --- blender_step: run downloaded .blend files hardened -------------------
# --factory-startup: ignore user prefs/addons; --disable-autoexec: never run
# scripts embedded in downloaded .blend files (explicit --python still runs).
old_cmd = 'command = [infinigen_installation_path, "--background", blender_file_path,'
new_cmd = ('command = [infinigen_installation_path, "--background", "--factory-startup", '
           '"--disable-autoexec", blender_file_path,')
for helper in [clone / "utils.py", clone / "system" / "refinement_process.py"]:
    text = helper.read_text()
    if "--factory-startup" not in text and old_cmd in text:
        helper.write_text(text.replace(old_cmd, new_cmd))

# --- bench_data: dedupe copied blender_file.blend into hardlinks -----------
# (covers trees unzipped before the ln -f patch above; saves ~18 GB)
import os
base = clone / "bench_data"
files_dir = base / "blender_files"
if files_dir.is_dir():
    ranges = {}
    for path in files_dir.glob("*.blend"):
        task, start, end = path.stem.split("_")
        for index in range(int(start), int(end) + 1):
            ranges[(task, index)] = path
    for inst in base.iterdir():
        if not inst.is_dir() or inst.name == "blender_files":
            continue
        match = re.match(r"([a-z]+)(\d+)$", inst.name)
        if not match:
            continue
        source = ranges.get((match.group(1), int(match.group(2))))
        target = inst / "blender_file.blend"
        if source is None:
            continue
        if not target.exists():
            os.link(source, target)
        elif target.stat().st_ino != source.stat().st_ino:
            temp = inst / "blender_file.blend.linktmp"
            if temp.exists():
                temp.unlink()
            os.link(source, temp)
            os.replace(temp, target)
print("patches applied")
PYEOF

log "Done. BlenderGym harness ready at $CLONE_DIR"
