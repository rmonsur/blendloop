# BlendLoop Build Checklist (TDD-Driven)

Source spec (NOT committed to this repo): `/Users/reshadmonsur/Documents/Git/hackathon/nexus-hackathon-planning/blendloop_spec_v2.md`
Skill references: `.claude/skills/tdd/SKILL.md`, `.claude/skills/codebase-design/SKILL.md`, `.claude/skills/code-review/SKILL.md` (not committed)

## Ground Rules (all agents)

- **TDD loop:** one test (RED) -> minimal implementation (GREEN) -> next slice. Never bulk-write tests. Tests verify behavior at the pre-agreed seams below, never internals.
- **Python compatibility:** every module in `addon/blendloop/` must import and run on **both Python 3.10 (Blender 3.6, benchmark) and Python 3.13 (Blender 5.3, live add-on)**. Stdlib + `numpy` only. No 3.11+ syntax (no `match`, no `X | Y` type unions in annotations at runtime).
- **bpy isolation:** no module may import `bpy` at module top level except `panel.py`, `prefs.py`, `__init__.py`, and `worker_daemon.py`. All bpy interaction flows through injectable callables/data passed in at the seam. Pure logic (dsl validation, verifier math, projection math, micro-polish, loop control) is testable in `.venv` (pytest, Python 3.10) with zero Blender.
- **Files:** max 300 lines per module; split rather than grow. No console.log/print in committed code except `worker_daemon.py` logging and CLI scripts. No emojis. No magic numbers - named constants.
- **Commits:** conventional format `type(scope): desc` with scope in `addon`, `bench`, `site`, `tests`, `docs`. End message with `Co-Authored-By: Claude Code <noreply@anthropic.com>`. Only `git add` your own directories. On `index.lock` conflict, wait 5s and retry. Never commit: `.claude/`, the spec sheet, `BlenderGym-Open/`, `bench_data/`, `.env*`, renders.
- **Push after every commit:** run `git push origin main` immediately after each commit (never batch pushes to the end). On transient failure wait 5s and retry; on non-fast-forward run `git pull --rebase origin main` then push. Never force-push.
- **Secrets:** Fireworks key only in Blender add-on prefs at runtime / env var `BLENDLOOP_FW_KEY` for bench. Never in code or committed files.

## Agreed Seams (test here, only here)

| Module | Public seam | Catches / misses |
| :--- | :--- | :--- |
| `dsl.py` | `validate(candidate_json, scene_index, scope) -> ValidationResult`; `apply_edits(edits, ctx) -> ApplyResult` | Schema violations, unknown names, non-finite/OOB values, scope/lock violations. Misses: bpy quirks (covered by daemon integration). |
| `scene_state.py` | `extract_scene(scene_like) -> SceneSnapshot` (pure data); `project_bboxes(snapshot, camera) -> list[BBox2D]` | Projection math, quadrant membership. Misses: real bpy scene graph (fake scene objects mirror bpy API surface). |
| `verifier.py` | `score(candidate, reference) -> VerifierResult(V, heatmap_rgb, quadrant_errors)` | V(C,R) terms, heatmap channel encoding, 3x3 table. Pure numpy. |
| `worker_pool.py` | `WorkerPool.spawn(n)`, `.submit(edits) -> RenderResult`, `.shutdown()` | Dispatch, timeout, respawn, parallelism (tested against a fake daemon over real sockets). |
| `micro_polish.py` | `polish(leader, score_fn, budget) -> PolishResult` | Convergence on synthetic optima; token-free guarantee (no client import). |
| `loop.py` | `run_loop(deps, config) -> LoopResult` with injected proposer/renderer/verifier | Budget stop, beam update, stall stop (3 rounds <0.5%), telemetry fields. |
| `fireworks_client.py` | `propose(prefix, tail, transport) -> (candidates, telemetry)` | Request shape (cache-friendly prefix order), telemetry extraction. Mocks must copy recorded Spike A responses. |
| `param_error.py` | `param_errors(goal_state, final_state) -> ParamErrors`; `improvement_ratio(start, final)` | B2/B3 computation vs hand-worked examples. |
| `export_metadata.py` | `export(loop_outputs, out_path) -> metadata.json` | Official `evaluation.py` compatibility. |
| `test_no_goal_leak.py` | static scan of `addon/blendloop/` | Any `goal` path reference. |
| `build_site.py` | `build(results_dir, out_dir) -> dist/` | Renders from mock + real JSON; zero-login static output. |

---

## Phase 0 - Setup (DONE)

- [x] Repo + `.gitignore` (key file, `.env*`, BlenderGym-Open, bench_data, renders)
- [x] Nexus CLI open-only routing, project-scoped settings
- [x] Spike A: `model: "auto"` accepts 2 images + returns strict JSON (served `deepseek-v4p1-flash-1214-ultrafast`, ~1.5-2 s)
- [x] `.venv` (uv, Python 3.10.19), pytest + numpy installed
- [x] Engineering skills installed at `.claude/skills/` (MIT)

## Phase 1 - Spike B + Engine Foundations (parallel, exit by Dec 19 21:00 UTC)

### Agent 2 - Spike B: BlenderGym green (BLOCKING for bench work)
- [x] `bench/setup_blendergym.sh`: HTTPS clone of `BlenderGym-Open` into ignored `BlenderGym-Open/`; patch SSH->HTTPS in `starter_setup.sh`; deps into `.venv`; `BG_bench_data` download via `generate_benchdata.py` (pinned commit 67c8b48 + SHA-256 for dmg/zip, fail-closed)
- [x] Verify from source whether Placement/Lighting need Infinigen or only its Blender 3.6 (read `system/blender_base/standard.py`, `lighting_adjustments.py`, `pipeline_render_script.py`) — verdict: Blender 3.6 binary only, no Infinigen
- [x] `inference.py --task test` runs end-to-end (mock HTTP transport, key unavailable); `evaluation.py` produces `overall_scores.json` (GREEN, exit 0)
- [x] Record findings in `bench/SPIKE_B_NOTES.md` (Blender path, engine IDs, task dir structure, metadata schema)
- [ ] Test `response_format` JSON schema + `usage.prompt_tokens_details.cached_tokens` via one script; record in notes — script committed (`bench/spike_fireworks_api.py`), PENDING_RUN (needs `BLENDLOOP_FW_KEY`)

### Agent 1 - Engine modules (TDD, in `addon/blendloop/` + `tests/`)
- [x] `dsl.py` cycles:
  - [x] test: valid spec-sheet example passes `validate` (worked example as source of truth)
  - [x] test: unknown object/light/key/material name rejected with named error
  - [x] test: non-finite (NaN/inf) and out-of-bounds values rejected (location outside bbox+50%, scale, energy, color, shape-key min/max)
  - [x] test: edit outside user scope or violating locked-object constraint rejected
  - [x] test: `apply_edits` mutates nothing on validation failure; applies all-or-nothing (immutability of input edit set)
  - [x] test: 4 op families each apply correctly against a fake `ctx` mirroring bpy attribute surface
  - [x] test: invalid JSON -> retry-once-with-error-message flow returns `(retried_candidates, invalid_count)`
- [x] `verifier.py` cycles:
  - [x] test: identical candidate/reference -> V == 0 and all 9 quadrants zero
  - [x] test: pure luminance shift moves `w_lum` term by exact hand-computed amount
  - [x] test: heatmap red channel where R > C, blue where C > R, neutral grey where |d| < 0.05
  - [x] test: 3x3 quadrant table values match hand-computed L2/luma per cell
  - [x] test: silhouette IoU term: translated box silhouette lowers IoU predictably
  - [x] test: weights frozen from `bench/PROTOCOL.md` constants (fail if drifted)
- [x] `scene_state.py` cycles:
  - [x] test: snapshot serialization includes all spec fields (transforms, lights, shape keys, camera intrinsics)
  - [x] test: on-axis centered object projects to full-frame bbox / Q5 membership
  - [x] test: off-center object lands in expected quadrant; behind-camera object rejected/marked
- [x] `worker_pool.py` + `worker_daemon.py` cycles:
  - [x] test: fake daemon over real localhost socket answers newline-delimited JSON-RPC apply/render/reset
  - [x] test: pool renders 4 candidates in parallel (wall clock < 2x single, timing-based with generous margin)
  - [x] test: 15 s job timeout raises, dead worker respawns, pool survives
  - [x] test: clean SIGTERM shutdown of all children
  - [x] daemon protocol doc comment: request/response schema (used by Agent 3 mock + bench)
- [x] Live check inside Blender 5.3: spawn pool on a temp scene, render 256x256, restore baseline (manual/integration, record ms)
  - Notes (Blender 5.3.1, 10-core Apple Silicon, 256x256, temp scene with Cube+Area light+Camera+shape key+Principled material):
    pool spawn (4 workers) ~5.0 s; first Workbench render per process ~240-470 ms (shader init); warm Workbench render 12-16 ms sequential, ~40-45 ms/worker when 4 render in parallel (wall ~46-52 ms for 4 candidates); EEVEE 8 samples ~475 ms first render in a fresh process (~100-186 ms warm); reset -> apply -> render restores baseline exactly (max depth diff 0.000000); SIGTERM shutdown of 4 workers ~0.4 s. Full protocol + shapes in `addon/README.md`.

### Agent 3 - Site skeleton (mock data, in `site/`) — DONE (commits df1479b..deeaef5)
- [x] `build_site.py` + `templates/`: dark-mode, zero-login, zero-build-deps static output
- [x] curtain wipe slider component (3-layer: start -> final -> ground truth) on mock PNGs
- [x] round-by-round scrub bar (candidate render, heatmap, DSL JSON, model/tok-s/cache pill)
- [x] Standard vs Ultra-fast split-screen race + error-vs-seconds curve (mock series)
- [x] summary/ablation table (B1-B8, H1-H4) + honest misses gallery tab from mock JSON
- [x] mock `site/mock_results/*.json` shaped exactly like `bench/results` schema -> AGENTS 1/2 consume same shape (contract: `site/README.md`)
- [x] test: `build_site.py` on mock JSON produces `dist/index.html` + assets; all internal links resolve offline (16 passed)
- Note: results images live in `results/assets/` (root .gitignore ignores any `renders/` dir at any depth)

## Phase 2 - Integration (Dec 19 21:00-01:00 UTC)

- [x] `fireworks_client.py` (Agent 1): urllib transport injectable; static-prefix layout (system schema msg 0, scene+ref image msg 1, dynamic tail msgs 2+); telemetry extraction (`response.model`, cached_tokens, TTFT, tok/s, est_usd); mocks copied from recorded Spike A JSON
  - Notes: split into `prompt_builder.py` (loads `prompts/generator_system.md` + `prompts/examples/*.md`, sha256 system hash) and `fireworks_client.py` (`propose(prefix, tail, transport, api_key=...) -> (candidates, telemetry)`). Retries once on invalid JSON with the exact error message; flags text-only served models; HTTP 429 -> `RateLimitError`; no closed-provider headers. `ttft_ms` is non-streaming request wall time; `tps = completion_tokens / wall_s`. Tests: `tests/test_fireworks_client.py` (14).
- [x] `micro_polish.py` (Agent 1): coordinate + Nelder-Mead over injected `score_fn`; decaying step sizes; beats leader on synthetic quadratic basin; `polish_ms` + before/after V logged
  - Notes: `polish(leader, score_fn, budget=12) -> PolishResult(edits, V_before, V_after, polish_ms, evals, improved)`; steps pos 0.08->0.015 m, rot 8->1.5 deg, energy 15%->3% (`STEP_DECAY=0.75`); Nelder-Mead in `nelder_mead.py`; zero-token source check test. Tests: `tests/test_micro_polish.py` (7).
- [x] `loop.py` (Agent 1): full controller with fakes - budget stop, beam width 2, stall stop, per-round telemetry dict with every spec field, resumable state written per instance
  - Notes: `run_loop(deps, config) -> LoopResult`; round telemetry uses the exact `site/README.md` field names (19 keys incl. `v_score`, `dsl`, `candidate_render`, `heatmap`); `LoopResult.to_instance_fields()` -> `{rounds, final}` ready for bench JSON; `filmstrip` holds per-round candidate thumbs/scores for the panel; optional `config.state_path` writes atomic per-round state; candidates truncated to K=4 before validation; budget re-checked per candidate render; retry error text bounded. Tests: `tests/test_loop.py` (14).
- [x] `panel.py` + `preview_strip.py` + `prefs.py` (Agent 1): sidebar tab, scope checkboxes, constraint field, budget selector, 4-up filmstrip via `bpy.utils.previews`, Diff Lens toggle, telemetry pill, Apply Winner as single undo step, `BlendLoop_log` text block
  - Notes: plus `runner.py` (live-scene glue), `ui_helpers.py` (pure pill/lock/audit formatting), `png_io.py` (stdlib+numpy PNG read/write), `__init__.py` register/unregister. Verified in headless Blender 5.3.1: register/unregister, settings, Capture Current Render, toggle/discard operators, and full end-to-end loop smoke test (synthetic 2-object placement scene, real warm worker daemons, real verifier + loop + micro-polish, fake VLM transport because no `BLENDLOOP_FW_KEY` env key is available; 3 rounds, V 1.258 -> 0.948, winner moved Chair to x=0.400 = target, apply winner + audit log + filmstrip previews + Diff Lens PNGs OK, ~7.5 s total incl. ~5 s worker spawn). Preview `icon_id` is 0 in headless Blender (no UI context) but images load at 256x256; icons render in the live UI. Live UI click-through on a real Fireworks key still pending (human). Tests: `tests/test_ui_helpers.py` (5), `tests/test_png_io.py` (3).
- [x] Root `README.md` + add-on packaging (Agent 1): rubric-shaped README (pitch, architecture, install, benchmark design S0-S4/H1-H4/B1-B8 with TBD numbers, limits, reproduce, credits/license); `scripts/package_addon.sh` + `scripts/package_addon.py` build `dist/blendloop-addon.zip` (layout `blendloop/__init__.py`, all modules, bundled `blendloop/prompts/`; `dist/` and `*.zip` gitignored) with `tests/test_package_addon.py` verifying layout + importability from the extracted zip
- [x] `bench/run_loop.py` (Agent 2): headless S2a/S2b runner driving the same loop modules in Blender 3.6; resumable (per-instance JSON, stop-on-429, record last finished) — verified on Blender 3.6 dev instance placement4 (fake transport, exit 0, assets+record written)
- [x] `bench/param_error.py` (Agent 2, TDD): hand-worked placement/lighting/shape-key error examples; improvement ratio < 1.0 = success (split into goal_parser.py + param_error.py; fail-closed, 29 tests)
- [x] `bench/export_metadata.py` (Agent 2): BlendLoop outputs -> official `evaluation.py` metadata format; verified by running evaluation on a dev instance (chain run_loop -> export -> evaluation -> summarize green)
- [x] `tests/test_no_goal_leak.py` (Agent 2): static scan, green (9 tests)
- [x] Freeze `bench/PROTOCOL.md`: 30 stratified P0 instances (SEED=20261219, ordered, truncatable), verifier weights, hypotheses H1-H4; commit + push
- [ ] End-to-end in live Blender UI on 1 Placement + 1 Lighting scene (exit criterion) — headless Blender 3.6 + 5.3.1 smoke green with fake transport; live modal click-through + real key pending human
- [x] Run `/code-review` (or `.claude/skills/code-review/SKILL.md` process) on the diff since Phase 1 tag; fix CRITICAL/HIGH — two-axis review done (Standards 16 + Spec 20 findings); all CRITICAL/HIGH fixed and verified

## Review fixes (Agent 1, Phase 1+2)

All findings from the security and code reviews were fixed TDD-style and pushed.

### Security review - daemon IPC (Phase 1)
- [x] Token authentication on every connection; bind `127.0.0.1` only; `out_prefix` confined to `realpath` inside `--out-dir` (rejects traversal, globs, overlong/non-string, missing parent, symlink escape); width/height clamped 16..2048, samples 1..1024; 1 MiB request cap; malformed JSON / non-object requests answered without killing the daemon; per-connection exception isolation.
- [x] Per-worker random token + nonce written to a 0600 secret file in a 0700 pool-owned directory (read and deleted by the daemon at startup; never in env); fresh token/nonce per worker and respawn.
- [x] Handshake: daemon sends `{event: challenge, challenge, proof: HMAC(token, "server|"+challenge)}` (no pid/nonce pre-auth); client verifies the server proof, answers the first request with `proof: HMAC(token, "client|"+challenge)` (domain-separated; reflecting the server proof is rejected); post-auth `ping` returns `pid` + `nonce` checked against the spawned child.
- [x] Slowloris: absolute deadline while unauthenticated (`CONN_MAX_LIFETIME_S`); authenticated connections use a long idle timeout and `WorkerSlot.request()` transparently reconnects + resends on a closed idle socket (no respawn).
- [x] Respawn failures surfaced explicitly (`respawn failed`, `no live workers`) instead of re-queueing dead slots; rollback failures surfaced as `rollback_failed` in `ApplyResult.errors`; skipped baseline sockets recorded.

### Security review - loop, reference guard, PNG parser (Phase 2)
- [x] Loop: candidates truncated to `k_candidates` before validation/rendering; wall-clock budget re-checked before each candidate render; retry error text bounded (8 errors / 1200 chars).
- [x] Reference image: extension whitelist (`.png .jpg .jpeg .webp`), 10 MB cap, realpath, and session confirmation only via a genuine user selection (file-browser operator or Capture Current Render); a path merely loaded from a saved `.blend` is refused; direct confirm calls without a picked file are rejected; the panel shows the exact path.
- [x] Confirmations are scoped per active document (`SessionReferenceStore` keyed by `bpy.data.filepath`), cleared on `load_post`, register/unregister and Discard (no cross-document reuse).
- [x] PNG parser bounds: width/height <= 8192, pixels <= 16M, chunk length + CRC checks, IHDR first/unique, bounded zlib decompression matching the expected raw byte count; runner wraps PNG/depth/reference read errors so malformed images fail the Run cleanly.

### Code review - spec findings (Phase 1+2)
- [x] **C1** Reference center-cropped + resized to 256x256 (`image_ops.py`) before `verifier.Frame` and before the VLM upload (256x256 JPEG data URI via bpy, PNG fallback).
- [x] **H2** Scope from selection: Placement = selected objects, Lighting = selected lights or all lights, Shape Keys = active object, Materials = selected or all.
- [x] **H3** Visible in-scope projected boxes `[u0,v0,u1,v1]` + quadrant injected into static scene metadata; same boxes used as heatmap wireframes.
- [x] **H4** Modal Run operator: main-thread prepare, background `execute_run` (no bpy in thread), 0.2 s timer polling a queue to refresh filmstrip + telemetry pill + status each round; ESC cancels via `should_stop`.
- [x] **H5** Per-candidate render/verify failures become failed filmstrip entries (`v_score=None`) and never enter the beam; batch failure falls back to sequential; polish failures are guarded.
- [x] **H6** Client `invalid_json_count` summed into the round record (no more 0 on unparseable JSON).
- [x] **M7** Single undo mechanism (`bl_options={'REGISTER','UNDO'}` only, manual `undo_push` removed).
- [x] **M10** Exactly one retry per round (client `retry_on_parse_error=False` in runner; loop retries parse or validation errors once; client `attempts > 1` suppresses a second retry); both attempts billed.
- [x] **M11** Pricing table (`KNOWN_PRICING`) keyed by served model with fallback rates and a `pricing_known` flag.
- [x] **L15** Audit `event` parameter (`apply_winner` / `apply_candidate`); **L16** dead prefs removed; **L17** Before/After re-applies the last applied edits; **L18** in-scope wireframes.
- [x] **S1** Daemon/slot docstrings match the final handshake; **S3** no silent swallowing (rollback, respawn, baseline sockets, preview errors all surfaced/recorded).
- [x] Standards cleanups: dead constants/imports/functions removed; magic numbers named (`MIN_DELTA`, `RECV_CHUNK_BYTES`, `DEFAULT_WALL_CLOCK_BUDGET_S`, `K_CANDIDATES`); shared `socket_arity`/`world_corners`, quadrant constants, `cache_hit_pct`; `panel_state.py` + `panel_draw.py` extracted (panel.py 298 lines); `reset_state()` encapsulation; loop no longer mutates beam entries; micro_polish uses `OP_*`/`KIND_*` constants and raises on unknown kind; `run_loop` and `run_loop_in_scene` split.
- [x] Blender 3.6.0 benchmark blocker: `DepthCompositor._setup_legacy` now calls `worker_engines.ensure_legacy_node_tree(scene)` (`scene.node_tree` is None until `scene.use_nodes = True` in 3.6), legacy File Output `base_path` treated as a directory (`<dir>/<prefix>_<frame>.exr` matching `find_exr`), `verifier.DEPTH_FOREGROUND_MAX = 1e4` so 3.6's 65504 depth sentinel is not foreground, JPEG reference encoding fallback broadened. Verified real daemon cycle (reset/apply/render Workbench + EEVEE, restore exact, depth 256x256) and full headless smoke on BOTH Blender 3.6.0 and 5.3.1.
- [ ] Consciously deferred: heatmap text labels not rasterized (accepted; labels in `quadrant_errors`); live Fireworks API smoke pending `BLENDLOOP_FW_KEY`; live Blender UI modal click-through pending a human session.

## Phase 3 - Overnight eval (unattended, Dec 20 01:00-08:00 UTC)

- [x] Check Nexus pass % used before launching; shrink list from tail if needed
  - Notes: full 30-instance list run (15 Placement + 15 Lighting, SEED=20261219); list not truncated.
- [x] S2b then S2a across pre-registered instances, resumable runner, JSON per instance
  - Notes: S2b 30/30 banked; S2a re-run once under the Amendment 1 energy metric (30/30) — see `bench/PROTOCOL.md` Amendment 1.
- [x] Official `evaluation.py` + `param_error.py` + B2/B3 banked into `bench/results/`
  - Notes: B2/B3 banked for all systems; official B1 completed and banked (commit 767f675): S0 photometric 0.01372 / CLIP 0.960, S1 0.00496 / 0.978, S2a 0.00878 / 0.974, S2b 0.00790 / 0.975 (chamfer null upstream; S3/S4 race-only, no official B1). lighting_0037's S2b proposal (dropped by `evaluation.py`) was re-rendered and scored with the official scripts. Remaining verify-script FAILs are outside bench scope: Blend Shapes family not run, S2b-v2 placement variant, voxel summary.
- [x] B6 held-out novel-view scores
  - Notes: S2b held-out photometric 0.0121, silhouette IoU 0.982.
- [x] Morning audit: exact N, failures categorized
  - Notes: N = 30 (15 + 15). Misses tagged (`invalid-json`, `perspective-ambiguity`) in `bench/results/summary.json`; 7 Placement ratio-1.000 cases confirmed as `stop_reason="stall"`, `best_edits=[]`.

## Phase 4 - S1 race + site live (Dec 20 08:00-17:00 UTC)

- [x] S1 official AI-verifier run on identical instances (H1)
  - Notes: S1 30/30; success 14/30 (46.7%), median ratio 1.000, $5.40 total ($0.386/solved), cache 40.7%, invalid JSON 0%. H1 FAIL (tie on median ratio; S1 edged S2a 12/30 and S2b 13/30 on success rate).
- [x] S3 vs S4 60 s speed race (H2)
  - Notes: S4 4.0 median rounds / 10.13 median final B2 error vs S3 3.5 / 12.79; S3 $0.31, S4 $1.11. H2 PASS.
- [x] `site/` rebuilt from real `bench/results/*.json`; deploy GitHub Pages; incognito verify
  - Notes: site rebuilt from the 30 real instances and deployed at https://rmonsur.github.io/blendloop/ (mock data no longer shown); voxel diorama wired into the Photo-to-Scene tab. Incognito check is a human step before submission.
- [x] README: pitch, numbers, honest misses, install, reproduce, limits, credits (BlenderGym authors, no vendored code)
  - Notes: README updated with real H1-H4 verdicts (H1/H3/H4 FAIL, H2 PASS), B1-B8 numbers (official B1: S1 0.00496 / 0.978 leads S2a 0.00878 / 0.974 and S2b 0.00790 / 0.975; S3/S4 race-only), Amendment 1 old-vs-new table, mixed-speed + text-only-glm-5p3-slip disclosures, S3/S4 asset-overwrite fix, lighting_0037 re-score, placement stall finding, lighting_0036 diagnosis, honest misses table, voxel diorama showcase, live explorer URL.

## Phase 5 - Video + submission (Dec 20 17:00 -> Dec 21 04:00 UTC)

- [ ] 2:30 demo video per spec script (all 4 required parts, favorite-feature line)
- [ ] `blendloop-addon.zip` tested on clean Blender 5.3
- [ ] Secret scan, tag `v1.0-submission`, HackerSquad upload, redacted Nexus dashboard proof
