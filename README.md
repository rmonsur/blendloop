# BlendLoop

A Blender 5.3 add-on for AI filmmakers and small studios who block shots out in Blender before generating video. It moves the objects and lights until the blockout matches your approved frame, and a plain pixel check, not the AI, decides what to keep. About 3 cents a run, in at most 60 seconds.

AI filmmakers block shots out in Blender so a video model keeps the set steady. The [Higgsfield Blender plugin](https://higgsfield.ai/plugins/blender) and [Blender MCP](https://github.com/ahujasid/blender-mcp) put a blockout in Blender, but they do not check that it matches the frame you approved. BlendLoop checks. On 30 pre-registered BlenderGym scenes it improved 13 of 30, against 14 of 30 for the AI judge, at a fifth of the cost. BlendLoop does not move the camera: fSpy does that today, and BlendLoop matches the objects and lights in front of it.

**Try it:** [You vs BlendLoop](https://rmonsur.github.io/blendloop/play/) lets you move the locked voxel objects in 60 seconds, scores you with the same formula as `score.py`, then plays back BlendLoop's recorded run on the same puzzle. No login, no key, no API calls.

**See the results:** [the results site](https://rmonsur.github.io/blendloop/) has a home page, seven result pages, and the add-on download.

## For judges

**User value.**
- **Who it's for:** AI filmmakers and small studios who block shots out in Blender before generating video. They have an approved frame or concept art, and the blockout has to match it before a paid video generation. The [Higgsfield Blender plugin](https://higgsfield.ai/plugins/blender) and [Blender MCP](https://github.com/ahujasid/blender-mcp) put a blockout in Blender. They do not check it against the picture.
- **The problem:** an AI-built blockout can be close and still not match the approved frame. Checking by hand means nudging objects and lights, re-rendering and comparing, again and again, before you know whether to spend on a generation.
- **The benefit, measured** (`bench/value_audit.py`, a post-hoc audit of the 30 pre-registered BlenderGym runs, no API key needed):
  - **About 3 cents a run:** $0.97 for all 30 runs, each capped at 60 s.
  - **13 of 30 against 14 of 30 at a fifth of the cost:** BlendLoop improved 13 of 30 tasks; BlenderGym's AI judge improved 14 of 30. Cost per improved task was $0.074 against $0.386 (5.2x). When BlendLoop helped, it removed a median 44% of the hidden 3D error.
- **What the generation test found:** `bench/generation_test` pre-registered a test of whether the BlendLoop-fixed blockout makes a generated frame closer to the approved frame. One Higgsfield model (Nano Banana Pro, image-to-image) made 4 images from each blockout with the same prompt and settings. The fixed blockout did not win on median verifier V: before 0.2712, after 0.4281. The silhouette term slightly favoured after: 0.7371 against 0.7499. The result is reported as-is in `bench/generation_test/result.json`.
- **Adoption barriers, weighed against that benefit:**
  - **The camera gap:** BlendLoop does not move the camera. fSpy matches the camera to a still today. BlendLoop matches the objects and lights in front of it, and camera is the next edit family.
  - It needs Blender 5.3 and a Fireworks key, and you pay per run.
  - It only moves objects and lights and adjusts shape keys and materials. It does not model, texture or add objects.
  - It helps on about 4 tasks in 10, and placement is weakest.
  - **A limit, not the headline:** the hidden 3D scene got worse on 9 of 30 tasks, against 11 of 30 for the AI judge. One camera cannot see depth, so on some tasks the picture matches better while the 3D gets worse. Check Before/After: one Ctrl+Z undoes the whole run, and it only touches what you tick (see [Honest limits](#honest-limits)).

**Technical execution.**
- **The model never grades itself.** It proposes bounded JSON edits, which are validated against the scene, bounds and scope (`addon/blendloop/dsl.py`). A deterministic numpy pixel, edge, luminance and silhouette score picks the winner (`addon/blendloop/verifier.py`), and warm headless Blender workers render the candidates in parallel.
- **The evaluation was fixed before any run.** The 30 tasks, the verifier weights and the hypotheses are committed in `bench/PROTOCOL.md`. 3D error is scored against hidden goal scripts the loop never sees. All verdicts are reported, including H1, H3 and H4, which failed, and the post-freeze amendments.
- **Tests:** 453 tests (`.venv/bin/python -m pytest`).

**Presentation.** The demo video shows a live add-on run on a real input, the guard-tower example, and the benchmark. To try the core task yourself in a browser with no key, use [You vs BlendLoop](https://rmonsur.github.io/blendloop/play/).

**Documentation.**
- [Reproduce it](#reproduce-it) re-scores every saved result and checks the lock hashes with no API key in about one second (expected output below).
- [Install](#install-30-seconds-blender-531) and [How to run](#how-to-run) cover the add-on.
- [Reproduce](#reproduce) covers the full benchmark setup.

**Nexus and build disclosure.**
- Every BlendLoop model call goes through Fireworks Nexus with `model: "auto"` and zero closed-provider headers. `response.model` is logged on every turn, and the served-model mix is in `bench/results/summary.json`.
- The project was built during the hackathon. The first commit is [`a7e5b33`](https://github.com/rmonsur/blendloop/commit/a7e5b33), December 19, 2026, 20:50 Dhaka time. Claude Code was the coding assistant.

---

## Reproduce it

No API key is needed, and the check runs in under a minute:

```bash
.venv/bin/python scripts/reproduce.py
```

The script checks the locked voxel goal hashes, re-scores `locked/out/` and `locked/out-post-freeze/`, and compares every `result.json` with the committed file. It also re-runs `bench/summarize.py` and compares the output with `bench/results/summary.json`. Expected output:

```text
[PASS] Voxel goal hashes match LOCK.json  (OK: all goal files match LOCK.json, 0.05s)
[PASS] Re-score out matches committed result.json  (5/5 variants match, 0.33s)
[PASS] Re-score out-post-freeze matches committed result.json  (5/5 variants match, 0.33s)
[PASS] bench/results/summary.json matches a fresh summarize run  (n=40, 6 systems, 0.08s)
total: PASS 4/4 checks in 0.79s
```

With a key, you can rerun one locked voxel variant live in a temp directory. The script reads the key from the environment and never prints it:

```bash
set -a; . ./.env.local; set +a
.venv/bin/python scripts/reproduce.py --live variant_04
```

---

## Short pitch

BlendLoop is a Blender add-on that matches a 3D scene to a reference image in about a minute. You give it a picture and choose what it may change. An open-weight vision model on Fireworks Nexus suggests small JSON edits. Blender renders each one. A deterministic pixel and heatmap check compares each render with the reference and keeps the winner. The model cannot run code and cannot grade its own work.

I make AI-generated games and films on a small budget. I built BlendLoop because I was tired of 3D AI tools that guess blindly and then praise themselves. This week I shipped the live add-on and tested it on 30 pre-registered BlenderGym tasks. It improved 13 of 30 tasks for $0.97 total. BlenderGym's own AI judge improved 14 of 30 for $5.40. Every win and every miss is in this repo.

---

## What BlendLoop is

1. You point BlendLoop at a reference image (a render, concept art, or a movie still) and choose what it may change: object placement, lighting, shape keys, or materials.
2. An open-weight vision model routed through Nexus Auto (`model: "auto"`, zero closed-provider headers) proposes 4 candidate edits as safe JSON. It never writes Python for your live session.
3. A pool of warm headless Blender workers renders each candidate in about 150 to 300 ms. A deterministic pixel and residual-heatmap verifier, with no AI and only numpy, scores each render against the reference.
4. The loop sends an annotated residual heatmap and a 3x3 quadrant error table back to the model. It runs a zero-token micro-polish on the best candidate, then applies the verified winner as one undoable step (`Ctrl+Z` safe).

BlendLoop differs from chat-based Blender tools in one way: it has no chat panel and runs no blind commands. It validates every proposal against the scene and your scope, renders it in parallel, scores it with the deterministic verifier, and writes the result to `BlendLoop_log`. CLIP is never used inside the loop.

### Safe edit DSL (4 bounded families)

| Op | Fields | Bounds |
| :--- | :--- | :--- |
| `set_transform` | `object`, `location`, `rotation_euler_deg`, `scale` | location inside scene bbox plus 50% margin; scale in `[0.05, 20]` |
| `set_light` | `light`, `color`, `energy`, `location`, `rotation_euler_deg` | colour channels in `[0, 1]`; energy in `[0, 1e5]` W |
| `set_shape_key` | `object`, `key`, `value` | within the key's `[min, max]` |
| `set_material_input` | `object`, `material`, `node`, `input`, `value` | socket arity and type checked; colour channels in `[0, 1]` |

Validation rejects unknown names, non-finite or out-of-bounds values, unknown fields, out-of-scope targets, and locked objects. Application is atomic, with a journaled rollback on any failure. Invalid model output is retried once with the exact validation error and counted in telemetry.

---

## Architecture

```text
LIVE ADD-ON (Blender 5.3.1)                         ENGINE MODULES (addon/blendloop/)
+-------------------------------------------+       +----------------------------------+
| Sidebar panel (N > BlendLoop)             |       | scene_state.py  snapshot + 2D    |
|  reference picker / Capture Current Render| ----> |                 bbox projection  |
|  scope checkboxes, constraint, budget     |       | prompt_builder.py static prefix  |
|  4-up filmstrip, Diff Lens, telemetry pill|       | fireworks_client.py Nexus Auto   |
+-------------------------------------------+       | dsl.py          validate + apply |
                  |                                 | worker_pool.py  warm workers     |
                  v                                 | verifier.py     V(C,R)+heatmap   |
+-------------------------------------------+       | micro_polish.py zero-token polish|
| runner.py: prepare_run (main thread)      | ----> | loop.py         beam search      |
|   -> execute_run (background thread)      |       +----------------------------------+
|   -> worker_pool: N=min(4,cpu-2) daemons  |                     |
+-------------------------------------------+                     v
                  |                                 +----------------------------------+
                  |  POST /chat/completions         | headless Blender daemons         |
                  +-------------------------------> | 256x256 RGB + Z-depth, reset/    |
                  |   model: "auto" (open only)     | apply/render over localhost IPC  |
                  v                                 +----------------------------------+
+-------------------------------------------+
| Fireworks Nexus (open-weight VLM routing) |
+-------------------------------------------+

BENCHMARK AND SITE (same machine, unattended)
bench/setup_blendergym.sh -> bench/fireworks_plugin.py (S1) + bench/run_loop.py (S2/S3/S4)
  -> bench/param_error.py (B2/B3) + bench/export_metadata.py -> official evaluation.py (B1)
  -> bench/results/*.json + assets/*.png -> site/build_site.py -> GitHub Pages
```

Each round has a static prefix (system prompt, scene JSON with projected 2D boxes, and the reference image) that stays byte-identical so the prompt cache can reuse it. Only the dynamic tail is appended: the current best render, the signed residual heatmap, the quadrant error JSON, the top-3 history, and, in S2b-v2, the previous round's candidate outcomes.

The loop validates 4 candidates, renders them in parallel, verifies them, and merges them into a beam of width 2. A new leader gets 12 evaluations of coordinate and Nelder-Mead micro-polish (position 0.08 to 0.015 m, rotation 8 to 1.5 degrees, energy 15% to 3%). It stops on the wall-clock budget, or after 3 consecutive rounds with less than 0.01% improvement. The pre-freeze S2a, S2b, S3, and S4 runs used a 0.5% threshold.

**Signed residual heatmap:** each pixel is `delta = reference - candidate`. Red means the reference is brighter there, so the candidate is too dark or missing geometry. Blue means the candidate is brighter there. Neutral dark grey means the two match (`|delta| < 0.05`). The image also has a 3x3 quadrant grid and wireframes around in-scope object boxes. The companion `quadrant_errors` JSON gives `l2` and `luma_delta` for each quadrant.

---

## Install (30 seconds, Blender 5.3.1)

```bash
./scripts/package_addon.sh        # builds dist/blendloop-addon.zip (not committed)
```

1. In Blender 5.3.1, open **Edit > Preferences > Add-ons > Install from Disk...** and select `dist/blendloop-addon.zip`. The zip contains `blendloop/__init__.py`, the modules, and the bundled `blendloop/prompts/`.
2. Enable **BlendLoop**.
3. Paste your Fireworks Nexus API key in the add-on preferences. The field uses `subtype=PASSWORD` and stores the key only in Blender user preferences. For headless runs, export `BLENDLOOP_FW_KEY` instead; it takes precedence. The key is never written to a `.blend` file, logs, or telemetry.

## How to run

1. In the 3D Viewport, press `N` and open the **BlendLoop** tab.
2. Select the objects BlendLoop may move. Placement uses selected objects. Lighting uses selected lights, or all lights when none are selected. Shape Keys uses the active object. Materials uses selected objects, or all objects when none are selected.
3. Pick a **Reference** image with *Select Reference Image...* (file browser, PNG, JPEG, or WebP, max 10 MB) or *Capture Current Render*. A path loaded from a saved `.blend` is refused until you select it again in this session.
4. Tick the scope checkboxes, optionally type a one-line constraint such as `keep the chair fixed`, pick a 15, 30, or 60 second budget, and choose whether to run micro-polish. Press **Run**.
5. Each round streams into the **4-up filmstrip** (with V scores and the best highlighted) and the **telemetry pill** (`served_model`, tok/s, cache %, estimated cost, and the same tokens at Claude Opus 5.5 list price). **Diff Lens** swaps thumbnails for the signed residual heatmaps.
6. **Apply Winner** or **Apply Candidate 1-4** applies the edits as one undoable step. **Before / After** toggles the pre-run baseline. **Discard** clears the run. Every apply appends an audit JSON line to the `BlendLoop_log` text block.

Headless checks:

```bash
.venv/bin/python -m pytest          # engine, packaging, and site tests
blender -b --python <smoke_script>  # register the add-on and run the loop on a temp scene
```

---

## Benchmark design (BlenderGym, pre-registered)

**External answer key:** BlenderGym (CVPR 2025 Highlight, Stanford) has 245 hand-made scenes across 5 families. Each scene has a start scene, a goal scene, renders, an edit description, and a hidden goal script. We use the official harness and evaluator on a pre-registered stratified set. We also score 3D parameter error directly against the hidden goal scripts, which the loop never sees. Placement and Lighting run on the harness's Blender 3.6.0. The live add-on targets Blender 5.3.1. Every result JSON records the Blender version.

- P0 families: Placement and Lighting, with 15 tasks each (30 total).
- P1 family: Blend Shapes. P2: Geometry Nodes and Materials.
- Split: a dev split (2 per family, used only for tuning) and an eval split with fixed seed `SEED = 20261219`. The eval split is ordered so it can be truncated cleanly from the tail, and the exact `N` is reported.
- Frozen before evaluation: the task list, verifier weights, and hypotheses live in `bench/PROTOCOL.md`. The weights are `W_PIX=1.0, W_EDGE=0.5, W_LUM=1.0, W_HIST=0.5, W_SIL=1.0`, and a test fails if the code drifts from the protocol.
- Goodhart guards: CLIP is never used in `V(C, R)`. There is a held-out novel-view check (B6). Hidden 3D parameter error (B2) is the headline metric.

### Systems compared (same tasks, equal 60 s or 120 s wall-clock budget)

| ID | Generator | Verifier | Polish | Harness |
| :--- | :--- | :--- | :--- | :--- |
| S0 | None (start scene) | n/a | n/a | Reference baseline |
| S1 | Nexus Auto (open VLM) | AI verifier (Nexus Auto VLM, BlenderGym default) | None | Official BlenderGym `inference.py` |
| S2a | Nexus Auto (open VLM) | Deterministic pixel and heatmap | None | BlendLoop headless, then official `evaluation.py` |
| S2b | Nexus Auto (open VLM) | Deterministic pixel and heatmap | Stage-2 micro-polish | BlendLoop headless, then official `evaluation.py` |
| S3 | `deepseek-v4p1-flash-1214` (standard, via Nexus) | Deterministic pixel and heatmap | Stage-2 micro-polish | BlendLoop headless (speed race) |
| S4 | `deepseek-v4p1-flash-1214-ultrafast` (same model, ultra-fast) | Deterministic pixel and heatmap | Stage-2 micro-polish | BlendLoop headless (speed race) |
| S5 | Published CVPR 2025 BlenderGym leaderboard and human baseline | n/a | n/a | Cited context only, not re-run |

List prices per 1M tokens (input, cached, output): standard $0.15, $0.003, $0.60. Ultra-fast $0.375, $0.007, $1.50.

### Hypotheses

| ID | Hypothesis | Verdict | Result (30 tasks) |
| :--- | :--- | :--- | :--- |
| H1 | S2a (deterministic verifier) has a lower median B2 ratio than S1 (AI verifier) at equal budget | FAIL | Median ratio tied: S2a 1.000 vs S1 1.000. Success rate: S1 14/30 (46.7%) vs S2a 12/30 (40.0%) and S2b 13/30 (43.3%). The AI judge edged the deterministic verifier on success rate at this budget and also leads official B1 (S1 photometric 0.00496 and CLIP 0.978 vs S2a 0.00878 and 0.974, S2b 0.00789 and 0.976). |
| H2 | S4 (ultra-fast) beats S3 (standard) on B2 and completed rounds at equal 60 s budget | PASS | S4: 4.0 median rounds and 10.13 median final B2 error. S3: 3.5 rounds and 12.79 error. Cost: S3 $0.31, S4 $1.11. |
| H3 | S2b (VLM plus micro-polish) beats S2a (VLM only) on median B2 error with less than 3 s extra wall clock | FAIL | S2b median final B2 error 13.25 vs S2a 10.36. Micro-polish did not lower the median at this budget. |
| H4 | S2b improves over the start scene (B3) on at least 65% of tasks | FAIL | 43.3% (13/30) improved, below the 65% threshold. |

Every outcome is reported as-is, including misses, failed tasks, invalid JSON rates, perspective-ambiguity traps, and cases where the deterministic verifier picked the wrong edit. All four verdicts come from `bench/results/summary.json` (30 of 30 pre-registered tasks, 15 Placement and 15 Lighting).

### Metrics (all reported regardless of outcome)

| ID | Metric | External judge | Result (30 tasks) |
| :--- | :--- | :--- | :--- |
| B1 | BlenderGym official photometric loss, CLIP similarity, chamfer distance | `evaluation.py` and Stanford goal scenes | Official `evaluation.py` (512x512 Cycles renders, CLIP ViT-B/32), photometric and CLIP: S0 0.01372 and 0.960, S1 0.00496 and 0.978, S2a 0.00878 and 0.974, S2b 0.00789 and 0.976. Lower photometric and higher CLIP are better. Chamfer is not implemented upstream (`null`). S3 and S4 have no official B1 because they ran as a 60 s race only. |
| B2 | 3D parameter error vs the hidden goal script: placement position (m) and rotation (deg); light colour (RGB distance), energy (relative %), position (m), and rotation (deg); shape-key absolute error | Hidden goal scripts | Median improvement ratio: S1 1.000, S2a 1.000, S2b 1.000 after Amendment 1. Median final B2 error: S2a 10.36, S2b 13.25, S3 12.79, S4 10.13. |
| B3 | Success rate: share of tasks where final B2 error is below start B2 error | Same | S1 14/30 (46.7%), S2a 12/30 (40.0%), S2b 13/30 (43.3%), S3 15/30 (50.0%), S4 14/30 (46.7%). S2b by family: Lighting 8/15 (53%), Placement 5/15 (33%). |
| B4 | Verifier and hybrid ablation: B1 to B3 for S1 vs S2a vs S2b at equal generator and budget | Same | H1 FAIL, H3 FAIL. On official B1, S1 beats both S2a and S2b (photometric 0.00496 and CLIP 0.978 vs 0.00878 and 0.974 for S2a, 0.00789 and 0.976 for S2b). The AI verifier produced better official renders at this budget. |
| B5 | Speed race: B1 to B3 and completed rounds for S3 vs S4 at fixed 60 s budget | Same | H2 PASS: S4 4.0 median rounds and 10.13 error vs S3 3.5 rounds and 12.79 error. S3 cost $0.31 total, S4 cost $1.11 total. |
| B6 | Held-out novel-view check: photometric and silhouette score from a second camera the loop never saw | Rendered from hidden goal scenes | S2b: held-out photometric 0.0121, silhouette IoU 0.982. The 2D match holds up in 3D from an unseen camera. |
| B7 | Economics and telemetry: USD per improved task, total tokens, prompt-cache hit %, TTFT round 1 vs round N, tok/s, `response.model` mix, invalid-JSON rate | Fireworks API telemetry and billing | S1: $5.40 total, $0.386 per improved task, cache 40.7%, invalid JSON 0%. S2b: $0.97 total, $0.074 per improved task, cache 81.4%, invalid-JSON rounds 26.8%, median 4.0 rounds. S2a: $0.94 total, $0.078 per improved task. Mean TTFT is about 3.9 to 4.5 s across rounds 0 to 9. Reasoning-model latency dominates, and cache hits do not reduce TTFT. |
| B8 | Context: published BlenderGym leaderboard and human baseline (external context, different time and model versions) | CVPR 2025 paper | Cited as external context only (`context_b8` in `summary.json`). Never re-run and never claimed as apples-to-apples. |

### Results tables (`bench/results/summary.json`, 30 tasks)

| System | Verifier / search | B1 photometric (lower better) | B1 CLIP (higher better) | Success (B3) | Median B2 ratio | Median final B2 error | Cost (USD) | Cost per improved task | Cache % | Invalid JSON | Median rounds |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S0 | start scene | 0.01372 | 0.960 | 0/30 (0%) | 1.000 | - | - | - | - | - | - |
| S1 | BlenderGym AI verifier | 0.00496 | 0.978 | 14/30 (46.7%) | 1.000 | - | $5.40 | $0.386 | 40.7% | 0% | - |
| S2a | deterministic, VLM only | 0.00878 | 0.974 | 12/30 (40.0%) | 1.000 | 10.36 | $0.94 | $0.078 | n/a (re-run) | n/a (re-run) | - |
| S2b | deterministic plus micro-polish | 0.00789 | 0.976 | 13/30 (43.3%) | 1.000 | 13.25 | $0.97 | $0.074 | 81.4% | 26.8% | 4.0 |
| S3 | standard model, 60 s race | n/a (race only) | n/a | 15/30 (50.0%) | 0.982 | 12.79 | $0.31 | $0.021 | - | - | 3.5 |
| S4 | ultra-fast model, 60 s race | n/a (race only) | n/a | 14/30 (46.7%) | 1.000 | 10.13 | $1.11 | $0.079 | - | - | 4.0 |

S3 and S4 ran as a 60 s speed race only (B2 series and rounds), so they have no official B1 scores. B1 is the mean over views of the official `evaluation.py` `selected_*` scores on 512x512 Cycles renders (photometric MSE; `n_clip = 1 - CLIP ViT-B/32 cosine similarity`). Chamfer is `null` upstream.

**Post-hoc (not pre-registered):** placement_0011 improved under all 8 systems run on it (S1, S2a, S2b, S2b-v2, S3, S3-v2, S4, S4-v2) and lighting_0008 under all 7 (S2b-v2 was placement-only), with improvement ratios of 0.06 to 0.16 and 0.18 to 0.37.

### Blend-shape (P1) extension (`bench/blendshape_instances.txt`, 10 tasks)

The list was committed before the run: `random.Random(20261219).sample` over all 85 parseable blend-shape tasks (goal keys are a subset of start keys, and every assignment is a literal shape-key value). Only S2b ran on these tasks; S1 was not run for blend shapes. Shape-key parameter error is the absolute difference between the hidden `goal.py` key value and the final state (`bench/param_error.py` and `bench/goal_parser.py`). The same amended formula and 60 s budget apply. The headline P0 tables above stay on the 30 pre-registered Placement and Lighting tasks. Blend-shape numbers live in `summary.json -> family_breakdown.blend_shapes`.

| Metric (S2b, 10 blend-shape tasks) | Value |
| :--- | ---: |
| Success (B3, final error below start error) | 6/10 (60.0%) |
| Median improvement ratio (B2) | 0.882 |
| Total cost | $0.354 |
| Official B1 (`evaluation.py`) | not run for blend shapes |

Per-task ratios: blend_shapes_0041 0.364, 0045 0.582, 0076 0.608, 0070 0.759, 0023 0.874, 0021 0.890 (improved). Misses: 0077 1.000 (no change), 0068 1.066, 0027 1.130, 0066 1.143. All 10 runs used `deepseek-v4p1-flash-1214-ultrafast` through `auto` with `reasoning_effort: "low"`.

**Served-model mix (from `response.model`):** every S2a and S2b generator turn on `model: "auto"` was served by `deepseek-v4p1-flash-1214-ultrafast` (S2b: 123 turns, all ultra-fast). S2 is therefore an ultra-fast-speed result. S3 ran `deepseek-v4p1-flash-1214` (standard) and S4 ran `deepseek-v4p1-flash-1214-ultrafast`, which makes S3 vs S4 the clean speed comparison. S1 (AI verifier on `auto`) mixed models: 2510 ultra-fast, 47 `glm-5p3-flash`, 1 `glm-5p3`, and 1 `kimi-k3p1-pro-ultrafast`. All calls used the fixed control `reasoning_effort: "low"`, with `max_tokens: 4096` (8000 in the S1 plug-in).

### Post-freeze placement check: S2b vs S2b-v2 (15 pre-registered Placement tasks)

Amendment 2 (`bench/PROTOCOL.md`) changed the loop. It now sends each round's accepted, rejected, duplicate, and no-op candidates back to the model in the next round message, and it uses a 0.01% stall threshold. S2b-v2 ran on the same 15 pre-registered Placement tasks with the same goals, verifier weights, model (`auto`), `reasoning_effort: "low"`, micro-polish, and 60 s budget. Results are stored under `per_system["S2b-v2"]` in `bench/results/instances/*.json`. S2b rows and the headline tables above are unchanged. The machine-readable block is `summary.json -> post_freeze_placement`.

| Check | Tasks | Improved / unchanged / worse | Median ratio S2b to S2b-v2 | Improved tasks S2b to S2b-v2 | Stop reasons S2b | Stop reasons S2b-v2 |
| :--- | ---: | :---: | :---: | :---: | :--- | :--- |
| post-freeze, placement only | 15 | 4 / 9 / 2 | 1.000 to 1.000 | 5/15 to 4/15 | stall 14, budget 1 | stall 12, budget 3 |

S2b-v2 did not improve the Placement split. Wins: placement_0012 0.155 to 0.081, placement_0017 0.324 to 0.048, placement_0039 1.063 to 1.000, and placement_0049 1.199 to 1.000. The last two only avoided a worse-than-start move, so they still count as not improved. Losses: placement_0031 0.583 to 1.000 (lost an improvement; no edit was accepted) and placement_0036 1.174 to 1.406 (moved and scaled the sofa). Nine tasks tied, including placement_0011 and placement_0035, whose identical edits differ by less than 1e-6 float noise. Total: 55 rounds and $0.711. Served-model mix: 52 `deepseek-v4p1-flash-1214-ultrafast` and 3 `glm-5p3-flash` (the text-only model was routed by `auto` on placement_0011, placement_0036, and placement_0039).

### Post-freeze race: S3-v2 vs S4-v2 (fast lane, 30 P0 tasks)

Amendment 3 (`bench/PROTOCOL.md`) pre-registered S3-v2 (standard model) and S4-v2 (ultra-fast model) behind a `fast_lane` flag. The fast lane asks for structured JSON output with a parser fallback, caps output at 8,894 tokens (measured p95 valid completion plus 50%), fires 4 single-candidate requests at once and renders each as it returns, and does not stop on stall before the 60 s budget. Results are stored under `per_system["S3-v2"]` and `per_system["S4-v2"]`, with race blocks under `race["S3-v2"]` and `race["S4-v2"]`. S2b, S2b-v2, S3, and S4 rows and headline tables are unchanged. The machine-readable block is `summary.json -> post_freeze_race`.

| System (model) | Median rounds | Median final B2 error | Median ratio | Improved tasks | Rounds with an invalid candidate | Cost | Median wall time |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S3-v2 (`deepseek-v4p1-flash-1214`) | 3.0 | 14.060 | 1.000 | 14/30 | 36.4% | $1.11 | 79.4 s |
| S4-v2 (`deepseek-v4p1-flash-1214-ultrafast`) | 5.0 | 10.808 | 0.970 | 15/30 | 51.7% | $5.33 | 68.9 s |

**H5 (post-freeze): PASS.** S4-v2 completed more rounds in 60 s (5.0 vs 3.0) and reached lower median final B2 parameter error (10.81 vs 14.06). Caveats: the round-level invalid-JSON rate is higher than S2b's 26.8% because each fast-lane round fires 4 independent requests, so a round is marked invalid when any of the four candidates fails parsing or DSL validation. Structured output was requested and accepted by both models, checked with a one-call probe. The saved ablation rows keep the combined invalid count. Median wall times exceed 60 s because the race clock starts before worker-pool startup and includes the final round's overrun; the relative comparison is unchanged. S4-v2 cost $5.33 total ($0.355 per improved task) vs S3-v2 $1.11 ($0.079). By family: Placement median rounds 2 vs 4 (error 5.03 both, improved tasks 7/15 vs 8/15), Lighting median rounds 5 vs 9 (error 162.9 vs 168.5, improved tasks 7/15 both). One transient DNS failure stopped S4-v2 at 18 of 30 tasks. The runner was made resumable on `TransportError` and resumed without duplicating tasks.

**Why fast lane costs more and fails more often.** `bench/analyze_fast_lane.py` reads only the committed rows. S4-v2 cost $5.33 vs $1.11 for S3-v2 (4.8x; 5.5x S2b) because each round fires 4 full-prompt requests and it ran 1.7x more rounds than S2b: prompt tokens were 25.4M vs 4.28M for S2b (5.9x; pooled about 121k per round vs about 35k; median per task 132.8k vs 28.2k per round). Cache hit was higher (91.2% vs 81.4% for S2b and 83.8% for S3-v2), but cached input is still billed ($0.007 per million tokens on ultra-fast vs $0.003 on standard) and S4-v2 is on the 2.5x ultra-fast price tier. Prompt-side cost is only about $1.00 of $5.33. About $4.33 (implied 2.9M completion tokens, about 13.8k per round vs 3.5k for S2b) comes from four single-candidate responses per round. Invalid rounds rose to 51.7% (S4-v2) and 36.4% (S3-v2) vs 26.8% (S2b). The committed rows do not record the requested split into JSON parse failures, DSL validation reasons, or API errors. S3-v2 and S4-v2 rows keep only aggregate telemetry: rounds_total, prompt_tokens, cached_tokens, invalid_rounds, and model_mix. S2b rounds keep only the combined invalid_json_count. No API errors are recorded, and all 30 rows completed. That split cannot be computed without new logs. A round is marked invalid when any of its 4 independent requests fails. S2b's candidate-slot invalid rate is 7.7%, which would predict a 27.5% round rate under independence. The observed 51.7% therefore also implies a higher per-request failure rate (about 16.6% estimated vs 7.7%; S3-v2 about 10.7%). Placement fails more often than Lighting (S4-v2 61.2% vs 47.2%; S3-v2 62.1% vs 27.2%).

Misses (19 tasks where at least one system failed to improve; ratio S3-v2 / S4-v2): lighting_0012 34.700 / 5.128, lighting_0013 35.919 / 36.623, lighting_0016 0.815* / 1.564, lighting_0019 0.954* / 1.070, lighting_0032 2.535 / 1.307, lighting_0034 1.066 / 0.265*, lighting_0035 8.928 / 2.951, lighting_0036 250.169 / 251.199, lighting_0037 1.911 / 1.753, lighting_0040 1.092 / 0.618*, placement_0020 1.000 / 0.025*, placement_0035 1.000 / 0.939*, placement_0036 1.219 / 1.243, placement_0037 1.000 / 1.000, placement_0039 0.914* / 1.081, placement_0042 1.000 / 1.000, placement_0045 1.043 / 1.296, placement_0048 1.000 / 1.051, placement_0049 1.000 / 1.060. An asterisk marks an improved task.

### Disclosures and amendments

**Amendment 1 (December 20, 2026, post-run, disclosed): light energy error denominator.** The protocol was frozen before evaluation. After the S2a and S2b runs, review found a bug in `bench/param_error.py`. Energy error was a percentage of each light's own goal energy, so a light whose goal is 0 W scored any non-zero final value as millions of percent, capped at 1e6. lighting_0011 is the clearest case. Its goal has one 400 W light and five 0 W lights. BlendLoop ended at 400.1 W on the main light with about 34 W of spill on two side lights, which is close to the goal, yet it scored 20,000x worse than the all-dark start. The fix uses `100 * |final - goal| / max(brightest goal-light energy, 1 W)` from the goal scene only, used the same way for start and final. No re-run was needed for S2b: results were recomputed from saved `start.py`, `goal.py`, and `best_edits` with `bench/recompute_results.py`. S2a was re-run once under the amended metric. Frozen weights, tasks, budgets, and hypotheses are unchanged. Full text is in `bench/PROTOCOL.md` (Amendment 1).

| S2b (same runs, same edits) | Old (per-light denominator) | New (goal-scene reference) |
| :--- | ---: | ---: |
| Success rate (B3) | 10/30 (33.3%) | 13/30 (43.3%) |
| Lighting success | 5/15 (33%) | 8/15 (53%) |
| Lighting median ratio | 1.383 | 0.908 |
| Placement success and median ratio | 5/15 and 1.000 | 5/15 and 1.000 (unchanged) |
| Mean improvement ratio | 33310 | 13.1 |

S2a pre-amendment rows (success 11/30, median 1.000, lighting 6/15 median 1.354, $0.766) lacked saved `best_edits` and were replaced by the amended re-run: success 12/30 (40.0%), lighting 6/15, placement 6/15, $0.94.

**Other disclosures:**

- **Text-only model slipped through `auto` once.** During S1, one of the 2,560 generator and verifier calls on `model: "auto"` was served by the text-only `glm-5p3`. The S1 model mix was 2,510 `deepseek-v4p1-flash-1214-ultrafast`, 47 `glm-5p3-flash`, 1 `glm-5p3`, and 1 `kimi-k3p1-pro-ultrafast`. The client logged the served model through `response.model` and flags text-only models, and the run continued.
- **S3 and S4 asset overwrite fixed.** The 60 s race run briefly overwrote some headline S2b image assets. The original S2b assets were restored, and ablation-system assets are now named `<instance_id>_<system>_...` so systems cannot collide. `bench/results/summary.json` and the site were rebuilt from the corrected files.
- **lighting_0037 (S2b) proposal re-scored.** `evaluation.py` dropped the S2b proposal for lighting_0037 because of a render and export mismatch. It was re-rendered and scored with the official scripts, so the S2b B1 number includes it.
- **Final B7 race costs.** S3 cost $0.31 total ($0.021 per improved task). S4 cost $1.11 total ($0.079 per improved task) over the 30-task race.
- **Mixed speeds in S2.** Every S2a and S2b turn on `auto` was served by the ultra-fast model, so S2 is an ultra-fast-speed result, not standard speed.
- **Placement ratio 1.000.** 7 Placement tasks ended at ratio exactly 1.0. All 7 have `stop_reason = "stall"` and `best_edits = []` after 3 rounds. The loop found no candidate better than the start scene; this is not an early stop or a crash. Placement success was 5/15 for S2b and 6/15 for S2a.
- **lighting_0036 (miss).** Ratio 288.8 is a real verifier and 3D mismatch. The verifier accepted a 2D-matching edit whose hidden 3D light parameters were far from the goal. It is not a formula artifact.
- **Honest misses** (worst 5 by improvement ratio, from `summary.json`):

| Task | Family | Tag | Ratio | Root cause |
| :--- | :--- | :--- | ---: | :--- |
| lighting_0036 | lighting | invalid-json | 288.8 | Model returned invalid JSON or DSL in at least one round; verifier accepted a bad 3D match. |
| lighting_0013 | lighting | perspective-ambiguity | 49.8 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0012 | lighting | perspective-ambiguity | 30.4 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0032 | lighting | perspective-ambiguity | 2.47 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0037 | lighting | invalid-json | 1.68 | Model returned invalid JSON or DSL in at least one round. |

- **Live site.** [The results site](https://rmonsur.github.io/blendloop/) is rebuilt from the real rows in `bench/results/` (30 P0 tasks and 10 blend-shape tasks, not the mock dataset). It has a home page and seven pages: Curtain wipe, Round explorer, Speed race, Results and ablations, Honest misses, Photo-to-scene, and [Play: You vs BlendLoop](https://rmonsur.github.io/blendloop/play/). The Play page is a static three.js challenge with the locked voxel island, a 60 s timer, and a JavaScript port of `score.py` checked against all 10 committed result states. Its BlendLoop playback is labelled as a recorded run, and the page makes no API calls.

### Engineering measurements (Blender 5.3.1, 10-core Apple Silicon, 256x256)

- Worker pool startup (4 daemons): about 5 s. Warm Workbench render: 12 to 16 ms sequential, about 25 to 45 ms per worker when 4 render in parallel (about 46 to 52 ms wall time for 4 candidates). EEVEE at 8 samples: about 475 ms for the first render in a fresh process, about 100 to 186 ms warm. Reset, apply, and render restores the baseline exactly (max depth difference 0.000000).
- Headless end-to-end smoke test on a synthetic 2-object placement scene (real workers, verifier, loop, and micro-polish; fake VLM transport): 3 rounds, V 1.2576 to 0.9476, and the winner moved the Chair to the target x = 0.400 in about 7.5 s including worker startup. Live benchmark numbers are in the tables above.

---

## Voxel diorama (photo-to-scene)

A blocky voxel-style diorama (island, house, trees, lamp posts, rocks) built from cubes in our own palette. A hidden goal version moves and rotates five objects and changes the lighting to a sunset mood. BlendLoop matches it using only the existing Placement and Lighting edit families. We wrote the goal ourselves, so we can measure 3D parameter error the same way BlenderGym does. Full details, images, and commands are in `demo/voxel_diorama/README.md`.

**Loop movie:** `demo/loop_movie/out/variant_04.mp4` is a 21.5 s, 1080p, 24 fps EEVEE replay of the logged post-freeze `variant_04` run. It shows a ghost preview of each round's candidate pose, the accepted edits sliding into place, a residual-heatmap inset, an overlay with round, V, served model, tokens per second, and cost, and a cross-fade to the locked reference. Rebuild it with `blender -b --python demo/loop_movie/make_movie.py`. Details are in `demo/loop_movie/README.md`.

| Metric | Start | Final |
| :--- | ---: | ---: |
| Verifier V (lower better) | 0.9773 | 0.9551 |
| Placement position error (m) | 0.477 | 0.394 |
| Placement rotation error (deg) | 3.51 | 3.51 (no rotation proposed) |
| Light colour RGB distance | 0.351 | 0.193 |
| Light energy relative % | 10.46 | 6.76 |
| Improvement ratio (final / start) | - | 0.7335 (improved) |

### Locked voxel demo (`demo/voxel_diorama/locked/`, 5 pre-registered variants)

The locked pipeline commits the hidden goal variants (`goals/LOCK.json` and `variant_01..05.json`, commit `493841c`) before any run. It renders the reference from the locked goal with `render_reference.py`, runs BlendLoop seeing only the reference PNG and the start scene with `run_loop.py` (60 s, `reasoning_effort: "low"`), and scores against the hidden goal with `score.py`. All 5 variants ran. Every result cites the lock commit, and failures are reported as-is in `demo/voxel_diorama/locked/out/summary.json`.

| Variant | Ratio (final / start mean position error) | Improved | Within 0.5 m | Cost |
| :--- | ---: | :---: | ---: | ---: |
| variant_01 | 2.056 | no | 3/7 (start 4/7) | $0.034 |
| variant_02 | 0.743 | yes | 4/7 | $0.049 |
| variant_03 | 1.064 | no | 3/7 (start 4/7) | $0.044 |
| variant_04 | 1.069 | no | 4/7 | $0.039 |
| variant_05 | 1.000 | no | 4/7 | $0.084 |

1 of 5 improved on the locked set. The earlier single unlocked run is kept as the qualitative example. Every turn was served by `deepseek-v4p1-flash-1214-ultrafast`.

**Post-freeze S2b-v2 re-run** (`demo/voxel_diorama/locked/out-post-freeze/`, same locked goals and scoring, with the pre-freeze `out/` left untouched beside it). The loop now sends each round's accepted, rejected, duplicate, and no-op candidates back to the model and counts 0.1 to 0.3% V gains as progress (Amendment 2 in `bench/PROTOCOL.md`). No goals, references, verifier weights, model, or 60 s budget changed.

| Variant | Pre-freeze ratio | Post-freeze ratio | Improved (pre to post) | House yaw error (post) | Stop (post) | Cost (post) |
| :--- | ---: | ---: | :---: | ---: | :--- | ---: |
| variant_01 | 2.056 | 1.100 | no to no | 45.0 deg | stall | $0.114 |
| variant_02 | 0.743 | 0.916 | yes to yes | 30.0 deg | stall | $0.076 |
| variant_03 | 1.064 | 0.972 | no to yes | 30.0 deg | budget | $0.088 |
| variant_04 | 1.069 | 0.850 | no to yes | 0.0 deg | budget | $0.096 |
| variant_05 | 1.000 | 1.000 | no to no | 10.0 deg | stall | $0.066 |

3 of 5 improved post-freeze (was 1 of 5). Mean ratio 0.968 (was 1.186), rounds 4 to 6 (was 3 to 5), total cost $0.439 (was $0.250). Caveats: variant_01 still fails and its House yaw error got worse (0 to 45 deg). variant_05 only found a House rotation, so its position ratio stayed 1.000. Two variants used the full 60 s budget, and the rest still stopped on stall.

### Stretch: two-view verifier (`demo/voxel_diorama/locked2/`, 5 new locked goals)

To test the 2D-versus-3D miss directly, we added a second fixed camera (`Camera2` at `(-11, -9, 17)`, on the opposite side of the island) behind an optional two-view path. The worker renders both cameras, the verifier scores both (`verifier.score_views`, with V equal to the mean of the two view scores), and the prompt still shows the primary view. New goals were generated with seed 20261220 and committed before any run (`locked2/goals/LOCK.json`, commit `f0c2f97`). The generator checks visibility from both cameras. A single-view control ran the unchanged pre-freeze loop on the same locked2 goals so the comparison is paired.

| Variant | Single-view ratio (improved) | Two-view ratio (improved) |
| :--- | ---: | ---: |
| variant_01 | 0.937 (yes) | 1.011 (no) |
| variant_02 | 0.680 (yes) | 0.369 (yes) |
| variant_03 | 0.756 (yes) | 0.711 (yes) |
| variant_04 | 1.049 (no) | 1.000 (no) |
| variant_05 | 0.823 (yes) | 1.000 (no) |
| **Total improved** | **4/5** | **2/5** |

The stretch did not work on this set. The two-view verifier won on 2 variants (variant_02 and variant_03) and lost on 3, finishing with 2 of 5 improved vs 4 of 5 for the single-view control. Caveats: 5 variants is a small set. The prompt still shows only the primary render and heatmap, so the model never sees the second view. The two views are averaged 50/50 without retuning weights. The locked2 goals use a new seed, so these numbers are not comparable to the earlier `locked/out-post-freeze` result of 3 of 5. The optional two-view path stays behind a default-off setting, single-view code and earlier results are unchanged, and the negative result is reported as-is. Assets and JSON are in `demo/voxel_diorama/locked2/out/` (two-view) and `locked2/out-single-view/` (control).

### Real input: guard tower example (`demo/showcase/`, qualitative)

This run uses the user's own voxel guard tower image. No hidden goal exists for an external image and there is no success claim, so this is a qualitative before-and-after example that reports only the verifier V. A rough block-out scene (stone base, wooden mid section and ladder, railed platform, stepped roof, flag, and lantern on a grey backdrop) starts slightly off in placement and lighting. BlendLoop runs with Placement and Lighting scope, a 60 s budget, `reasoning_effort: "low"`, and `model: "auto"`.

- Run 1 (`demo/showcase/`, kept unchanged): V 1.1050 to 1.0619 (ratio 0.9609) in 4 rounds, $0.0694 (3 turns `deepseek-v4p1-flash-1214-ultrafast`, 1 turn `glm-5p3-flash`). The winning edits lowered the Roof to `[-0.16, 0.30, 4.42]` and dimmed KeyLight from 380 to 240 and FillLight from 160 to 110. The Flag was a separate object then, so lowering the Roof left it floating.
- Run 2 (`demo/showcase/run2/`, after parenting the Flag pole and cloth to the Roof so they move together): V 1.1050 to 1.0604 (ratio 0.9597) in 5 rounds (stop `stall`), $0.0650, all 5 turns ultra-fast. The winning edits lowered the Roof to `[-0.30, 0.18, 4.57]` (the Flag follows it) and dimmed KeyLight from 380 to 240 and FillLight from 160 to 100.

Images are in `demo/showcase/run2/side_by_side.png` (reference, start, final), `reference.png`, `start.png`, `final.png`, `run_log.txt`, and `showcase.json`. Run 1 files remain beside it. Reproduce with `blender -b --python demo/showcase/run_showcase.py -- --out demo/showcase/run2` and `.venv/bin/python demo/showcase/make_strip.py --dir demo/showcase/run2`.

### Generation test: blockout BEFORE vs AFTER (`bench/generation_test/`)

Pre-registered in `bench/generation_test/PROTOCOL.md` (commit `3b332f6`) before any image was generated. One Higgsfield model (Nano Banana Pro, image-to-image) used the blockout as the structure reference with the same prompt and settings for both sides, 4 images per side. Scoring uses only the loop's verifier on the same 256x256 center crop: V against the approved frame, plus the silhouette term alone. **Median V: BEFORE 0.2712 vs AFTER 0.4281, so BEFORE wins the primary metric.** Median silhouette term: BEFORE 0.7499 vs AFTER 0.7371, a narrow AFTER win. All 8 values are in `bench/generation_test/result.json` (BEFORE 0.2238, 0.3186, 0.3201, 0.2143; AFTER 0.4290, 0.4272, 0.4840, 0.1757; AFTER has the single lowest V but the worse median). The 1920x1080 three-panel comparison using each side's median-V image is `demo/generation_test/side_by_side.png`. Stated bias: the AFTER blockout came from BlendLoop run 2, which was tuned to lower the verifier V on this same reference image, which favours AFTER. The result is reported as-is.

## Results site (`site/`)

A zero-login, offline static site generated from `bench/results/*.json`. It has a main home page with a big add-on download and links to 7 pages: Curtain wipe, Round explorer, Speed race, Results and ablations, Honest misses, Photo-to-scene, and Play: You vs BlendLoop. Every page shares a black navigation bar with white text, highlights only the current page, and opens with a plain explanation of what the page shows and why it matters. Each results page is generated from the saved JSON. The Play page is a static three.js challenge copied into the site.

- Published URL: **https://rmonsur.github.io/blendloop/**
- Build locally: `.venv/bin/python site/build_site.py bench/results site/dist` (use `site/mock_results` for the mock dataset; add `--addon-zip dist/blendloop-addon.zip` or `--no-addon` to control the download). Schema is in `site/README.md`.
- Deploy: `.github/workflows/pages.yml` packages the add-on zip, builds `site/dist` from `bench/results` when present (otherwise `site/mock_results`), and deploys with `actions/deploy-pages` once **Settings > Pages > Source: GitHub Actions** is enabled. The manual alternative `site/deploy.sh` publishes to the `gh-pages` branch. The zip is gitignored, so CI rebuilds it fresh.

---

## Honest limits

- **No general "do anything in Blender" chat.** The safe edit DSL covers 4 bounded edit families. Anything else is out of scope by design.
- **P0 scope is Placement and Lighting.** Blend Shapes is P1. Geometry Nodes and Materials are P2 and are not claimed as evaluated unless run.
- **No claims beyond the evaluated tasks.** Published BlenderGym numbers are external context only, never apples-to-apples re-runs.
- **Zero closed-weight models** in the build, runtime, or benchmark. `model: "auto"` can mix standard and ultra-fast open models per call. The clean speed comparison is S3 vs S4, and `response.model` is logged on every call.
- **2D-to-3D ambiguity.** A single-view pixel score can prefer a 2D match that is wrong in 3D. The depth and silhouette term (B2 and B6) and hidden 3D parameter error (B2) are the guards, and misses are published.
- **Verifier weights** were tuned on a small dev split, and results use the frozen weights only. The one post-freeze metric change (the light energy error denominator, Amendment 1) is disclosed above with old and new numbers.
- **Budget and speed.** S2a and S2b ran on `model: "auto"`, which routed every turn to the ultra-fast model, so S2 is an ultra-fast result. S3 vs S4 is the controlled speed comparison. H1, H3, and H4 failed at 60 s. The deterministic verifier did not beat the AI judge on this split.
- **Official B1 scores.** The AI verifier (S1) leads official B1 (photometric 0.00496 and CLIP 0.978) over S2a (0.00878 and 0.974) and S2b (0.00789 and 0.976), which matches its edge on success rate. S3 and S4 are race-only and have no official B1. Chamfer distance is not implemented in upstream `evaluation.py`.
- **Two-view stretch (locked2).** A second camera in the verifier did not improve the 5 locked2 voxel goals (2 of 5 improved vs 4 of 5 for the single-view control on the same goals). It is reported in full above and kept behind an optional default-off path.
- **Placement stall cases.** 7 Placement tasks ended with ratio 1.000 (`stop_reason = "stall"`, `best_edits = []`). The loop found nothing better than the start scene within its 3-round stall window. These pre-freeze S2b results ran before Amendment 2 (S2b-v2: round-outcome feedback in the prompt and a 0.01% stall threshold) and are kept untouched. The S2b-v2 Placement re-run is reported above: 4 improved, 9 unchanged, 2 worse, with improved tasks going from 5/15 to 4/15. The loop change helped the locked voxel demo (1/5 to 3/5) but did not improve the benchmark Placement split.
- **Output cap on reasoning models.** With `reasoning_effort: "low"` and `max_tokens: 4096` (8000 in the S1 plug-in, 8192 in the voxel demo), the served model still truncates multi-image rounds sometimes. Those rounds are counted in `invalid_json_count` (26.8% of S2b rounds) rather than hidden.
- **Reference handling.** Reference images are center-cropped to a square and resized to 256x256 before scoring and before being sent to the model (JPEG data URI, PNG fallback). `ttft_ms` in telemetry is the non-streaming request wall time, and `tps = completion_tokens / wall_s`.
- **Heatmap text labels** (Q1 to Q9 and object names) are not drawn into the image. The exact labels live in the `quadrant_errors` JSON and the panel labels.
- **Worker IPC hardening** (per-worker token and HMAC handshake, secret file, path confinement) guards against other local processes, not a same-user attacker on the same machine.
- **EEVEE first render** in a fresh daemon process pays shader compilation (about 0.5 to 1 s per worker). Workbench is the default for placement-only tasks.
- **Dataset license.** BlenderGym-Open has no license file. Its code and data are cloned and downloaded by `bench/setup_blendergym.sh` into ignored directories and are never vendored or re-hosted in this repository.

---

## Reproduce

```bash
# 1. Environment (Python 3.10 via uv) and tests
uv venv --python 3.10 .venv
uv pip install --python .venv/bin/python pytest numpy
.venv/bin/python -m pytest

# 2. Add-on zip (Blender 5.3.1: Install from Disk)
./scripts/package_addon.sh

# 3. Benchmark setup (BlenderGym clone, pinned Blender 3.6, dataset; ignored dirs)
bench/setup_blendergym.sh
#    Then run S1 (official harness), S2a and S2b (headless loop), S3 and S4 (speed race),
#    and the external evaluators. See bench/SPIKE_B_NOTES.md and bench/PROTOCOL.md.

# 4. Static site
.venv/bin/python site/build_site.py bench/results site/dist
```

Key entry points: `addon/blendloop/runner.py` (`prepare_run`, `execute_run`, `run_loop_in_scene`), `addon/blendloop/loop.py` (`run_loop`), `bench/run_loop.py`, `bench/param_error.py`, and `site/build_site.py`. Protocol and data shapes are documented in `addon/README.md` and `site/README.md`.

---

## Credits and license

- **BlenderGym:** Gu, Huang, Je, Yang, and Guibas (Stanford University), *BlenderGym: Benchmarking Foundational Model Systems for Graphics Editing*, CVPR 2025 Highlight, arXiv:2504.01786. We credit the authors and use their harness, evaluator, and answer key only through `bench/setup_blendergym.sh`. No BlenderGym code is vendored, and the dataset is not re-hosted.
- **Blender** is a trademark of the Blender Foundation. This project is an independent add-on.
- **License:** MIT. The full text is in `LICENSE` and below. Third-party components remain under their own terms and are not redistributed here.

## License

MIT License

Copyright (c) 2026 Reshad Monsur

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
