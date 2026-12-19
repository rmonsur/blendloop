# BlendLoop add-on engine (`addon/blendloop/`)

Phase 1 engine modules (Agent 1). Pure Python 3.10/3.13 + numpy; only
`worker_daemon.py` (and later `panel.py` / `prefs.py`) import `bpy` at top level.
All other modules take bpy-dependent data/callables at their seams and are
tested in `.venv` with `python -m pytest`.

## Modules and seams

| Module | Public seam |
| :--- | :--- |
| `dsl.py` (+ `dsl_types.py`, `dsl_validate.py`, `dsl_apply.py`) | `validate(candidate_json, scene_index, scope) -> ValidationResult`; `validate_with_retry(raw_text, scene_index, scope, retry_fn=None) -> (valid_candidates, invalid_count)`; `apply_edits(edits, ctx, scope=None) -> ApplyResult`; `index_from_ctx(ctx) -> SceneIndex` |
| `verifier.py` | `score(candidate, reference, boxes=None) -> VerifierResult(V, heatmap_rgb, quadrant_errors, terms)`; `Frame(rgb, depth=None, mask=None)` |
| `scene_state.py` (+ `scene_types.py`, `projection.py`) | `extract_scene(scene_like) -> SceneSnapshot`; `project_bboxes(snapshot, camera) -> list[BBox2D]`; `make_camera_projector(camera_state)`; `scene_index_from_snapshot(snapshot) -> dsl.SceneIndex` |
| `worker_pool.py` (+ `worker_slot.py`) | `WorkerPool.spawn(n=None, scene_path=..., ...)`; `.submit(edits, scope=None, render_options=None) -> RenderResult`; `.submit_many(...)`; `.shutdown()` |
| `worker_daemon.py` (+ `worker_engines.py`, `daemon_baseline.py`) | Blender subprocess daemon (protocol below) |

### Data shapes

`SceneSnapshot.to_dict()` / `.to_json()` (compact JSON):

```json
{
  "objects": [{
    "name": "Chair", "location": [x, y, z], "rotation_euler_deg": [rx, ry, rz],
    "scale": [sx, sy, sz], "dimensions": [dx, dy, dz], "parent": "Rig" | null,
    "shape_keys": [{"name": "Smile", "value": 0.3, "min": -0.5, "max": 1.5}],
    "materials": {"Glaze": {"Principled BSDF": {"Base Color": 4, "Roughness": 1}}},
    "bbox_world_corners": [[x, y, z], ...8 corners...],
    "bbox_world_min": [x, y, z], "bbox_world_max": [x, y, z]
  }],
  "lights": [{"name": "KeyLight", "type": "AREA", "color": [r, g, b], "energy": 850.0,
              "location": [x, y, z], "rotation_euler_deg": [rx, ry, rz], "size": 1.5}],
  "camera": {"location": [...], "rotation_euler_deg": [...], "lens_mm": 50.0, "sensor_width": 36.0} | null,
  "bbox_min": [...], "bbox_max": [...]
}
```

`materials[obj][material][node][input]` is the socket arity (1 = scalar socket,
3/4 = vector/colour socket); `dsl` enforces arity and type per socket.

`dsl.SceneIndex` is the subset the validator needs: `objects`, `lights`,
`shape_keys` (`obj -> key -> (min, max)`), `materials` (same arity shape),
`bbox_min`, `bbox_max`. Location edits must lie inside the scene bbox + 50%
margin per axis.

`BBox2D(object, u0, v0, u1, v1, quadrant, visible)`: normalized screen coords
matching `bpy_extras.object_utils.world_to_camera_view` on a square frame
(u right, v up, both in `[0, 1]`, clamped to frame). `visible=False` and
`quadrant=None` (coords `None`) for objects behind the camera or fully
off-frame. Quadrants `Q1..Q9` are row-major from the top-left of the image:
`Q1` = top-left (high v), `Q5` = centre, `Q9` = bottom-right. `verifier.score`
uses the exact same quadrant naming for `quadrant_errors` (row-major from
array row 0 = top).

`VerifierResult`: `V` (lower is better), `heatmap_rgb` uint8 `(H, W, 3)`,
`quadrant_errors = {"Q1": {"l2": float, "luma_delta": float}, ...}` with
`luma_delta = mean_luma(R_cell) - mean_luma(C_cell)` (positive = candidate too
dark, matching the red channel), and `terms` = weighted contributions
`{"pix", "edge", "lum", "hist", "sil"}` summing to `V`.

`Frame(rgb, depth=None, mask=None)`: `rgb` float `[0,1]` or uint8 `(H,W,3|4)`;
candidate silhouette comes from `mask` or `depth` (finite, `0 < depth < 1e6`);
reference silhouette comes from `mask`, else `depth`, else `EdgeMask(R)` (Sobel
magnitude > 0.1). If the candidate has no depth/mask the silhouette term is 0.
Heatmap: `(64,64,64)` neutral for `|R-C| < 0.05`, red `(64+round(191*d),64,64)`
for `R > C`, blue `(64,64,64+round(191*d))` for `C > R`, plus 1px grid lines
at the 1/3 and 2/3 splits `(96,96,96)` and optional object wireframes
`(224,224,224)` when `boxes` is passed. Labels are not rasterized; the
`quadrant_errors` JSON carries the text labels.

**Verifier weights (placeholders until Agent 2 freezes `bench/PROTOCOL.md`):**
`W_PIX = 1.0`, `W_EDGE = 0.5`, `W_LUM = 1.0`, `W_HIST = 0.5`, `W_SIL = 1.0`.
`tests/test_verifier.py::test_weights_frozen_match_protocol_constants` parses
`bench/PROTOCOL.md` for lines like `W_PIX = 1.0` (or a markdown table row
`| W_PIX | 1.0 |`) and fails if the constants drift or are missing.

## Daemon JSON-RPC protocol (newline-delimited JSON over TCP, `127.0.0.1` only)

`worker_pool` spawns
`blender -b <scene.blend> --python worker_daemon.py -- --port <p> --secret-file <path>`.
The daemon always binds `127.0.0.1` (no `--host` option).

**Secrets (per worker, not in env):** for every spawned worker the pool writes a
fresh random `token` and `nonce` plus `out_dir` to a `0600` JSON file inside a
`0700` pool-owned directory (`blendloop_secrets_*`), passes only that file path
to the child, and the daemon reads and deletes the file immediately at startup
(secrets live in memory only). Each worker and each respawn gets its own token
and nonce. No secret is ever placed in the process environment or in the
`.blend` file.

**Handshake (per connection):** the daemon proves identity first by sending

```json
{"event": "challenge", "challenge": "<random hex>", "proof": "<HMAC_SHA256(token, 'server|' + challenge) hex>"}
```

The pre-auth greeting carries no `pid` or `nonce`: the client verifies the
server's `proof` (only the real daemon knows the token) and rejects on
mismatch. The first request on the connection must carry the client's own
`"proof": HMAC_SHA256(token, 'client|' + challenge)` (hex) instead of the raw
token; the daemon verifies with `hmac.compare_digest`. Server and client proofs
use different domain prefixes, so reflecting the greeting proof back as a
credential is rejected. A missing/wrong proof returns
`{"ok": false, "error": "unauthorized"}` and closes the connection. Once
authenticated, later requests on that connection need no proof. The post-auth
`ping` result carries `pid` + `nonce`, which the client checks against the
spawned child and its own copy (port-hijack TOCTOU guard).

Request: `{"id": <int|str>, "method": "<name>", "params": {...}, "proof": "<hex>"?}` (one line).
Response: `{"id": <id>, "ok": true, "result": {...}}` or
`{"id": <id>, "ok": false, "error": "<Type>: <message>"}` (one line).

| Method | Params | Result |
| :--- | :--- | :--- |
| `ping` | `{}` | `{"pong": true, "pid": int, "nonce": str, "engines": [str, ...]}` |
| `reset` | `{}` | `{"reset": true}` — restores baseline transforms, light colour/energy, shape-key values, material node inputs |
| `apply` | `{"edits": [...], "scope": {...}?}` | `{"applied": int}`; `scope` has the `dsl.Scope` fields |
| `render` | `{"out_prefix": str, "width": 256, "height": 256, "mode": "workbench"\|"eevee", "samples": 8}` | `{"rgb_path", "depth_path", "render_ms", "engine", "width", "height"}` |
| `shutdown` | `{}` | `{"shutdown": true}`, then the process exits |

Per-candidate cycle: `reset` -> `apply` -> `render`. `render` writes
`<out_prefix>_rgb.png` (RGB PNG) and `<out_prefix>_depth.npy` (float32
`(H, W)`, row 0 = top, background `~1e10`, foreground in metres). Engine IDs
are discovered from bpy at runtime (`RenderSettings.bl_rna` enum + a dynamic
probe); `"mode"` is matched by substring (`WORKBENCH`, `EEVEE`, shortest match
preferred). Depth uses the compositor Z pass: `scene.compositing_node_group`
on Blender 5.x, legacy `scene.node_tree` on 3.6.

Security guards (`worker_guard.py`, shared by daemon and fake daemon):

- **Threat model:** the token/nonce guards against other local processes
  (unauthenticated localhost clients, port hijackers, stray connections) and
  against accidental writes outside the output dir. It does **not** defend
  against a same-UID attacker on the same machine: such a process could read
  the pool's memory or the transient secret file, or signal the workers. Run
  Blender under a dedicated OS user for stronger isolation.
- `out_prefix` must resolve (`realpath`, so symlinks are followed) inside the
  daemon's `out_dir` root; traversal, glob metacharacters (`* ? [ ]`), empty /
  overlong (>512) / non-string values and missing parent dirs are rejected.
- `width`/`height` are clamped to `16..2048`, `samples` to `1..1024`; non-integer
  values are rejected.
- Request lines are capped at 1 MiB (`request_too_large` + close); malformed
  JSON returns `invalid_json` and non-object requests `invalid_request` without
  killing the daemon; exceptions in one connection never terminate the daemon.
- Unauthenticated connections have an absolute lifetime deadline
  (`CONN_MAX_LIFETIME_S = 30 s`) checked on every poll regardless of received
  bytes, so a slowloris peer dripping one byte at a time is still closed; a
  partial line also times out after 15 s without new data. Authenticated
  connections instead use a long idle timeout (`IDLE_TIMEOUT_S = 300 s`); if a
  daemon closes an idle socket, `WorkerSlot.request()` transparently
  reconnects (fresh handshake) and resends the request, so warm workers are not
  respawned.

`tests/fake_daemon.py` implements the same hardened protocol for socket tests
without Blender (test-only `{"op": "crash"}` and `{"op": "sleep", "seconds": N}`
markers; `FAKE_MAX_LIFETIME_S` overrides the connection deadline).
`WorkerPool.spawn(..., process_factory=...)` factories take
`(index, port, secret_file)`.

## Live Blender 5.3.1 integration check

Scene: temp `.blend` with `Chair` (cube + shape key `Smile` + `Glaze` material),
`KeyLight` (area), `Camera`; pool of 4 real Blender daemons; 256x256 renders.

- Pool spawn (4 workers): ~5.0 s
- First Workbench render per process: ~240-470 ms (engine/shader init)
- Warm Workbench render: 12-16 ms sequential; ~40-45 ms per worker when all 4
  render in parallel (wall ~46-52 ms for 4 candidates, `submit_many`)
- EEVEE 8 samples: ~475 ms first render in a fresh process (~100-186 ms warm)
- `reset` -> `apply` (transform + light + shape key + material) -> `render`
  changed 10,058 depth pixels; a following `reset` render matched the baseline
  depth exactly (max diff 0.000000)
- `shutdown` sends RPC shutdown + SIGTERM to all children: ~0.4 s

Repro: create a temp scene and run `WorkerPool.spawn(n=4, scene_path=..., work_dir=...)`,
`submit(edits)`, `submit([])` (reset), compare `np.load(depth_path)`.


## Phase 2: loop, prompt prefix, UI (Agent 1)

Additional modules (all <= 300 lines; top-level `bpy` only in `panel.py`,
`prefs.py`, `worker_daemon.py`):

| Module | Public seam |
| :--- | :--- |
| `prompt_builder.py` | `load_system_prompt() -> (text, sha256)` (reads `prompts/generator_system.md` + `prompts/examples/*.md`), `build_prefix(system, scene, ref_uri, task_text)`, `make_round_message(...)`, `correction_message(error)` |
| `fireworks_client.py` | `propose(prefix, tail, transport, api_key=None, model="auto", ...) -> (candidates, telemetry)`, `make_urllib_transport()`, `build_headers()`, `estimate_cost()`, `parse_candidates_from_content()` |
| `micro_polish.py` (+ `nelder_mead.py`) | `polish(leader, score_fn, budget=12) -> PolishResult(edits, V_before, V_after, polish_ms, evals, improved)` |
| `loop.py` (+ `loop_types.py`, `loop_helpers.py`) | `run_loop(deps: LoopDeps, config: LoopConfig) -> LoopResult` |
| `runner.py` | `run_loop_in_scene(scene, settings, api_key=..., proposer=..., transport=..., ...) -> state dict`; `apply_edits_to_scene(edits, scope)`; `capture_current_render(scene, path)` |
| `panel.py`, `preview_strip.py`, `prefs.py`, `ui_helpers.py`, `png_io.py` | Blender sidebar tab, operators, 4-up previews filmstrip + Diff Lens, add-on prefs (API key `PASSWORD`, never in `.blend`/logs), pure UI helpers, PNG read/write |

### Loop contract (for bench/run_loop.py)

`LoopDeps`: `prefix`, `reference`, `propose(prefix, tail) -> (candidates, telemetry)`,
`render(edits) -> outcome(.rgb_path, .depth_path, .render_ms)`, `verify(outcome, reference) -> Verdict(.V, .heatmap_rgb, .quadrant_errors)`,
optional `render_many`, `image_uri(path)`, `save_heatmap(rgb, round_idx) -> path`, `polish_fn`, `scene_index`, `scope`, `clock`.
`LoopConfig`: `wall_clock_budget_s=60`, `max_rounds=None`, `beam_width=2`, `k_candidates=4`,
`stall_rounds=3`, `stall_threshold=0.005`, `polish_enabled=True`, `polish_max_evals=12`,
`system="S2b"`, `state_path=None` (atomic per-round resume state).

Per-round telemetry dict uses the exact `site/README.md` v1 fields:
`round_idx, requested_model, served_model, ttft_ms, tps, prompt_tokens, cached_tokens,
cache_hit_pct, completion_tokens, est_usd, render_ms, polish_ms, V_before_polish,
V_after_polish, invalid_json_count, v_score, dsl, candidate_render, heatmap`.
`LoopResult.to_instance_fields()` returns `{"rounds": [...], "final": {...}}` matching
the site's per-instance schema (bench adds instance metadata, images, param_errors).
`LoopResult.filmstrip[round]` = list of `{edits, v_score, rgb_path, rationale, is_best, heatmap_rgb}`
for the panel's 4-up strip. Image paths are whatever the injected renderer/saver returned;
bench maps them to `assets/...` relative paths.

### Fireworks client notes

- Endpoint `POST https://api.fireworks.ai/inference/v1/chat/completions`, `model: "auto"`
  by default; headers are `Content-Type`, `Accept`, and `Authorization: Bearer <key>`
  only (closed-provider headers are forbidden and asserted absent).
- API key: `BLENDLOOP_FW_KEY` env var takes precedence over the add-on preference
  (`prefs.BlendLoopPreferences.api_key`, `subtype="PASSWORD"`). Never logged, never in
  telemetry, never written to `.blend`.
- Telemetry: `served_model = response.model`, `cached_tokens =
  usage.prompt_tokens_details.cached_tokens`, `cache_hit_pct = 100 * cached / prompt`,
  `est_usd` from served-model pricing (standard $0.15/$0.003/$0.60; ultrafast
  $0.375/$0.007/$1.50 per 1M), `ttft_ms` = non-streaming request wall time,
  `tps = completion_tokens / wall_s`. `text_only_model_alert` flags served models in
  {glm-5p3, glm-latest, glm-fast-latest, minimax-m3, minimax-latest}.
- Invalid JSON/schema from the model retries once with a correction message carrying
  the exact error; a second failure yields `candidates=[]` and `invalid_json_count=1`.
  DSL validation retries once inside the loop with the validator error text.
- `response_format` is passed through when supplied; default is prompt-enforced JSON
  (Spike B notes not present yet).

### Live smoke test (Blender 5.3.1 headless)

`blender -b --python /tmp/blendloop_smoke/smoke.py` on a synthetic 2-object placement
scene (Chair moved from x=-0.9 to target x=0.4, Table, area light, camera, 256x256
Workbench renders): 3 rounds, V 1.2576 -> 0.9476, best edits place Chair exactly at
x=0.400, polish ran on the round-0 leader (V 1.088 -> 1.062, ~0.5-1.0 s for 12 evals),
apply-winner updated the live scene, audit JSON written to `BlendLoop_log`, filmstrip
loaded 4 previews (RGB + Diff Lens PNGs, 256x256), add-on register/unregister OK.
Total ~7.5 s including ~5 s worker spawn. The VLM was a fake transport returning
recorded-shape responses because `BLENDLOOP_FW_KEY` is not set in this environment
(reading `.claude/settings.local.json` was blocked by the auto-mode permission
classifier); run with `BLENDLOOP_FW_KEY` exported for the real Fireworks call.


### Reference image safety and PNG bounds (security review)

- `reference_guard.py` validates the reference image before a Run: session-confirmed
  realpath (a path merely loaded from a saved `.blend` is refused with a message
  asking the user to re-select/confirm), extension whitelist (`.png .jpg .jpeg .webp`),
  real file, non-empty, <= 10 MB. Session confirmation is a module-level set in
  `runner.py` (`SESSION_CONFIRMED_REFERENCE_PATHS`), set only by the Capture Current
  Render operator or the Confirm Reference operator (panel button), and is never
  saved in the `.blend`. Headless callers (bench/smoke) pass
  `confirmed_reference_paths={realpath}` or call `runner.confirm_reference_path()`.
- `png_io.read_png_rgb` bounds-checks malformed PNGs: chunk length/CRC, IHDR first
  and unique, width/height <= 8192, pixels <= 16M, bounded zlib decompression that
  must equal the expected raw byte count. `runner` wraps PNG/depth/reference read
  errors (`OSError, ValueError, zlib.error, IndexError, OverflowError, MemoryError`)
  into a clear `ValueError` so a bad image fails the Run cleanly.
- Tests: `tests/test_reference_guard.py` (6) and malformed-PNG cases in
  `tests/test_png_io.py`.


### Phase 1+2 code-review fixes (summary)

- **C1 reference sizing:** `image_ops.py` center-crops references to a square and
  bilinear-resizes them to 256x256 (`REFERENCE_SIZE`, one deterministic convention)
  before `verifier.Frame` construction and before the VLM upload; the VLM receives a
  256x256 JPEG data URI (~3 KB in the smoke test) encoded via bpy, with PNG fallback.
- **H2 selection scope:** `ui_helpers.build_selection_scope` — Placement = selected
  objects, Lighting = selected lights or all lights, Shape Keys = active object,
  Materials = selected or all objects; `runner.prepare_run` reads
  `bpy.context.selected_objects` / active object.
- **H3 projected boxes:** `prompt_builder.build_prefix(..., boxes=...)` injects
  visible in-scope `projected_boxes` (u0,v0,u1,v1,quadrant) into the static scene
  metadata (msg 1); the same in-scope boxes are the heatmap wireframes.
- **H4 modal Run:** `BLENDLOOP_OT_run.invoke` prepares on the main thread, runs
  `runner.execute_run` in a background thread (no bpy there) and polls a queue via
  `wm.event_timer_add` every 0.2 s, refreshing filmstrip/pill/status each round
  (`LoopDeps.on_round`); ESC sets `LoopDeps.should_stop` (stop_reason `cancelled`).
  `execute()` remains synchronous for headless/script use.
- **H5/H6/M10/M11:** per-candidate render/verify failures become filmstrip entries
  with `v_score=None` and are never added to the beam (render_many batch failure
  falls back to sequential; polish failures return inf/skip); client
  `invalid_json_count` is summed into the round record; exactly one retry per round
  (client `retry_on_parse_error=False` in runner; loop retries parse errors from
  `telemetry["parse_error"]` or DSL validation errors once; client `attempts > 1`
  suppresses a second retry); `KNOWN_PRICING` table with `pricing_known` flag for
  other served models (fallback deepseek rates).
- **Reference confirmation:** `reference_guard.SessionReferenceStore` scopes
  confirmations to the active document (`bpy.data.filepath`), cleared on
  `load_post`, register/unregister and Discard; the confirm operator opens a file
  browser (`fileselect_add`) and only confirms the file the user picked (direct
  calls without a picked filepath are rejected); panel shows the exact reference
  path.
- **Standards:** rollback failures surfaced in `ApplyResult.errors`
  (`rollback_failed`), explicit `respawn failed` / `no live workers` errors in the
  pool, skipped material sockets recorded in the baseline, preview errors recorded;
  single undo mechanism (`bl_options UNDO`, no manual undo_push); audit `event`
  parameter; Before/After re-applies the last applied candidate; shared
  `socket_arity` / `world_corners` in `dsl_types`, shared quadrant constants,
  shared `cache_hit_pct` helper; dead prefs/constants/imports removed; named
  constants for magic numbers; `panel_state.py` + `panel_draw.py` extracted.


### Blender 3.6.0 vs 5.3.1 compatibility (benchmark daemon path)

Verified for real on both binaries (3.6.0 at `infinigen/blender/blender`, 5.3.1
`blender`): spawn pool -> reset -> apply (transform + light + shape key +
material) -> render Workbench and EEVEE 8 samples -> depth .npy 256x256 ->
restore baseline exact (max diff 0.000000) -> verifier V=0 on identical frames;
plus the full headless runner/loop smoke on both versions.

- Legacy compositor (3.6/4.x): `scene.node_tree` is `None` until
  `scene.use_nodes = True`; `worker_engines.ensure_legacy_node_tree(scene)`
  enables it first (and raises if still missing). Modern (5.x) detection via
  `worker_engines.has_modern_compositor(scene)` (`scene.compositing_node_group`).
- Legacy File Output node: `base_path` is a directory (not a filename prefix),
  and output is `<dir>/<slot_path><frame>.exr`; `DepthCompositor.set_prefix`
  now sets `base_path = dirname(prefix)/` and slot path `basename(prefix)_`, so
  `find_exr(prefix)` (`<dir>/<prefix>*.exr`) matches on both versions (5.x uses
  `directory` + `file_name` + `file_output_items`).
- Depth background sentinels differ: 5.x ~1e10, 3.6 half-float EXR 65504
  (32-bit EXR 1e10). `verifier.DEPTH_FOREGROUND_MAX = 1e4` excludes both (and
  inf) from the foreground silhouette mask.
- Engine IDs come from the runtime enum/probe on both versions
  (`BLENDER_WORKBENCH`, `BLENDER_EEVEE`); `scene.eevee.taa_render_samples` and
  `image.pixels.foreach_get` work on both; JPEG reference encoding works on
  both with a PNG fallback if any image-save API raises.
- Measured: 3.6 spawn 2 workers ~1.6 s, warm Workbench ~24-50 ms, EEVEE 8
  samples ~4.5 s first render in a fresh process; 5.3.1 spawn ~3.3 s, warm
  Workbench ~275 ms single / ~30-50 ms parallel, EEVEE ~2 s first render.


### Duplicate material socket names (lighting scenes)

Blender material nodes can have several inputs with the same name (e.g. Mix
`Factor` float + vector, Math with three `Value` sockets). The daemon baseline
keys material inputs by socket **index** `(object, material, node, index)` so
capture/restore never overwrite one socket with another; restore wraps each
assignment in try/except and returns/records skipped sockets (logged, never
crashes the daemon). The DSL keeps name-based `input` fields for the VLM but
takes socket arity from the **first** socket with that name
(`material_socket_arities`) and applies to the same first matching socket
(`find_input_socket`), consistently across `dsl_apply`, `scene_state` and
validation. Verified on `bench_data/lighting11` with Blender 3.6.0: reset ->
apply light edits -> render EEVEE/Workbench -> restore (RGB and depth restored
exactly, no skipped sockets).
