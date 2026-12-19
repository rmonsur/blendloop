# Spike B Notes: BlenderGym harness on Apple Silicon

All findings below were verified locally on 2026-12-19 (macOS arm64, Apple M2 Pro,
`.venv` CPython 3.10.19, Blender 3.6.0). BlenderGym code lives only in the ignored
`BlenderGym-Open/` clone; nothing from it is vendored into this repo.

## Verdict: Infinigen is NOT needed for Placement or Lighting

Placement and Lighting tasks need **only the Blender 3.6 binary** that Infinigen's
installer would have downloaded. The Infinigen Python package is never imported by
the harness or by any Placement/Lighting task script.

Evidence (paths relative to the `BlenderGym-Open/` clone):

| File:line | What it shows |
| :--- | :--- |
| `inference.py:69-71` | `--infinigen_installation_path` defaults to `infinigen/blender/blender`; help text: "The installation path of blender executable file." |
| `inference.py:118-120` | The argument is only checked with `os.path.exists(...)`. |
| `inference.py:169` | Passed straight to `BlenderAlchemy_run(...)` as `infinigen_installation_path`. |
| `utils.py:71` | `config_dict['run_config']['blender_command'] = infinigen_installation_path`. |
| `utils.py:205` | `command = [infinigen_installation_path, "--background", blender_file_path, "--python", ...]` — used purely as the Blender executable. |
| `system/refinement_process.py:340,377` | Same `blender_step` command shape; no `import infinigen`. |
| `system/blender_base/standard.py`, `lighting_adjustments.py`, `pipeline_render_script.py` | Import only `bpy`, `random`, `json`, `os`, `sys` — no Infinigen import. |
| `system/blender_scripts/scene_placement_examples/*.py`, `lighting_examples/*.py` | Only `bpy`, `math`, `numpy`. |
| `system/blender_scripts/material_examples/infinigen_*_example.py` | The only scripts importing `infinigen.core...` — material family (P2). |

Task-script survey of the downloaded data (`bench_data/*/goal.py`):

- Placement goals (50 instances) and Lighting goals (45 instances: 1-25 and 31-50;
  26-30 are absent from the dataset) contain only four assignment forms:
  `alias = bpy.data.objects['Name']`, `alias.location = (x, y, z)`,
  `alias.data.energy = e`, `alias.data.color = (r, g, b)`.
  Across all 95 goals: 245 energy assignments, 245 color assignments, 85 location
  assignments (15 lighting goals also move lights), zero rotation/scale/shape-key
  assignments. No `import infinigen`.
- `bench_data/*/start.py` for Placement/Lighting likewise import only `bpy`, `math`,
  `numpy`.

**Decision:** `bench/setup_blendergym.sh` downloads `blender-3.6.0-macos-arm64.dmg`
directly from `download.blender.org` into the ignored `infinigen/blender/` directory
(so inference.py's default path resolves), extracts `Blender.app`, and writes a small
`infinigen/blender/blender` wrapper script. The full Infinigen install is skipped.

Why a wrapper and not a symlink: invoking Blender 3.6 through a symlink fails to
locate its bundled Python (`ModuleNotFoundError: No module named 'encodings'`);
the wrapper `exec`s `Blender.app/Contents/MacOS/Blender`, which works.

## Pinned, verified supply-chain constants

| Artifact | Pin |
| :--- | :--- |
| `BlenderGym-Open` commit | `67c8b48bf8c548c701b6873db6fcc6527d756385` (master, "update") |
| `blender-3.6.0-macos-arm64.dmg` SHA-256 | `ab4e1793343b3d22d7481d30d7f2817b7eb19c9dbdc505db3765336545746e63` |
| `bench_data.zip` SHA-256 (1,957,283,479 bytes) | `119e94735c7b9f68aa75e4870d18581f3fe3a736fbb8b0d07589e972230e2bf2` |

`setup_blendergym.sh` checks out the pinned commit, fails closed if it is missing,
and verifies both SHA-256 hashes with `shasum -a 256` before extracting/executing.
Download URLs have no `-C -` resume flag (a partial file can never be verified as
complete by hash).

## Patches the setup script applies to the clone (all idempotent)

1. `starter_setup.sh`: `git@github.com:` -> `https://github.com/` (SSH clone URL).
2. `inference.py:11-17`: upstream leaves only `geometry` enabled in
   `task_instance_count_dict` (passing `--task placement` raises `ValueError` at
   line 112-113). Patched to all five families with data-verified counts:
   geometry 55, material 45, blendshape 85, placement 50, lighting 50.
3. `TaskSolver/tasksolver/agent.py`: adds `from .fireworks import *` and an
   `elif vision_model == 'fireworks' or vision_model.startswith('fireworks-')`
   branch that instantiates our `FireworksModel` (`bench/fireworks_plugin.py`,
   copied to `TaskSolver/tasksolver/fireworks.py`). `fireworks` / `fireworks-auto`
   map to API model `auto`; `fireworks-<id>` maps to `<id>`. The API key comes from
   env var `BLENDLOOP_FW_KEY` (never hardcoded).
4. `TaskSolver/tasksolver/intern.py`: wraps `from decord import VideoReader, cpu`
   in `try/except ImportError`. `decord` has no macOS arm64 wheel; the Intern local
   model is unused. `TaskSolver` is installed with
   `uv pip install --python .venv/bin/python --no-deps -e TaskSolver` because its
   `setup.py` pins `flash_attn==2.6.3`, `decord`, `bitsandbytes` (not installable
   on macOS arm64).
5. Render scripts (`system/blender_base/*.py`, `bench_data/*.py`):
   - `compute_device_type = 'CUDA'` -> `'METAL'`. Verified on Blender 3.6 macOS:
     assigning `CUDA` raises `TypeError: enum "CUDA" not found in ('NONE', 'METAL')`.
     `METAL` finds "Apple M2 Pro (GPU - 16 cores)" and renders.
   - `sys.argv[6]` / `sys.argv[7]` -> `sys.argv[-2]` / `sys.argv[-1]`, so extra
     Blender flags do not shift the script/render-path arguments.
6. `utils.py:205` and `system/refinement_process.py:377` (`blender_step`):
   insert `--factory-startup --disable-autoexec` before the `.blend` path.
   - `--factory-startup` ignores user prefs/addons; Cycles/Metal still work.
   - `--disable-autoexec` blocks Python auto-execution embedded in downloaded
     `.blend` files; explicit `--python <script>` still runs (verified).
7. `generate_benchdata.py`: `cp` -> `ln -f` for per-instance `blender_file.blend`.
   The shared blends are large (`lighting_1_5.blend` and `lighting_21_30.blend` are
   1.0 GB each; `placement_21_25.blend` 626 MB), so copying them per instance costs
   ~18 GB; hardlinks cost 0. A dedupe pass in the setup script also converts trees
   unzipped before the patch. `bench_data.zip` is removed after extraction.

## Task directory layout and data facts

```text
BlenderGym-Open/
  bench_data/
    pipeline_render_script.py     # inference renderer: Camera1 -> render1.png, Camera2 -> render2.png (512x512, Cycles 512 spp)
    all_render_script.py          # evaluation renderer: Camera1..5 -> render1.png .. render5.png
    eval_render_script.py, single_render_script.py, test.py, test.ipynb
    blender_files/<task>_<start>_<end>.blend   # shared source blends
    <task><i>/
      blender_file.blend          # hardlink to blender_files source
      start.py                    # start-scene edit script (bpy)
      goal.py                     # hidden goal edit script (bpy) - NEVER read by the add-on
      renders/start/render*.png   # pre-rendered start views
      renders/goal/render*.png    # pre-rendered goal views
```

Instance counts in the downloaded data: geometry 55, material 45, blendshape 85,
placement 50, lighting 45 (lighting26-30 missing). `--task test` uses instances
1-3 of every family in `task_instance_count_dict`.

## Metadata JSON schema (`inference.py` output)

`inference.py` writes `info_saved/intermediate_metadata_<MM-DD-HH-MM-SS>.json`:

```json
{
  "output_dir_name": "outputs_<MM-DD-HH-MM-SS>",
  "generator_type": "fireworks-auto",
  "verifier_type": "fireworks-auto",
  "tree_dims": [3, 4],
  "placement": {
    "placement1": {
      "instance_dir_path": "/abs/bench_data/placement1",
      "blender_file_path": "/abs/bench_data/placement1/blender_file.blend",
      "start_script_path": "/abs/bench_data/placement1/start.py",
      "goal_script_path": "/abs/bench_data/placement1/goal.py",
      "proposal_edits_paths": ["/abs/system/outputs_.../scripts/0_<id>.py", "..."],
      "proposal_renders_paths": ["/abs/system/outputs_.../renders/0_<id>.png", "..."],
      "selected_edit_path": "system/outputs_.../scripts/<iter>_<id>.py",
      "selected_render_path": "system/outputs_.../renders/<iter>_<id>.png"
    }
  }
}
```

Notes for `bench/export_metadata.py` (Phase 2):

- Top-level keys besides the four header fields are task-family names
  (`geometry`, `material`, `blendshape`, `placement`, `lighting`); each maps
  `instance_id -> instance_info`. Other top-level keys are skipped by
  `evaluation.py:55-57`.
- `proposal_edits_paths` entries are absolute paths to `.py` scripts. In
  `evaluation.py:90` the proposal name is `basename.split('.')[0]` (e.g.
  `0_<objectid>` from `0_<objectid>.py`, `start` from `start.py`).
- `selected_edit_path` must be a path whose `basename.split('.')[0]` matches a
  proposal name (or `start`/`goal`); otherwise `selected_scores` is omitted for
  that instance (evaluation.py:149-160). `selected_edit_path: null` disables
  selected-score aggregation.
- `evaluation.py` renders every proposal + `start.py` + `goal.py` itself with
  `bench_data/all_render_script.py`, into
  `eval_renders/<output_dir_name>/<task_instance>/<proposal_name>/render*.png`
  (dir name is `eval_renders`, default `--eval_render_save_dir`).
- Scoring: `n_clip = 1 - cosine_similarity(CLIP ViT-B/32 image features)`;
  `pl` = photometric MSE on RGB in [0,1] (`utils.py: clip_similarity`,
  `photometric_loss`). Proposal renders are compared with the `goal/` renders of
  the same filename; the `goal` proposal itself is skipped.
- Outputs: `eval_renders/<dir>/<task_instance>/scores.json` (per proposal,
  per view, plus `avg_n_clip`, `avg_pl`, `best_n_clip`, `best_pl`,
  `selected_scores`), `{task}_scores.json`, `intermediate_scores.json`, and
  `overall_scores.json`:
  `{task: {best_n_clip, best_pl [, selected_n_clip, selected_pl]}}`. A task is
  dropped to `{}` if fewer than 25% of its metadata instances produced scores.
- `evaluation.py` uses the same `--infinigen_installation_path` flag (default
  `infinigen/blender/blender`) — our wrapper satisfies it.

## Commands used (run from `BlenderGym-Open/`)

```bash
# setup (from repo root)
bash bench/setup_blendergym.sh

# inference (note: the README's --vlm_only flag does not exist in inference.py)
PATH="$PWD/../.venv/bin:$PATH" BLENDLOOP_FW_KEY=... \
  ../.venv/bin/python inference.py --task test \
  --generator_type fireworks-auto --verifier_type fireworks-auto \
  --tree_dims 3x4 --info_saving_dir_path info_saved/run1

# evaluation
PATH="$PWD/../.venv/bin:$PATH" ../.venv/bin/python evaluation.py \
  --inference_metadata_saved_path info_saved/run1/intermediate_metadata_<ts>.json
```

## Render timings observed (Apple M2 Pro, Metal, 512x512, Cycles 512 spp)

- placement1 (5.5 MB blend): ~2.2 s per frame after ~12 s startup; 2 cameras.
- lighting6 (3.5 MB blend): ~40-45 s per frame; 4 cameras.
- lighting1 (1.0 GB blend): ~2-3 min per frame and ~4-8 GB RAM; 4 cameras.
  `lighting_1_5.blend` and `lighting_21_30.blend` are 1.0 GB each; instances
  lighting1-5 and lighting21-30 use them. `lighting_6_10` is 3.5 MB and
  `lighting_11_20` is 2.2 MB. This matters for instance selection in
  `bench/PROTOCOL.md` and for S1 runtime (12 candidates x 2 cameras per instance).
- `all_render_script.py` renders Camera1..5 -> `render1.png`..`render5.png`;
  `pipeline_render_script.py` renders Camera1..2 -> `render1.png`, `render2.png`.
- Run headless Python with `MPLBACKEND=Agg` (`refinement` calls matplotlib).

## Fireworks API probe (`bench/spike_fireworks_api.py`)

Tests, against `POST https://api.fireworks.ai/inference/v1/chat/completions` with
`model: "auto"` and key from env `BLENDLOOP_FW_KEY`:
(a) `response_format` JSON schema, (b) `usage.prompt_tokens_details.cached_tokens`,
(c) two-image input together with `response_format`. Raw responses are committed
in `bench/spike_fireworks_api_results.json` (run via gitignored `.env.local`).

STATUS: RAN (6/6 HTTP 200). Served model on every call:
`deepseek-v4p1-flash-1214-ultrafast`. Findings:

- **(a) `response_format` with a JSON schema: works.** `{"type": "json_schema",
  "json_schema": {...strict...}}` is accepted and the completed response is valid
  schema JSON. `{"type": "json_object"}` is also accepted.
- **(b) `usage.prompt_tokens_details.cached_tokens` is reported on every call.**
  Repeating the identical two-image prompt returned `cached_tokens = 344` of
  `prompt_tokens = 530` (64.9% hit); the single-image request reported 160;
  non-repeated prompts reported 0. Usage also carries `cost` and
  `completion_tokens_details.reasoning_tokens`.
- **(c) Two-image input works together with `response_format`.** The repeat of
  the identical two-image schema request returned valid JSON describing both
  images.
- **Reasoning-model caveat (important for the client):** the served model spends
  `max_tokens` on reasoning first (`completion_tokens_details.reasoning_tokens`).
  With `max_tokens=256` or `2048`, the first schema call and the `json_object`
  call returned **empty content with `finish_reason="length"`** (all 2048 tokens
  were reasoning); an identical retry succeeded with 185 completion tokens (126
  reasoning). The client must use `max_tokens >= 4096` and retry when
  `finish_reason == "length"` / content is empty. Prompt-enforced JSON without
  `response_format` also works (`two_images_no_response_format`).
- The Nexus CLI stores its key in the macOS Keychain
  (`{keychain:fireworks-api-key}`); for bench it is exported as `BLENDLOOP_FW_KEY`
  (staged in gitignored `.env.local`, never printed or committed).

## Live inference / evaluation status

### evaluation.py: GREEN

Command (from `BlenderGym-Open/`):

```bash
PATH="$PWD/../.venv/bin:$PATH" ../.venv/bin/python evaluation.py \
  --inference_metadata_saved_path info_saved/spike_smoke/metadata.json
```

Smoke metadata covered placement1 (proposal moved basketball partway to goal) and
lighting6 (proposal moved one light's energy/color partway to goal). Exit 0.
Produced `eval_renders/outputs_spike_smoke/overall_scores.json`:

```json
{
  "placement": {"best_n_clip": 0.05158, "best_pl": 0.002856,
                "selected_n_clip": 0.05158, "selected_pl": 0.004016},
  "lighting":  {"best_n_clip": 0.004807, "best_pl": 0.000903,
                "selected_n_clip": 0.004807, "selected_pl": 0.000903}
}
```

Per-instance `scores.json`, `placement_scores.json`, `intermediate_scores.json`
were also written. CLIP ViT-B/32 weights (~580 MB) download on first run to
`~/.cache/huggingface`.

### inference.py --task test: plumbing verified with a mock transport

Because `BLENDLOOP_FW_KEY` is not available in the agent shell, the end-to-end run
was executed with a test double at the HTTP boundary only (`FireworksModel._post`
patched via `PYTHONPATH` `sitecustomize.py`, deterministic canned replies: echoes
the current code for edit turns, `left` for judge turns). Everything else —
`inference.py`, `system/main.py`, `refinement_process.py`, `EditCodeAgent` via our
`FireworksModel`, real Blender 3.6 rendering, thought_process JSON, metadata JSON —
ran unmodified.

Command (from `BlenderGym-Open/`):

```bash
PATH="$PWD/../.venv/bin:$PATH" PYTHONPATH=<mock_site> SPIKE_MOCK_FIREWORKS=1 \
  BLENDLOOP_FW_KEY=mock-key MPLBACKEND=Agg ../.venv/bin/python inference.py \
  --task test --generator_type fireworks-auto --verifier_type fireworks-auto \
  --tree_dims 1x1 --info_saving_dir_path info_saved/spike_mock
```

Result: exit 0, `info_saved/spike_mock/intermediate_metadata_12-19-21-48-32.json`
written (top keys `output_dir_name`, `generator_type`, `verifier_type`,
`tree_dims`, then `geometry`, `material`, `blendshape`, `placement`, `lighting`).
blendshape1-3, placement1-3 and lighting1-3 all completed (scripts + renders +
thought_process + proposals in the metadata; lighting1-3 used the 1 GB blends at
~1.5-2 min/frame). geometry1-3 failed as expected without Infinigen
(`ModuleNotFoundError: No module named 'infinigen'` in start.py — confirms P2);
material1-2 failed the same way, material3 succeeded (its start.py does not import
infinigen). Proposal names are `0_<objectid>.py`; `selected_edit_path` is
`system/outputs_<ts>/<instance>/instance0/tune_leap_d1_b1/scripts/0_<id>.py`.
The only thing not exercised is the real HTTP call to Fireworks (missing key).

For the live run, replace the mock env with a real key:

```bash
PATH="$PWD/../.venv/bin:$PATH" BLENDLOOP_FW_KEY=... MPLBACKEND=Agg \
  ../.venv/bin/python inference.py --task test \
  --generator_type fireworks-auto --verifier_type fireworks-auto \
  --tree_dims 3x4 --info_saving_dir_path info_saved/run1
```

## Phase 2 bench pipeline verification (Blender 3.6.0, fake transport)

`bench/run_loop.py` was run inside Blender 3.6.0 on the dev instance
`placement4` with a fake HTTP transport (no API key):

```bash
blender -b --factory-startup --disable-autoexec --python <smoke> -- \
  --system S2b --instances placement4 --results-dir <tmp> --budget 20 --max-rounds 2
```

Result: exit 0, 2 rounds, `improvement_ratio = 0.0`, `success = true`; wrote
`instances/placement_0004.json` (site/README.md v1 schema, `best_edits`
included for export), `assets/placement_0004_{start,goal,final}.png` and
`assets/placement_0004_r{0,1}_{candidate,heatmap}.png`, and
`last_finished.json`. The warm worker pool (4 Blender 3.6 daemons), `loop.py`,
`micro_polish` (polish_ms ~1.2 s), `verifier`, `prompt_builder` and
`fireworks_client` all ran on Blender 3.6's bundled Python 3.10.12.

Then `bench/export_metadata.export_from_results_dir(<results>)` wrote
`proposals/placement_0004_S2b_{r0,selected}.py` and `official_metadata.json`,
which `evaluation.py` consumed (exit 0, `eval_renders/blendloop_bench_smoke_results/`):
`selected_n_clip = 1.0e-7`, `selected_pl = 4.1e-10` (the fake transport placed the
object exactly at the goal). `bench/summarize.py <results> --eval-dir <eval_dir>`
then produced `summary.json` mapping those official scores to S2b
(`B1_photometric = 0.0`, `B1_clip = 1.0`) and the start baseline to S0
(`B1_photometric = 0.001889`, `B1_clip = 0.9782`), with B2/B3/B7 metrics,
ttft_curve, misses and H1-H4 (H4 `pass`, H1-H3 `inconclusive` with N=1).

Two Blender 3.6 issues in the add-on were found during this smoke and fixed by
Agent 1: `scene.node_tree` is None until `scene.use_nodes = True`
(`worker_render.DepthCompositor._setup_legacy`), and the legacy File Output node
treats `base_path` as a directory (EXR path `<dir>/<prefix>_<frame>.exr`).
