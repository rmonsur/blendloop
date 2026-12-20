# BlendLoop Benchmark Protocol (Pre-Registered)

Frozen: 2026-12-19 (before any S2/S3/S4 evaluation run).
Spec source: `blendloop_spec_v2.md` section 6 (not committed). Everything below
is fixed before evaluation; any deviation is reported as such.

## 1. Scope

P0 families (zero Infinigen risk, verified in `bench/SPIKE_B_NOTES.md`):
**Placement** and **Lighting**. P1 (Blend Shapes) and P2 (Geometry Nodes,
Materials) are out of scope for the pre-registered eval split (Geometry and
Materials scripts import `infinigen.core`; see Spike B notes).

## 2. Instance Selection

- **Seed:** `SEED = 20261219`.
- **Eligibility rule (resource limit, fixed before sampling):** an instance is
  eligible only if its source `.blend` (`bench_data/blender_files/<task>_<a>_<b>.blend`)
  is at most 100 MB. Rationale: the 4-worker warm pool and Blender itself must
  fit in 16 GB RAM on the Apple Silicon machine; `lighting_1_5.blend` and
  `lighting_21_30.blend` are 1.0 GB (≈8 GB RAM, 2-3 min per 512 spp frame),
  `placement_21_25` 626 MB, `placement_26_30` 467 MB, `placement_6_10` 195 MB,
  `lighting_41_50` 153 MB. Excluded by this rule:
  placement 6-10, 21-30; lighting 1-5, 21-30, 41-50.
- Eligible pools: placement 35 instances (1-5, 11-20, 31-50), lighting 25
  instances (6-20, 31-40).
- **Dev split (2 per family, never reported):** placement 4, placement 46,
  lighting 7, lighting 31. Used only for prompt debugging and weight sanity
  checks.
- **Eval split (30 instances, 15 per family):** stratified random sample from
  the eligible pools (excluding dev instances) using `random.Random(20261219).sample`,
  then ordered pairwise (placement, lighting) so truncating from the end keeps
  family balance. Truncate only from the tail; report the exact `N` run.

| Order | BlenderGym id | Results id | Family |
| :---: | :--- | :--- | :--- |
| 1 | placement11 | placement_0011 | placement |
| 2 | lighting8 | lighting_0008 | lighting |
| 3 | placement12 | placement_0012 | placement |
| 4 | lighting11 | lighting_0011 | lighting |
| 5 | placement17 | placement_0017 | placement |
| 6 | lighting12 | lighting_0012 | lighting |
| 7 | placement20 | placement_0020 | placement |
| 8 | lighting13 | lighting_0013 | lighting |
| 9 | placement31 | placement_0031 | placement |
| 10 | lighting16 | lighting_0016 | lighting |
| 11 | placement33 | placement_0033 | placement |
| 12 | lighting17 | lighting_0017 | lighting |
| 13 | placement35 | placement_0035 | placement |
| 14 | lighting19 | lighting_0019 | lighting |
| 15 | placement36 | placement_0036 | placement |
| 16 | lighting32 | lighting_0032 | lighting |
| 17 | placement37 | placement_0037 | placement |
| 18 | lighting33 | lighting_0033 | lighting |
| 19 | placement38 | placement_0038 | placement |
| 20 | lighting34 | lighting_0034 | lighting |
| 21 | placement39 | placement_0039 | placement |
| 22 | lighting35 | lighting_0035 | lighting |
| 23 | placement42 | placement_0042 | placement |
| 24 | lighting36 | lighting_0036 | lighting |
| 25 | placement45 | placement_0045 | placement |
| 26 | lighting37 | lighting_0037 | lighting |
| 27 | placement48 | placement_0048 | placement |
| 28 | lighting39 | lighting_0039 | lighting |
| 29 | placement49 | placement_0049 | placement |
| 30 | lighting40 | lighting_0040 | lighting |

The same ordered list is stored in `bench/eval_instances.txt` (one
BlenderGym id per line) for `bench/run_loop.py --instances @bench/eval_instances.txt`.

## 3. Systems

| ID | Generator | Verifier | Polish | Runner |
| :--- | :--- | :--- | :--- | :--- |
| S0 | none (start scene) | n/a | none | baseline renders |
| S1 | Nexus Auto (open VLM) | AI verifier (BlenderGym default) | none | `bench/run_s1_official.sh` |
| S2a | Nexus Auto (open VLM) | deterministic pixel + heatmap | off | `bench/run_loop.py --system S2a` |
| S2b | Nexus Auto (open VLM) | deterministic pixel + heatmap | on | `bench/run_loop.py --system S2b` |
| S3 | `deepseek-v4p1-flash-1214` | deterministic + heatmap | on | `bench/run_loop.py --system S3` (60 s race) |
| S4 | `deepseek-v4p1-flash-1214-ultrafast` | deterministic + heatmap | on | `bench/run_loop.py --system S4` (60 s race) |
| S5 | published CVPR 2025 numbers | n/a | n/a | external context only, never re-run |

- Budgets: **60 s wall clock** per instance for S2a, S2b, S3, S4; stall stop
  after 3 consecutive rounds with < 0.5% improvement; beam width 2; K = 4
  candidates per round; micro-polish max 12 evals. S1 uses the official
  BlenderGym tree (`--tree_dims 3x4`) with `fireworks-auto` as generator and
  verifier (the default AI-verifier tree search).
- **Reasoning budget (fixed control, all systems S1-S4):** every Nexus call
  sends `reasoning_effort: "low"` (`BLENDLOOP_REASONING_EFFORT=low`;
  `run_loop.py --reasoning-effort low`, `run_s1_official.sh` exports it, the
  Fireworks TaskSolver plug-in reads the same env var) and `max_tokens=4096`.
  Rationale (Spike B probe, `bench/SPIKE_B_NOTES.md`): at default effort the
  served `deepseek-v4p1-flash-1214-ultrafast` model burned 4096-8192+ tokens on
  reasoning and returned empty JSON (`finish_reason=length`); with
  `reasoning_effort=low` it emits valid JSON in ~4 s using ~200 reasoning
  tokens. The setting is recorded in telemetry.
- Loop inputs (identical for S2a/S2b/S3/S4): reference image =
  `renders/goal/render1.png`; scene = base `.blend` + `start.py` executed; scope
  = objects assigned `.location` in `start.py` (Placement) or lights assigned
  `.data.energy`/`.data.color`/`.location` in `start.py` (Lighting); edit text =
  `TASK_FAMILY_EDIT_TEXT` in `bench/bench_common.py`; worker renders 256x256
  (Workbench for Placement, EEVEE 8 samples for Lighting); Blender 3.6.0.
- The add-on never receives `goal.py`, goal state, or goal renders other than
  the single reference image (enforced by `tests/test_no_goal_leak.py`).

## 4. Verifier Weights (frozen before evaluation)

One weight vector is frozen for both P0 families. Dev-split sanity checks
(placement 4/46, lighting 7/31) produced no justified family-specific change,
so Placement and Lighting share the same constants, which are also the constants
in `addon/blendloop/verifier.py`:

```text
W_PIX  = 1.0
W_EDGE = 0.5
W_LUM  = 1.0
W_HIST = 0.5
W_SIL  = 1.0
```

Per-family table (identical frozen values):

| Family | Weight | Value |
| :--- | :--- | :--- |
| placement | W_PIX | 1.0 |
| placement | W_EDGE | 0.5 |
| placement | W_LUM | 1.0 |
| placement | W_HIST | 0.5 |
| placement | W_SIL | 1.0 |
| lighting | W_PIX | 1.0 |
| lighting | W_EDGE | 0.5 |
| lighting | W_LUM | 1.0 |
| lighting | W_HIST | 0.5 |
| lighting | W_SIL | 1.0 |

`tests/test_verifier.py::test_weights_frozen_match_protocol_constants` fails if
the code constants drift from this document. CLIP is never used inside the
verifier (only in official `evaluation.py`).

## 5. Metrics

- **B1 (official, `evaluation.py`):** `n_clip = 1 - CLIP ViT-B/32 cosine
  similarity` and photometric MSE (`pl`) on 512x512 Cycles renders from
  `bench_data/all_render_script.py`, mean over views; reported per system as
  mean of per-instance `selected_*` scores (falling back to `best_*`).
  Chamfer distance is not implemented upstream (`evaluation.py` TODO) -> null.
- **B2 (3D parameter error, `bench/param_error.py`):** static parse of hidden
  `goal.py` vs start/final normalized scene states. Placement: position (m),
  rotation (deg). Lighting: color RGB distance, energy relative %, position (m),
  rotation (deg). Blend shapes (P1): shape-key absolute error. Missing or
  malformed final parameters get an infinite penalty and `success = false`.
- **B3:** `improvement_ratio = error(final) / error(start)`; success iff
  `< 1.0` and the final state is valid. `B3_success_rate` = share successful.
- **B6 (held-out novel view):** photometric loss + silhouette IoU from a camera
  the loop never saw (`bench/heldout_view.py`, P1).
- **B7 (economics & telemetry):** USD totals from `fireworks_client` pricing
  (standard $0.15/$0.003/$0.60, ultrafast $0.375/$0.007/$1.50 per 1M tokens),
  cache hit % = `100 * cached_tokens / prompt_tokens`, invalid JSON rate over
  rounds, median rounds, served-model mix (`response.model`).
- **B8:** published BlenderGym leaderboard / human baseline, labeled external
  context only.

## 6. Pre-Registered Hypotheses

- **H1:** S2a (deterministic verifier, VLM-only) has a lower median B2
  improvement ratio than S1 (official AI verifier) at equal budget on the same
  instances. Verdict: `pass` if median(S2a) < median(S1), else `fail`;
  `inconclusive` if fewer than 10 paired instances.
- **H2:** S4 (Ultra-fast) beats S3 (standard) on median final B2 parameter
  error and completed rounds at a fixed 60 s budget. Verdict: `pass` if S4
  median error < S3 and S4 median rounds >= S3 rounds, else `fail`.
- **H3:** S2b (VLM + zero-token micro-polish) has a lower median B2 parameter
  error than S2a (VLM-only) at negligible extra wall-clock time (< 3 s mean
  polish time). Verdict: `pass` if median(final error S2b) < median(final error
  S2a), else `fail`.
- **H4:** S2b improves over the start scene (B3 success) on at least 65% of
  evaluated instances. Verdict: `pass` if success rate >= 0.65, else `fail`.
- **Honesty rule:** every verdict is reported verbatim; misses (worst 5 by
  improvement ratio) are published with tag and root cause.

## Amendment 1 (2026-12-20, post-run, disclosed): energy error denominator

**Context.** The protocol above was frozen before any evaluation. After the
S2a/S2b runs, review found a metric bug in `bench/param_error.py`: light energy
error was computed as a percentage of each light's own goal energy, so a light
whose goal energy is 0 W scored any non-zero final value as millions of percent
(capped at 1e6). lighting_0011 is the clearest case: goal = one 400 W light and
five 0 W lights; BlendLoop ended at 400.1 W on the main light with ~34 W
spill on two side lights — physically close to the goal — yet scored 20,000x
worse than the all-dark start. 7 of 9 "worse" lighting results were dominated
by this artifact.

**Change.** Energy error is now `100 * |final - goal| / ENERGY_REFERENCE` where
`ENERGY_REFERENCE = max(brightest goal-light energy, 1.0 W)`, derived from the
goal scene only and used identically for the start and final states, so
`improvement_ratio` measures real change. The cap (1e6 %) and the infinite
missing-parameter penalty are unchanged. Verified by hand-worked tests
(`tests/test_param_error.py`). The frozen verifier weights, instance list,
budgets and hypotheses are unchanged.

**Recomputation.** No re-run: `bench/recompute_results.py` re-derived
start/final/improvement from the saved `start.py`/`goal.py`/`best_edits`
(start.py fully covers every goal field in all 30 instances; verified).

**Old vs new — S2b (30 instances), same runs, same edits:**

| Metric | Old (per-light denominator) | New (goal-scene reference) |
| :--- | :--- | :--- |
| Success rate (B3) | 10/30 (33.3%) | 13/30 (43.3%) |
| Median improvement ratio (B2) | 1.000 | 1.000 |
| Mean improvement ratio | 33310 | 13.1 |
| Lighting: success | 5/15 (33%) | 8/15 (53%) |
| Lighting: median ratio | 1.383 | 0.908 |
| Lighting: mean ratio | 66620 | 25.3 |
| Placement: success | 5/15 (33%) | 5/15 (33%, unchanged) |
| Placement: median ratio | 1.000 | 1.000 (unchanged) |

Largest per-instance changes (S2b): lighting_0011 20000.000 -> 0.170
(fail -> success), lighting_0013 978868 -> 49.75 (fail), lighting_0017
2.000 -> 0.808 (fail -> success), lighting_0034 1.383 -> 0.908 (fail ->
success), lighting_0016 1.000 -> 0.656. Placement instances are unchanged
because their goals contain no zero-energy lights.

**S2a.** The pre-amendment S2a rows (success 11/30, median 1.000, lighting
6/15 median 1.354, placement 5/15 median 1.000, $0.766) were merged without
`best_edits`, so they cannot be recomputed; S2a is re-run once under the
amended metric and only the amended numbers are reported in the headline
tables. The pre-amendment S2a numbers are retained here for transparency.

**Model-mix disclosure.** Every S2 generator turn (S2a and S2b) was served by
`deepseek-v4p1-flash-1214-ultrafast` (Nexus `auto` routing), so S2 results
are effectively Ultra-fast-speed results; the clean standard-vs-ultrafast
comparison remains S3 vs S4.

**Machine-readable tagging.** In `bench/results/instances/*.json`, ablation rows
recomputed under the amended formula carry `metric_formula: "amendment-1"` (with
their `best_edits` kept for future recomputation); rows from the pre-amendment
run that lacked saved edits carry `metric_formula: "pre-amendment"` until the
S2a re-run replaces them. Normalized `start_state` is persisted in each record
so future recomputations do not depend on re-parsing `start.py`.

## Amendment 2 (2026-12-20, post-freeze): S2b-v2 loop stall fix

**Context.** The saved S2b/S3/S4 results and the locked voxel demo all stop with
`stop_reason = "stall"` after 3-5 rounds, often using under half the 60 s
budget. Round logs show two loop defects: (1) the prompt tail only ever
contained the beam leader's V and edits, so a model whose candidate was
accepted or rejected saw the same render, heatmap and history and resubmitted
the identical edit set in every later round (e.g. locked variant_01 rounds 0-2
and variant_04 rounds 0-3); (2) the 0.5% relative improvement threshold counted
real 0.1-0.3% V gains as stalls (variant_02 rounds 0-1, variant_03 round 2).

**Change (new system ID `S2b-v2`, same model, verifier weights, polish, budget,
instances and goals).**
- Every round after the first now carries a `Last round candidates (JSON)` block
  listing each candidate from the previous round with its V and a status
  (`accepted_new_best`, `rejected`, `duplicate`, `no_change`, `failed`) plus an
  explicit no-resubmit instruction (`addon/blendloop/loop_feedback.py`,
  `prompt_builder.py`; system prompt v2 in `prompts/generator_system.md`).
- Stall means no meaningful progress: 3 consecutive rounds with < 0.01%
  relative improvement (was 0.5%). All other loop constants are unchanged.

**Scope.** Existing S2a/S2b/S3/S4 and pre-freeze voxel results were produced by
the original loop and are kept untouched. The locked voxel demo is re-run under
S2b-v2 into `demo/voxel_diorama/locked/out-post-freeze/` beside the original
`out/`. The bench runner accepts `--system S2b-v2` for future placement runs.

## Amendment 3 (2026-12-20, post-freeze, committed before any S3-v2/S4-v2 run): fast lane

**Context.** The 60 s race logs show Ultra-fast (S4) finishing at median 35.4 s
with 4.0 rounds vs standard (S3) at 62.8 s with 3.5 rounds, then stopping on
stall with about 25 s of budget unused. Model time dominates each round
(median call ~3.9 s vs render ~0.65 s), and 26.8% of S2b rounds ended in
invalid JSON (one voxel round spent 8.4 s generating 16,384 tokens).

**New systems (post-freeze, same 30 pre-registered P0 instances, 60 s budget,
`reasoning_effort: "low"`, verifier weights, beam width 2, K=4, micro-polish).**
- `S3-v2`: model `deepseek-v4p1-flash-1214`, `fast_lane=True`.
- `S4-v2`: model `deepseek-v4p1-flash-1214-ultrafast`, `fast_lane=True`.

**Hypothesis H5 (post-freeze).** S4-v2 completes more rounds than S3-v2 in
60 s and reaches lower median final B2 parameter error. Reported as a separate
post-freeze race check; H1-H4 and the S0-S4 tables are unchanged.

**Changes, behind the `fast_lane` flag (S2b/S2b-v2/S3/S4 paths unchanged when
off):**
1. Request structured JSON output (`response_format` with the candidate JSON
   schema); if the API rejects it for the served model, fall back to the
   current parser and log `structured_output` per round.
2. Cap `max_tokens` at the measured p95 completion size of valid rounds plus
   50%: p95 = 5929.25 completion tokens over the 126 valid S2b rounds (of 159)
   in `bench/results/instances/*.json` before this amendment -> cap **8894**.
3. Issue K=4 single-candidate requests concurrently instead of one K=4
   request; validate and render each candidate as soon as it returns.
4. In race mode, do not stop on stall before the 60 s budget is spent.

**Storage and reporting.** Results are stored under `per_system["S3-v2"]` and
`per_system["S4-v2"]` (race block under `race["S3-v2"]` / `race["S4-v2"]`);
existing S2b, S2b-v2, S3 and S4 rows are untouched. Reported: rounds per run,
median final param error, invalid-JSON rate, cost, wall time, misses included.
