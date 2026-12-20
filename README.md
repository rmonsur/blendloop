# BlendLoop

**Nexus for Blender, judged by BlenderGym.** A Blender 5.3 add-on that matches a
scene to a reference image with open-weight vision models on Fireworks Nexus
and a deterministic pixel + residual-heatmap verifier that checks every edit
against the reference before it is applied.

**Try it:** [You vs BlendLoop](https://rmonsur.github.io/blendloop/play/) —
drag the locked voxel objects in 60 seconds, get scored with the same formula
as `score.py`, then watch BlendLoop's recorded run on the same variant. No
login, no key, no API calls.

## For judges

- **Use of Nexus:** every proposal and verifier turn goes through Fireworks
  Nexus (`model: "auto"`, zero closed-provider headers); `response.model` is
  logged on every turn and the served-model mix is disclosed — see the
  [results tables](#results-tables-benchresultssummaryjson-30-instances) and
  `bench/results/summary.json`.
- **Originality:** a deterministic pixel + residual-heatmap verifier (zero AI,
  pure numpy) decides every edit, so the model never grades its own work — see
  [What BlendLoop Is](#what-blendloop-is) and `addon/blendloop/verifier.py`.
- **Ambition:** a pre-registered BlenderGym benchmark (30 tasks), locked voxel
  goals, published misses and a post-freeze loop re-run — see
  [Benchmark Design](#benchmark-design-blendergym-pre-registered) and
  `bench/PROTOCOL.md`.
- **Works end to end:** installable Blender 5.3 add-on, headless benchmark
  runner, locked voxel demo and live explorer —
  [Install](#install-30-seconds-blender-531),
  [Reproduce it](#reproduce-it), https://rmonsur.github.io/blendloop/.
- **Built during the hackathon:** first commit
  [`a7e5b33`](https://github.com/rmonsur/blendloop/commit/a7e5b33) on Dec 19,
  2026 at 20:50 Dhaka time. Claude Code was the coding assistant, outside
  Nexus; every BlendLoop model call goes through Fireworks Nexus.

---

## Reproduce it

No API key needed (under a minute):

```bash
.venv/bin/python scripts/reproduce.py
```

It verifies the locked voxel goal hashes, re-scores `locked/out/` and
`locked/out-post-freeze/` and diffs every `result.json`, and re-runs
`bench/summarize.py` against `bench/results/summary.json`. Expected output:

```text
[PASS] Voxel goal hashes match LOCK.json  (OK: all goal files match LOCK.json, 0.05s)
[PASS] Re-score out matches committed result.json  (5/5 variants match, 0.33s)
[PASS] Re-score out-post-freeze matches committed result.json  (5/5 variants match, 0.33s)
[PASS] bench/results/summary.json matches a fresh summarize run  (n=40, 6 systems, 0.08s)
total: PASS 4/4 checks in 0.79s
```

With a key, rerun one locked voxel variant live into a temp directory (the key
is read from the environment and never printed):

```bash
set -a; . ./.env.local; set +a
.venv/bin/python scripts/reproduce.py --live variant_04
```

---

## 30-Second Pitch

> **BlendLoop** is a Blender add-on that matches a 3D scene to a reference
> image in about a minute, giving indie game devs and filmmakers better
> placement and lighting without hours of manual tweaking. Unlike
> `blender-mcp`, which blindly runs chat prompts, BlendLoop pairs open-weight
> vision models on Fireworks Nexus with a deterministic pixel-and-heatmap
> verifier that checks every edit against the reference before applying it.
> Turn-by-turn routing on Fireworks lets us run about 16 checked candidates in
> a minute for pennies per scene. I make AI-generated games and films on a
> small budget, and I built this so 3D AI stops guessing blindly. This week we
> shipped the live add-on and benchmarked it against the CVPR 2025 BlenderGym
> answer key — every win and miss published.

---

## What BlendLoop Is

1. Point BlendLoop at a **reference image** (a render, concept art, or movie
   still) and pick what it may change: **object placement**, **lighting**,
   **shape keys**, or **materials**.
2. An open-weight vision model routed through **Nexus Auto** (`model: "auto"`,
   zero closed-provider headers) proposes `K = 4` candidate edits in a compact,
   safe **JSON edit DSL** — never arbitrary Python in your live session.
3. A **persistent pool of warm headless Blender workers** renders each
   candidate in ~150-300 ms, and a **deterministic pixel + residual-heatmap
   verifier** (zero AI, pure numpy) scores it against the reference.
4. The loop feeds an **annotated signed spatial residual heatmap** plus a 3x3
   quadrant error table back into the model for semantic jumps, runs a
   **zero-token deterministic micro-polish** on the top beam candidate, and
   applies the verified winner as a single undoable step (`Ctrl+Z` safe).

**Why it is different from existing Blender AI tools:** no chat panel and no
blind command execution. Every proposal is validated against the scene graph
and user scope, rendered in parallel, scored by a deterministic verifier, and
audited in `BlendLoop_log`. CLIP is never used inside the loop.

### Safe Edit DSL (4 bounded families)

| Op | Fields | Bounds |
| :--- | :--- | :--- |
| `set_transform` | `object`, `location`, `rotation_euler_deg`, `scale` | location inside scene bbox + 50% margin; scale in `[0.05, 20]` |
| `set_light` | `light`, `color`, `energy`, `location`, `rotation_euler_deg` | colour channels in `[0, 1]`; energy in `[0, 1e5]` W |
| `set_shape_key` | `object`, `key`, `value` | within the key's `[min, max]` |
| `set_material_input` | `object`, `material`, `node`, `input`, `value` | socket arity/type enforced; colour channels in `[0, 1]` |

Validation rejects unknown names, non-finite or out-of-bounds values, unknown
fields, out-of-scope targets and locked objects. Application is atomic
(journaled rollback on any failure). Invalid model output is retried once with
the exact validation error and counted in telemetry.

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

BENCHMARK & EXPLORER (same machine, unattended)
bench/setup_blendergym.sh -> bench/fireworks_plugin.py (S1) + bench/run_loop.py (S2/S3/S4)
  -> bench/param_error.py (B2/B3) + bench/export_metadata.py -> official evaluation.py (B1)
  -> bench/results/*.json + assets/*.png -> site/build_site.py -> GitHub Pages explorer
```

**Per round:** static prefix (system schema + scene JSON with projected 2D
boxes + reference image) stays byte-identical for prompt caching; only the
dynamic tail (current-best render + signed residual heatmap + quadrant error
JSON + top-3 history) is appended. `K = 4` candidates are validated, rendered
in parallel, verified, merged into a beam of width 2; a new leader gets 12
evaluations of coordinate + Nelder-Mead micro-polish (position 0.08 -> 0.015 m,
rotation 8 -> 1.5 deg, energy 15% -> 3%). The loop stops on wall-clock budget,
or after 3 consecutive rounds with < 0.01% improvement (0.5% in the pre-freeze
S2a/S2b/S3/S4 runs).

**Signed spatial residual heatmap:** per-pixel `delta = reference - candidate`.
Red = reference brighter (candidate too dark / missing geometry), blue =
candidate brighter (excess geometry), neutral dark grey = matched (`|delta| <
0.05`), with a 3x3 quadrant grid and wireframes of in-scope object boxes. The
companion `quadrant_errors` JSON gives `l2` and `luma_delta` per quadrant.

---

## Install (30 seconds, Blender 5.3.1)

```bash
./scripts/package_addon.sh        # builds dist/blendloop-addon.zip (not committed)
```

1. In Blender 5.3.1: **Edit > Preferences > Add-ons > Install from Disk...**
   and select `dist/blendloop-addon.zip` (zip layout: `blendloop/__init__.py`,
   modules, bundled `blendloop/prompts/`).
2. Enable **BlendLoop**.
3. In the add-on preferences, paste your Fireworks Nexus API key
   (`subtype=PASSWORD`, stored only in Blender user preferences). For headless
   runs export `BLENDLOOP_FW_KEY` instead — it takes precedence. The key is
   never written to `.blend`, logs, or telemetry.

## How to Run

1. In the 3D Viewport press `N` and open the **BlendLoop** tab.
2. **Select** the objects BlendLoop may move (Placement = selected objects;
   Lighting = selected lights, or all lights if none are selected; Shape Keys =
   active object; Materials = selected or all objects).
3. Choose a **Reference** image with *Select Reference Image...* (file browser,
   PNG/JPEG/WebP, max 10 MB) or *Capture Current Render*. A path loaded from a
   saved `.blend` is refused until re-selected in this session.
4. Tick the scope checkboxes, optionally type a 1-line constraint (for example
   `keep the chair fixed`), pick a 15/30/60 s budget and the micro-polish
   toggle, then press **Run**.
5. Each round streams into the **4-up filmstrip** (V score stamps, best
   highlighted) and the **telemetry pill** (`served_model · tok/s · cache% ·
   $est`). **Diff Lens** swaps thumbnails for the signed residual heatmaps.
6. **Apply Winner** (or **Apply Candidate 1-4**) applies the edits as one
   undoable step; **Before / After** toggles the pre-run baseline; **Discard**
   clears the run. Every apply appends an audit JSON line to the `BlendLoop_log`
   text block.

Headless checks:

```bash
.venv/bin/python -m pytest          # engine + packaging + site tests
blender -b --python <smoke_script>  # register add-on, run loop on a temp scene
```

---

## Benchmark Design (BlenderGym, pre-registered)

**External answer key:** BlenderGym (CVPR 2025 Highlight, Stanford) — 245
hand-made scenes across 5 families, each with a start scene, goal scene,
renders, edit description and a hidden ground-truth goal script. We use the
**official harness and evaluator** on a pre-registered stratified set and also
score **3D parameter error directly against the hidden goal scripts**, which the
loop never sees. Placement and Lighting run on the harness's Blender 3.6.0;
the live add-on targets Blender 5.3.1. The Blender version is recorded in every
result JSON.

- **P0 families:** Placement + Lighting (target 15 + 15 = 30 instances).
- **P1 family:** Blend Shapes. **P2:** Geometry Nodes, Materials.
- **Split:** dev split (2 per family, tuning only) and eval split with fixed
  seed `SEED = 20261219`, ordered so it can be truncated cleanly from the tail
  (exact `N` reported).
- **Frozen before eval:** instance list, verifier weights and hypotheses live
  in `bench/PROTOCOL.md` (weights are currently placeholders in
  `verifier.py`: `W_PIX=1.0, W_EDGE=0.5, W_LUM=1.0, W_HIST=0.5, W_SIL=1.0`;
  the drift test fails if they diverge once frozen).
- **Goodhart guards:** CLIP is never used in `V(C, R)`; held-out novel-view
  check (B6); hidden 3D parameter error (B2) is the headline metric.

### Systems Compared (identical instances, equal 60 s or 120 s wall-clock budget)

| ID | Generator | Verifier | Polish | Harness |
| :--- | :--- | :--- | :--- | :--- |
| **S0** | None (start scene) | n/a | n/a | Reference baseline |
| **S1** | Nexus Auto (open VLM) | AI verifier (Nexus Auto VLM, BlenderGym default) | None | Official BlenderGym `inference.py` |
| **S2a** | Nexus Auto (open VLM) | Deterministic pixel + heatmap | None | BlendLoop headless -> official `evaluation.py` |
| **S2b** | Nexus Auto (open VLM) | Deterministic pixel + heatmap | Stage-2 micro-polish | BlendLoop headless -> official `evaluation.py` |
| **S3** | `deepseek-v4p1-flash-1214` (standard, via Nexus) | Deterministic + heatmap | Stage-2 micro-polish | BlendLoop headless (speed race) |
| **S4** | `deepseek-v4p1-flash-1214-ultrafast` (same model, ultra-fast) | Deterministic + heatmap | Stage-2 micro-polish | BlendLoop headless (speed race) |
| **S5** | Published CVPR 2025 BlenderGym leaderboard / human baseline | n/a | n/a | Cited context only, not re-run |

List prices per 1M tokens (input / cached / output): standard
$0.15 / $0.003 / $0.60; ultra-fast $0.375 / $0.007 / $1.50.

### Hypotheses

| ID | Hypothesis | Verdict | Result (30 instances) |
| :--- | :--- | :--- | :--- |
| **H1** | S2a (deterministic verifier) has a lower median B2 improvement ratio than S1 (AI verifier) at equal budget | **FAIL** | Median ratio tie: S2a 1.000 vs S1 1.000. Success rate: S1 14/30 (46.7%) vs S2a 12/30 (40.0%), S2b 13/30 (43.3%). Honest finding: the AI judge edged the deterministic verifier on success rate at this budget and also leads official B1 (S1 photometric 0.00496 / CLIP 0.978 vs S2a 0.00878 / 0.974, S2b 0.00789 / 0.976). |
| **H2** | S4 (ultra-fast) beats S3 (standard) on B2 and completed rounds at equal 60 s budget | **PASS** | S4: 4.0 median rounds / 10.13 median final B2 error; S3: 3.5 rounds / 12.79 error. Cost: S3 $0.31, S4 $1.11. |
| **H3** | S2b (VLM + micro-polish) beats S2a (VLM-only) on median B2 parameter error with < 3 s extra wall clock | **FAIL** | S2b median final B2 error 13.25 vs S2a 10.36 (micro-polish did not lower the median at this budget). |
| **H4** | S2b improves over the start scene (B3) on at least 65% of evaluated instances | **FAIL** | 43.3% (13/30) improved, below the 65% threshold. |

Every outcome is reported verbatim, including misses (failed tasks, invalid
JSON rate, perspective-ambiguity traps, cases where the deterministic verifier
picked wrong). All four verdicts are taken from `bench/results/summary.json`
(30/30 pre-registered instances, 15 Placement + 15 Lighting).

### Metrics (all reported regardless of outcome)

| ID | Metric | External judge | Result (30 instances) |
| :--- | :--- | :--- | :--- |
| **B1** | BlenderGym official photometric loss, CLIP similarity, chamfer distance | `evaluation.py` + Stanford goal scenes | Official `evaluation.py` (512x512 Cycles renders, CLIP ViT-B/32): photometric / CLIP — **S0** 0.01372 / 0.960, **S1** 0.00496 / 0.978, **S2a** 0.00878 / 0.974, **S2b** 0.00789 / 0.976 (lower photometric and higher CLIP are better). Chamfer is not implemented upstream (`null`). S3/S4 have no official B1 (60 s race only, B2 series). |
| **B2** | 3D parameter error vs hidden goal script: placement position (m) / rotation (deg); light colour (RGB distance), energy (relative %), position (m), rotation (deg); shape-key absolute error | Hidden goal scripts | Median improvement ratio: S1 1.000, S2a 1.000, S2b 1.000 (after Amendment 1). Median final B2 error: S2a 10.36, S2b 13.25, S3 12.79, S4 10.13. |
| **B3** | Success rate: share of instances where final B2 error < start B2 error | Same | S1 14/30 (46.7%), S2a 12/30 (40.0%), S2b 13/30 (43.3%), S3 15/30 (50.0%), S4 14/30 (46.7%). S2b by family: Lighting 8/15 (53%), Placement 5/15 (33%). |
| **B4** | Verifier + hybrid ablation: B1-B3 for S1 vs S2a vs S2b at equal generator and budget | Same | H1 FAIL, H3 FAIL (see verdicts above). On official B1 **S1 beats S2a and S2b too** (photometric 0.00496 / CLIP 0.978 vs S2a 0.00878 / 0.974 and S2b 0.00789 / 0.976) — honest finding: the AI verifier produced better official renders than the deterministic verifier at this budget. |
| **B5** | Speed race: B1-B3 and completed rounds for S3 vs S4 at fixed 60 s budget | Same | H2 PASS: S4 4.0 median rounds / 10.13 error vs S3 3.5 rounds / 12.79 error; S3 $0.31 total, S4 $1.11 total. |
| **B6** | Held-out novel-view check: photometric + depth/silhouette score from a second camera the loop never saw | Rendered from hidden goal scenes | S2b: held-out photometric 0.0121, silhouette IoU 0.982 (the 2D match is 3D-consistent from an unseen camera). |
| **B7** | Economics and telemetry: USD per solved scene, total tokens, prompt-cache hit %, TTFT round 1 vs round N, tok/s, `response.model` mix, invalid-JSON rate | Fireworks API telemetry and billing | S1: $5.40 total, $0.386/solved, cache 40.7%, invalid JSON 0%. S2b: $0.97 total, $0.074/solved, cache 81.4%, invalid-JSON rounds 26.8%, median 4.0 rounds. S2a: $0.94 total, $0.078/solved. Mean TTFT ~3.9-4.5 s across rounds 0-9 (reasoning-model latency dominates; cache hits do not reduce TTFT). Model mix below. |
| **B8** | Context: published BlenderGym leaderboard and human baseline (external context, different time and model versions) | CVPR 2025 paper | Cited as external context only (`context_b8` in `summary.json`); never re-run or claimed as apples-to-apples. |

### Results tables (`bench/results/summary.json`, 30 instances)

| System | Verifier / search | B1 photometric (lower better) | B1 CLIP (higher better) | Success (B3) | Median B2 ratio | Median final B2 error | Cost (USD) | $/solved | Cache % | Invalid JSON | Median rounds |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **S0** | start scene | 0.01372 | 0.960 | 0/30 (0%) | 1.000 | — | — | — | — | — | — |
| **S1** | BlenderGym AI verifier | 0.00496 | 0.978 | 14/30 (46.7%) | 1.000 | — | $5.40 | $0.386 | 40.7% | 0% | — |
| **S2a** | deterministic, VLM-only | 0.00878 | 0.974 | 12/30 (40.0%) | 1.000 | 10.36 | $0.94 | $0.078 | n/a (re-run) | n/a (re-run) | — |
| **S2b** | deterministic + micro-polish | 0.00789 | 0.976 | 13/30 (43.3%) | 1.000 | 13.25 | $0.97 | $0.074 | 81.4% | 26.8% | 4.0 |
| **S3** | standard model, 60 s race | n/a (race only) | n/a | 15/30 (50.0%) | 0.982 | 12.79 | $0.31 | $0.021 | — | — | 3.5 |
| **S4** | ultra-fast model, 60 s race | n/a (race only) | n/a | 14/30 (46.7%) | 1.000 | 10.13 | $1.11 | $0.079 | — | — | 4.0 |

S3/S4 were run as a 60 s speed race only (B2 series + rounds); they have no
official B1 scores. B1 is the mean over views of official `evaluation.py`
`selected_*` scores on 512x512 Cycles renders (photometric MSE; `n_clip = 1 -
CLIP ViT-B/32 cosine similarity`); chamfer is `null` upstream.

### Blend-shape (P1) extension (`bench/blendshape_instances.txt`, 10 instances)

Pre-registered list committed **before** the run: `random.Random(20261219).sample`
over all 85 parseable blend-shape instances (goal keys are a subset of start
keys; every assignment is a literal shape-key value). S2b only (S1 was not run
for blend shapes). Shape-key parameter error is the absolute difference between
the hidden `goal.py` key-block value and the final state (`bench/param_error.py`
+ `bench/goal_parser.py`); the same amended formula and 60 s budget apply.
Headline P0 tables above stay on the 30 pre-registered Placement + Lighting
instances; blend-shape numbers live in `summary.json -> family_breakdown.blend_shapes`.

| Metric (S2b, 10 blend-shape instances) | Value |
| :--- | ---: |
| Success (B3, final error < start error) | 6/10 (60.0%) |
| Median improvement ratio (B2) | 0.882 |
| Total cost | $0.354 |
| Official B1 (evaluation.py) | not run for blend shapes |

Per-instance ratios: blend_shapes_0041 0.364, 0045 0.582, 0076 0.608,
0070 0.759, 0023 0.874, 0021 0.890 (successes); misses: 0077 1.000 (no
improvement), 0068 1.066, 0027 1.130, 0066 1.143. All 10 runs used
`deepseek-v4p1-flash-1214-ultrafast` (`auto`), `reasoning_effort: "low"`.

**Served-model mix (from `response.model`):** every S2a/S2b generator turn on
`model: "auto"` was served by `deepseek-v4p1-flash-1214-ultrafast` (S2b: 123
turns, all ultrafast), so S2 is effectively an **ultra-fast-speed** result. S3
ran `deepseek-v4p1-flash-1214` (standard) and S4 ran
`deepseek-v4p1-flash-1214-ultrafast`, which is the clean speed comparison. S1
(AI verifier on `auto`) mixed models: 2510 ultrafast, 47 `glm-5p3-flash`, 1
`glm-5p3`, 1 `kimi-k3p1-pro-ultrafast`. All calls used the fixed control
`reasoning_effort: "low"`, `max_tokens: 4096` (S1 plug-in 8000).

### Post-freeze placement check: S2b vs S2b-v2 (15 pre-registered Placement instances)

Amendment 2 (`bench/PROTOCOL.md`) changed the loop (round-outcome feedback in
the next round message + 0.01% stall threshold). S2b-v2 was run on the same 15
pre-registered Placement instances with the same goals, verifier weights,
model (`auto`), `reasoning_effort: "low"`, micro-polish and 60 s budget.
Results are stored under `per_system["S2b-v2"]` in
`bench/results/instances/*.json`; S2b rows and the headline tables above are
unchanged. Machine-readable block: `summary.json -> post_freeze_placement`.

| Check | Instances | Improved / unchanged / worse | Median ratio S2b -> S2b-v2 | Success S2b -> S2b-v2 | Stop reasons S2b | Stop reasons S2b-v2 |
| :--- | ---: | :---: | :---: | :---: | :--- | :--- |
| post-freeze, placement only | 15 | 4 / 9 / 2 | 1.000 -> 1.000 | 5/15 -> 4/15 | stall 14, budget 1 | stall 12, budget 3 |

S2b-v2 did **not** improve the Placement split. Wins: placement_0012
0.155 -> 0.081, placement_0017 0.324 -> 0.048, placement_0039 1.063 -> 1.000
and placement_0049 1.199 -> 1.000 (the last two only avoided a worse-than-start
move; success stays no). Losses: placement_0031 0.583 -> 1.000 (success lost;
no accepted edit) and placement_0036 1.174 -> 1.406 (moved and scaled the
sofa). Nine instances tied (including placement_0011 and placement_0035, whose
identical edits differ by < 1e-6 float noise). 55 rounds total, $0.711;
served-model mix: 52 `deepseek-v4p1-flash-1214-ultrafast`, 3 `glm-5p3-flash`
(text-only model routed by `auto` on placement_0011, placement_0036,
placement_0039).

### Post-freeze race: S3-v2 vs S4-v2 (fast lane, 30 P0 instances)

Amendment 3 (`bench/PROTOCOL.md`) pre-registered S3-v2 (standard model) and
S4-v2 (ultra-fast model) behind a `fast_lane` flag: structured JSON output
with parser fallback, an 8,894-token cap (measured p95 valid completion +
50%), K=4 concurrent single-candidate requests rendered as each returns, and
no stall stop before the 60 s budget. Results are stored under
`per_system["S3-v2"]` / `per_system["S4-v2"]` (and `race["S3-v2"]` /
`race["S4-v2"]`); S2b, S2b-v2, S3 and S4 rows and headline tables are
unchanged. Machine-readable block: `summary.json -> post_freeze_race`.

| System (model) | Median rounds | Median final B2 error | Median ratio | Success | Invalid-JSON rounds | Cost | Median wall time |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| S3-v2 (`deepseek-v4p1-flash-1214`) | 3.0 | 14.060 | 1.000 | 14/30 | 36.4% | $1.11 | 79.4 s |
| S4-v2 (`deepseek-v4p1-flash-1214-ultrafast`) | 5.0 | 10.808 | 0.970 | 15/30 | 51.7% | $5.33 | 68.9 s |

**H5 (post-freeze): PASS** — S4-v2 completed more rounds in 60 s (5.0 vs 3.0)
and reached lower median final B2 parameter error (10.81 vs 14.06). Honest
caveats: (1) the round-level invalid-JSON rate is higher than S2b's 26.8%
because each fast-lane round fires 4 independent requests, so a round is
marked invalid when any of the four candidates fails parse or DSL validation;
structured output was requested and accepted by both models (verified with a
one-call probe), and the saved ablation rows keep the combined invalid count;
(2) median wall times exceed 60 s because the race clock starts before
worker-pool spawn and includes the final round's overrun (relative comparison
unchanged); (3) S4-v2 cost $5.33 total ($0.355 per solved scene) vs S3-v2
$1.11 ($0.079) — more rounds and lower median error cost more, and the
earlier "same answer in 35 s instead of 63" line still holds; (4) by family:
Placement median rounds 2 vs 4 (error 5.03 both, success 7/15 vs 8/15),
Lighting median rounds 5 vs 9 (error 162.9 vs 168.5, success 7/15 both);
(5) one transient DNS failure stopped S4-v2 at 18/30; the runner was made
resumable on `TransportError` and resumed without duplicating instances.

**Why fast lane costs more and fails more often.** `bench/analyze_fast_lane.py`
reads only the committed rows. S4-v2 cost $5.33 vs $1.11 for S3-v2 (4.8x; 5.5x
S2b) because each round fires 4 full-prompt requests and it ran 1.7x more
rounds than S2b: prompt tokens were 25.4M vs 4.28M for S2b (5.9x; pooled
~121k per round vs ~35k; median per instance 132.8k vs 28.2k per round). Cache
hit was higher (91.2% vs 81.4% for S2b and 83.8% for S3-v2), but cached input
is still billed ($0.007/M ultrafast vs $0.003/M standard) and S4-v2 is on the
2.5x ultrafast price tier; prompt-side cost is only ~$1.00 of $5.33, with
~$4.33 (implied ~2.9M completion tokens, ~13.8k per round vs 3.5k for S2b)
from four single-candidate responses per round. Invalid rounds rose to 51.7%
(S4-v2) and 36.4% (S3-v2) vs 26.8% (S2b). The committed rows do **not** record
the requested split into JSON parse failures, DSL validation reasons or API
errors (S3-v2/S4-v2 rows keep only aggregate telemetry: rounds_total,
prompt_tokens, cached_tokens, invalid_rounds, model_mix; S2b rounds keep only
the combined invalid_json_count; no API errors are recorded and all 30 rows
completed), so that split cannot be computed without new logs. Mechanically a
round is invalid when any of its 4 independent requests fails: S2b's
candidate-slot invalid rate is 7.7%, which would predict a 27.5% round rate
under independence, so the observed 51.7% also implies a higher per-request
failure rate (~16.6% estimated vs 7.7%; S3-v2 ~10.7%); placement fails more
often than lighting (S4-v2 61.2% vs 47.2%; S3-v2 62.1% vs 27.2%).

Misses (19 instances where at least one system failed success, as-is; ratio
S3-v2 / S4-v2): lighting_0012 34.700 / 5.128, lighting_0013 35.919 / 36.623,
lighting_0016 0.815* / 1.564, lighting_0019 0.954* / 1.070, lighting_0032
2.535 / 1.307, lighting_0034 1.066 / 0.265*, lighting_0035 8.928 / 2.951,
lighting_0036 250.169 / 251.199, lighting_0037 1.911 / 1.753, lighting_0040
1.092 / 0.618*, placement_0020 1.000 / 0.025*, placement_0035 1.000 / 0.939*,
placement_0036 1.219 / 1.243, placement_0037 1.000 / 1.000, placement_0039
0.914* / 1.081, placement_0042 1.000 / 1.000, placement_0045 1.043 / 1.296,
placement_0048 1.000 / 1.051, placement_0049 1.000 / 1.060 (* = success).

### Disclosures and amendments

**Amendment 1 (2026-12-20, post-run, disclosed): light energy error
denominator.** The protocol was frozen before evaluation. After the S2a/S2b
runs, review found a metric bug: energy error was a percentage of each light's
own goal energy, so a light whose goal is 0 W scored any non-zero final value
as millions of percent (capped at 1e6). lighting_0011 (goal: one 400 W light,
five 0 W lights; BlendLoop ended at 400.1 W plus ~34 W spill) read 20,000x
worse than the all-dark start. **Change:** energy error is now
`100 * |final - goal| / max(brightest goal-light energy, 1 W)` from the goal
scene only, used identically for start and final. No re-run: recomputed from
saved `start.py`/`goal.py`/`best_edits` (`bench/recompute_results.py`); S2a was
re-run once under the amended metric. Frozen weights, instances, budgets and
hypotheses are unchanged. Full text in `bench/PROTOCOL.md` (Amendment 1).

| S2b (same runs, same edits) | Old (per-light denominator) | New (goal-scene reference) |
| :--- | ---: | ---: |
| Success rate (B3) | 10/30 (33.3%) | 13/30 (43.3%) |
| Lighting success | 5/15 (33%) | 8/15 (53%) |
| Lighting median ratio | 1.383 | 0.908 |
| Placement success / median ratio | 5/15 / 1.000 | 5/15 / 1.000 (unchanged) |
| Mean improvement ratio | 33310 | 13.1 |

S2a pre-amendment rows (success 11/30, median 1.000, lighting 6/15 median
1.354, $0.766) lacked saved `best_edits` and were replaced by the amended
re-run: success 12/30 (40.0%), lighting 6/15, placement 6/15, $0.94.

**Other disclosures:**
- **Text-only model slipped through `auto` once:** during S1, one of the 2,560
  generator/verifier calls on `model: "auto"` was served by the text-only
  `glm-5p3` (S1 model mix: 2,510 `deepseek-v4p1-flash-1214-ultrafast`, 47
  `glm-5p3-flash`, 1 `glm-5p3`, 1 `kimi-k3p1-pro-ultrafast`). The `auto`
  text-only routing risk materialized once; the call was logged via
  `response.model` (the client flags text-only served models) and did not stop
  the run.
- **S3/S4 asset overwrite fixed:** the 60 s race run briefly overwrote some
  headline S2b image assets. The original S2b assets were restored and all
  ablation-system assets are now namespaced `<instance_id>_<system>_...` so
  systems cannot collide; `bench/results/summary.json` and the site were
  rebuilt from the corrected files.
- **lighting_0037 (S2b) proposal re-scored:** `evaluation.py` dropped the S2b
  proposal for lighting_0037 (a render/export mismatch); it was re-rendered and
  scored with the official scripts, so the S2b B1 number includes it.
- **Final B7 race costs:** S3 $0.31 total ($0.021 per solved scene), S4 $1.11
  total ($0.079 per solved scene) over the 30-instance race.
- **Mixed speeds in S2:** every S2a/S2b turn on `auto` was served by the
  ultra-fast model, so S2 is an ultra-fast-speed result, not standard speed.
- **Placement ratio 1.000:** 7 Placement instances ended at ratio exactly 1.0.
  All 7 have `stop_reason = "stall"` with `best_edits = []` after 3 rounds —
  the loop found no candidate better than the start scene (not an early stop
  or crash). Placement success was 5/15 for S2b (6/15 for S2a).
- **lighting_0036 (miss):** ratio 288.8 is a genuine verifier/3D mismatch
  (the verifier accepted a 2D-matching edit whose hidden 3D light parameters
  were far from the goal), not a formula artifact.
- **Honest misses** (worst 5 by improvement ratio, from `summary.json`):

| Instance | Family | Tag | Ratio | Root cause |
| :--- | :--- | :--- | ---: | :--- |
| lighting_0036 | lighting | invalid-json | 288.8 | Model returned invalid JSON/DSL in at least one round; verifier accepted a bad 3D match. |
| lighting_0013 | lighting | perspective-ambiguity | 49.8 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0012 | lighting | perspective-ambiguity | 30.4 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0032 | lighting | perspective-ambiguity | 2.47 | Verifier preferred a 2D-matching edit that increased hidden 3D parameter error. |
| lighting_0037 | lighting | invalid-json | 1.68 | Model returned invalid JSON/DSL in at least one round. |

- **Live explorer:** https://rmonsur.github.io/blendloop/ — rebuilt from the
  real instances in `bench/results/` (30 P0 + 10 blend-shape; not the mock dataset); the Photo-to-Scene
  tab embeds the voxel diorama showcase below. **You vs BlendLoop:**
  https://rmonsur.github.io/blendloop/play/ — a static three.js page with the
  locked voxel island, the reference image, a 60 s timer and a JS port of
  `score.py` (checked against all 10 committed result states); the BlendLoop
  playback is labelled as a recorded run and the page makes no API calls.

### Engineering Measurements (already measured, Blender 5.3.1, 10-core Apple Silicon, 256x256)

- Worker pool spawn (4 daemons): ~5 s; warm Workbench render 12-16 ms sequential,
  ~25-45 ms per worker when 4 render in parallel (wall ~46-52 ms for 4
  candidates); EEVEE 8 samples ~475 ms first render in a fresh process (~100-186
  ms warm); reset/apply/render restores the baseline exactly (max depth diff
  0.000000).
- Headless end-to-end smoke on a synthetic 2-object placement scene (real
  workers, verifier, loop, micro-polish; fake VLM transport): 3 rounds, V
  1.2576 -> 0.9476, winner moved the Chair to the target x = 0.400 in ~7.5 s
  total including worker spawn. Live benchmark numbers are in the tables above.

---

## Showcase: Voxel Diorama (Photo-to-Scene)

A blocky voxel-style diorama (island, house, trees, lamp posts, rocks) built
from cubes in our own palette, with a hidden goal version that moves/rotates
five objects and changes the lighting to a sunset mood. BlendLoop matches it
using only the existing Placement + Lighting edit families, and 3D parameter
error is measured exactly like BlenderGym because we wrote the goal ourselves.
Full details, images and reproduction commands: `demo/voxel_diorama/README.md`.

**Loop movie:** `demo/loop_movie/out/variant_04.mp4` is a 21.5 s, 1080p, 24 fps
EEVEE replay of the logged post-freeze `variant_04` run (ghost preview of each
round's candidate pose, accepted edits sliding into place, residual-heatmap
inset, round/V/served-model/tokens-per-second/cost overlay, cross-fade to the
locked reference). Rebuild with `blender -b --python demo/loop_movie/make_movie.py`;
details in `demo/loop_movie/README.md`.

| Metric | Start | Final |
| :--- | ---: | ---: |
| Verifier V (lower better) | 0.9773 | 0.9551 |
| Placement position error (m) | 0.477 | 0.394 |
| Placement rotation error (deg) | 3.51 | 3.51 (no rotation proposed) |
| Light colour RGB distance | 0.351 | 0.193 |
| Light energy relative % | 10.46 | 6.76 |
| Improvement ratio (final/start) | — | **0.7335 (success)** |

### Stretch: two-view verifier (`demo/voxel_diorama/locked2/`, 5 new locked goals)

To test the 2D-vs-3D miss directly, a second fixed camera (`Camera2` at
`(-11, -9, 17)`, opposite side of the island) was added behind an optional
two-view path: the worker renders both cameras, the verifier scores both
(`verifier.score_views`, V = mean of the two view scores), and the prompt still
shows the primary view. New goals were generated with seed 20261220 and
committed before any run (`locked2/goals/LOCK.json`, commit `f0c2f97`); both
cameras' visibility is checked by the generator. A single-view control ran the
unchanged pre-freeze loop on the same locked2 goals so the comparison is
paired.

| Variant | Single-view ratio (success) | Two-view ratio (success) |
| :--- | ---: | ---: |
| variant_01 | 0.937 (yes) | 1.011 (no) |
| variant_02 | 0.680 (yes) | 0.369 (yes) |
| variant_03 | 0.756 (yes) | 0.711 (yes) |
| variant_04 | 1.049 (no) | 1.000 (no) |
| variant_05 | 0.823 (yes) | 1.000 (no) |
| **Success** | **4/5** | **2/5** |

**Honest result: the stretch did not work on this set.** The two-view verifier
won on 2 variants (variant_02 and variant_03) and lost on 3, finishing with
2/5 success vs 4/5 for the single-view control. Caveats: N=5 is small; the
prompt still shows only the primary render/heatmap, so the model never sees
the second view; the two views are averaged 50/50 without re-tuning weights;
and the locked2 goals are a new seed, so these numbers are not comparable to
the earlier locked/out-post-freeze 3/5. The optional two-view path is kept
(default off; single-view code and all earlier results unchanged) and the
negative result is reported as-is. Assets and JSON live in
`demo/voxel_diorama/locked2/out/` (two-view) and `locked2/out-single-view/`
(control).

### Real input: guard tower showcase (`demo/showcase/`, qualitative)

Run on the user's own voxel guard tower image (no hidden goal exists for an
external image and there is no success claim, so this is a qualitative
before/after example reporting only the verifier V). A rough block-out scene
(stone base, wooden mid section and ladder, railed platform, stepped roof,
flag and lantern on a grey backdrop) starts slightly off in placement and
lighting. BlendLoop runs with Placement + Lighting scope, 60 s budget,
`reasoning_effort: low`, `model: auto`.

- **Run 1** (`demo/showcase/`, kept unchanged): V **1.1050 -> 1.0619** (ratio
  0.9609) in 4 rounds, $0.0694 (3 turns `deepseek-v4p1-flash-1214-ultrafast`,
  1 turn `glm-5p3-flash`); winning edits lowered the Roof to
  `[-0.16, 0.30, 4.42]` and dimmed KeyLight 380 -> 240, FillLight 160 -> 110.
  The Flag was a separate object then, so lowering the Roof left it floating.
- **Run 2** (`demo/showcase/run2/`, after parenting the Flag pole+cloth to the
  Roof so they move together): V **1.1050 -> 1.0604** (ratio 0.9597) in 5
  rounds (stop `stall`), $0.0650, all 5 turns ultrafast; winning edits lowered
  the Roof to `[-0.30, 0.18, 4.57]` (the Flag follows it) and dimmed KeyLight
  380 -> 240, FillLight 160 -> 100.

Images: `demo/showcase/run2/side_by_side.png` (reference | start | final),
`reference.png`, `start.png`, `final.png`, `run_log.txt`, `showcase.json`
(run 1 files remain beside it). Reproduce with `blender -b --python
demo/showcase/run_showcase.py -- --out demo/showcase/run2` and
`.venv/bin/python demo/showcase/make_strip.py --dir demo/showcase/run2`.

### Locked voxel demo (`demo/voxel_diorama/locked/`, 5 pre-registered variants)

The locked pipeline commits the hidden goal variants (`goals/LOCK.json` +
`variant_01..05.json`, commit `493841c`) **before** any run, renders the
reference from the locked goal (`render_reference.py`), runs BlendLoop seeing
only the reference PNG + start scene (`run_loop.py`, 60 s, `reasoning_effort:
low`), and scores against the hidden goal (`score.py`). All 5 variants were
run; every result cites the lock commit and failures are reported verbatim
(`demo/voxel_diorama/locked/out/summary.json`).

| Variant | Ratio (final/start mean position error) | Success | Within 0.5 m | Cost |
| :--- | ---: | :---: | ---: | ---: |
| variant_01 | 2.056 | no | 3/7 (start 4/7) | $0.034 |
| variant_02 | 0.743 | **yes** | 4/7 | $0.049 |
| variant_03 | 1.064 | no | 3/7 (start 4/7) | $0.044 |
| variant_04 | 1.069 | no | 4/7 | $0.039 |
| variant_05 | 1.000 | no | 4/7 | $0.084 |

1/5 success on the locked set (the earlier single unlocked showcase run below
is kept as the qualitative example). Served model: `deepseek-v4p1-flash-1214-ultrafast`
on every turn.

**Post-freeze S2b-v2 re-run** (`demo/voxel_diorama/locked/out-post-freeze/`,
same locked goals and scoring; pre-freeze `out/` left untouched beside it):
the loop now feeds each round's accepted/rejected/duplicate/no-op candidates
back to the model and counts 0.1-0.3% V gains as progress (Amendment 2 in
`bench/PROTOCOL.md`). No goals, references, verifier weights, model or 60 s
budget changed.

| Variant | Pre-freeze ratio | Post-freeze ratio | Success (pre -> post) | House yaw error (post) | Stop (post) | Cost (post) |
| :--- | ---: | ---: | :---: | ---: | :--- | ---: |
| variant_01 | 2.056 | 1.100 | no -> no | 45.0 deg | stall | $0.114 |
| variant_02 | 0.743 | 0.916 | yes -> **yes** | 30.0 deg | stall | $0.076 |
| variant_03 | 1.064 | 0.972 | no -> **yes** | 30.0 deg | budget | $0.088 |
| variant_04 | 1.069 | 0.850 | no -> **yes** | 0.0 deg | budget | $0.096 |
| variant_05 | 1.000 | 1.000 | no -> no | 10.0 deg | stall | $0.066 |

3/5 success post-freeze (was 1/5); mean ratio 0.968 (was 1.186); rounds 4-6
(was 3-5); total cost $0.439 (was $0.250). Honest caveats: variant_01 still
fails and its House yaw error worsened (0 -> 45 deg); variant_05 only found a
House rotation, so its position ratio stayed 1.000; two variants hit the 60 s
budget and the rest still stopped on stall.

5 rounds in a 60 s budget, served `deepseek-v4p1-flash-1214-ultrafast`, 96.4%
prompt-cache hit, **$0.096** total; winning edits moved the House and Tree1 and
warmed `KeyLight`. Honest note: one un-cherry-picked run; two rounds hit the
8,192-token output cap and were counted in `invalid_json_count`; rotations and
the other object moves were not found in 60 s. Assets and JSON live in
`demo/voxel_diorama/out/` and are wired into the explorer's Photo-to-Scene tab.

## Results Explorer (`site/`)

A zero-login, offline-capable static site generated from `bench/results/*.json`:
interactive start -> final -> goal curtain wipe, round-by-round scrubber
(candidate render, residual heatmap, DSL JSON, serving model / tok/s / cache
pill), Standard vs Ultra-Fast split-screen race with an error-vs-seconds curve,
B1-B8 summary tables with H1-H4 verdicts, an honest misses gallery, a
Photo-to-Scene showcase tab, and a one-click `blendloop-addon.zip` download
with 30-second install steps.

- Published URL: **https://rmonsur.github.io/blendloop/** (live, built from
  the 30 real instances in `bench/results/`; the mock dataset is no longer
  shown)
- Build locally: `.venv/bin/python site/build_site.py bench/results site/dist`
  (or `site/mock_results` for the mock dataset; add `--addon-zip dist/blendloop-addon.zip`
  or `--no-addon` to control the download). Schema in `site/README.md`.
- Deploy: `.github/workflows/pages.yml` packages the add-on zip, builds
  `site/dist` (from `bench/results` when present, else `site/mock_results`) and
  deploys with `actions/deploy-pages` once **Settings > Pages > Source: GitHub
  Actions** is enabled. Manual alternative: `site/deploy.sh` publishes to the
  `gh-pages` branch. The zip is gitignored (`*.zip`), so CI rebuilds it fresh.

---

## Honest Limits

- **No general "do anything in Blender" chat.** The safe edit DSL covers 4
  bounded edit families; anything else is out of scope by design.
- **P0 scope is Placement + Lighting.** Blend Shapes is P1; Geometry Nodes and
  Materials are P2 and not claimed as evaluated unless run.
- **No claims beyond the evaluated instances.** Published BlenderGym numbers
  are shown as external context only, never as apples-to-apples re-runs.
- **Zero closed-weight models** anywhere: build, runtime, or benchmark.
  `model: "auto"` can mix standard and ultra-fast open models per call; the
  clean speed comparison is S3 vs S4, and `response.model` is logged per call.
- **2D-to-3D ambiguity:** single-view pixel loss can prefer a 2D match that is
  wrong in 3D. The depth/silhouette term (B2/B6) and hidden 3D parameter error
  (B2) are the guards; misses are published.
- **Verifier weights** are tuned on a small dev split; results are reported for
  the frozen weights only. The one post-freeze metric change (light energy
  error denominator, Amendment 1) is disclosed above with old and new numbers.
- **Budget and speed:** S2a/S2b ran on `model: "auto"`, which routed every
  turn to the ultra-fast model, so S2 is effectively an ultra-fast result;
  S3 vs S4 is the controlled speed comparison. H1 and H3 failed and H4 failed
  at 60 s; the deterministic verifier did not beat the AI judge on this split.
- **Official B1 scores are in:** the AI verifier (S1) leads official B1
  (photometric 0.00496 / CLIP 0.978) over S2a (0.00878 / 0.974) and S2b
  (0.00789 / 0.976), matching its edge on success rate; the deterministic
  verifier did not beat it on this split. S3/S4 are race-only and have no
  official B1. Chamfer distance is not implemented in upstream `evaluation.py`.
- **Two-view stretch (locked2):** adding a second camera to the verifier did
  not improve the 5 locked2 voxel goals (2/5 success vs 4/5 for the single-view
  control on the same goals); reported in full above and kept behind an
  optional default-off path.
- **Placement stall cases:** 7 Placement instances ended with ratio 1.000
  (`stop_reason = "stall"`, `best_edits = []`): the loop found nothing better
  than the start scene within its 3-round stall window. These pre-freeze S2b
  results were run before Amendment 2 (S2b-v2: round-outcome feedback in the
  prompt + 0.01% stall threshold) and are kept untouched. The S2b-v2 Placement
  re-run is reported above: 4 improved / 9 unchanged / 2 worse, success
  5/15 -> 4/15 (the loop change helped the locked voxel demo 1/5 -> 3/5 but
  did not improve the benchmark Placement split).
- **Output cap on reasoning models:** with `reasoning_effort: "low"` and
  `max_tokens: 4096` (8,000 in the S1 plug-in, 8,192 in the voxel demo) the
  served model still occasionally truncates multi-image rounds; those rounds
  are counted in `invalid_json_count` (26.8% of S2b rounds) rather than hidden.
- **Reference handling:** reference images are center-cropped to a square and
  resized to 256x256 before scoring and before being sent to the VLM (JPEG
  data URI, PNG fallback). `ttft_ms` in telemetry is the non-streaming request
  wall time; `tps = completion_tokens / wall_s`.
- **Heatmap text labels** (Q1-Q9, object names) are not rasterized into the
  image; the exact labels live in `quadrant_errors` JSON and the panel labels.
- **Worker IPC hardening** (per-worker token + HMAC handshake, secret file,
  path confinement) guards against other local processes, not a same-UID
  attacker on the same machine.
- **EEVEE first render** in a fresh daemon process pays shader compilation
  (~0.5-1 s per worker); Workbench is the default for placement-only tasks.
- **Live UI / real API smoke:** the automated smoke used a fake VLM transport
  because no `BLENDLOOP_FW_KEY` was available in the build shell; run the same
  flow with `BLENDLOOP_FW_KEY` exported for the real Fireworks call.
- **Dataset license:** BlenderGym-Open has no license file. Its code and data
  are cloned/downloaded by `bench/setup_blendergym.sh` into ignored directories
  and are never vendored or re-hosted in this repository.

---

## Reproduce

```bash
# 1. Environment (Python 3.10 via uv) and tests
uv venv --python 3.10 .venv
uv pip install --python .venv/bin/python pytest numpy
.venv/bin/python -m pytest

# 2. Add-on zip (Blender 5.3.1: Install from Disk)
./scripts/package_addon.sh

# 3. Benchmark setup (BlenderGym clone + pinned Blender 3.6 + dataset, ignored dirs)
bench/setup_blendergym.sh
#    then run S1 (official harness), S2a/S2b (headless loop), S3/S4 (speed race)
#    and the external evaluators; see bench/SPIKE_B_NOTES.md and bench/PROTOCOL.md

# 4. Static explorer
.venv/bin/python site/build_site.py bench/results site/dist
```

Key entry points: `addon/blendloop/runner.py` (`prepare_run` / `execute_run` /
`run_loop_in_scene`), `addon/blendloop/loop.py` (`run_loop`), `bench/run_loop.py`,
`bench/param_error.py`, `site/build_site.py`. Protocol and data shapes are
documented in `addon/README.md` and `site/README.md`.

---

## Credits and License

- **BlenderGym:** Gu, Huang, Je, Yang, Guibas (Stanford University), *BlenderGym:
  Benchmarking Foundational Model Systems for Graphics Editing*, CVPR 2025
  Highlight, arXiv:2504.01786. We credit the authors and use their harness,
  evaluator and answer key strictly through `bench/setup_blendergym.sh`; no
  BlenderGym code is vendored and the dataset is not re-hosted.
- **Blender** is a trademark of the Blender Foundation; this project is an
  independent add-on.
- **License:** this repository contains only BlendLoop's own code and
  documentation. A `LICENSE` file for BlendLoop will be added before
  submission; third-party components remain under their own terms and are not
  redistributed here.
