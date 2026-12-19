"""Round-by-round explorer: candidate render, residual heatmap, DSL JSON, telemetry."""
import json

from . import util


def _pills(rnd):
    before = rnd.get("V_before_polish")
    after = rnd.get("V_after_polish")
    polish_text = "skipped (invalid round)" if before is None and after is None else f"{util.fmt_num(before, 3)} -> {util.fmt_num(after, 3)}"
    items = [
        ("served model", util.esc(rnd.get("served_model", ""))),
        ("requested", util.esc(rnd.get("requested_model", ""))),
        ("tok/s", util.esc(util.fmt_num(rnd.get("tps"), 1))),
        ("cache hit", util.esc(f"{rnd.get('cache_hit_pct', 0)}%")),
        ("TTFT", util.esc(f"{rnd.get('ttft_ms', 0)} ms")),
        ("prompt tokens", util.esc(util.fmt_int(rnd.get("prompt_tokens")))),
        ("cached tokens", util.esc(util.fmt_int(rnd.get("cached_tokens")))),
        ("completion tokens", util.esc(util.fmt_int(rnd.get("completion_tokens")))),
        ("round cost", util.esc(util.fmt_usd(rnd.get("est_usd")))),
        ("render", util.esc(f"{rnd.get('render_ms', 0)} ms")),
        ("polish", util.esc(f"{rnd.get('polish_ms', 0)} ms")),
        ("V before/after polish", util.esc(polish_text)),
        ("invalid JSON", util.esc(str(rnd.get("invalid_json_count", 0)))),
    ]
    return "".join(
        f'<li class="pill"><span class="pill-key">{key}</span><span class="pill-val">{value}</span></li>'
        for key, value in items
    )


def _panel(instance, rnd, is_first):
    iid = util.esc(instance["instance_id"])
    idx = rnd.get("round_idx", 0)
    hidden = "" if is_first else " hidden"
    dsl_text = util.esc(json.dumps(rnd.get("dsl", {}), indent=2))
    return f"""      <div class="round-panel" data-round="{idx}"{hidden}>
        <div class="round-visuals">
          <figure>
            <img src="assets/{util.esc(rnd.get("candidate_render", ""))}" alt="Candidate render for {iid} round {idx}">
            <figcaption>Candidate render &middot; round {idx}</figcaption>
          </figure>
          <figure>
            <img src="assets/{util.esc(rnd.get("heatmap", ""))}" alt="Signed spatial residual heatmap fed to the VLM for {iid} round {idx}">
            <figcaption>Signed residual heatmap (red: reference brighter, blue: candidate brighter)</figcaption>
          </figure>
        </div>
        <div class="round-meta">
          <ul class="telemetry-pills">{_pills(rnd)}</ul>
          <div class="dsl-wrap">
            <h4>Exact JSON DSL emitted &middot; round {idx}</h4>
            <pre class="dsl-block"><code>{dsl_text}</code></pre>
          </div>
        </div>
      </div>"""


def _scene_block(instance):
    iid = util.esc(instance["instance_id"])
    rounds = instance.get("rounds", [])
    chips = "".join(
        f'<button class="round-chip{" is-active" if i == 0 else ""}" type="button" role="tab" '
        f'data-round="{rnd.get("round_idx", 0)}" aria-selected="{"true" if i == 0 else "false"}">'
        f'R{rnd.get("round_idx", 0)}</button>'
        for i, rnd in enumerate(rounds)
    )
    panels = "\n".join(_panel(instance, rnd, i == 0) for i, rnd in enumerate(rounds))
    return f"""    <article class="scrub-scene" data-scene="{iid}">
      <div class="scene-head">
        <h3>{iid} <span class="family-chip">{util.esc(instance.get("task_family", ""))}</span></h3>
        <p class="scene-desc">{util.esc(instance.get("edit_description", ""))}</p>
      </div>
      <div class="scrub-bar" role="tablist" aria-label="Rounds for {iid}">{chips}</div>
{panels}
    </article>"""


def render_scrub(instances):
    options = "".join(
        f'<option value="{util.esc(i["instance_id"])}">{util.esc(i["instance_id"])} &middot; {util.esc(i.get("task_family", ""))}</option>'
        for i in instances
    )
    blocks = "\n".join(_scene_block(instance) for instance in instances)
    return f"""<section id="explorer" class="panel" role="tabpanel" aria-label="Round-by-round explorer">
  <div class="section-head">
    <h2>Round-by-Round Scrub Bar</h2>
    <p class="lede">Pick a scene and scrub from Round 0 to Round N. Each round shows the candidate render, the signed spatial residual heatmap fed back to the VLM, the exact JSON DSL emitted, and the serving model, tok/s, and prompt-cache hit for that turn.</p>
  </div>
  <div class="scene-picker">
    <label for="explorer-scene">Scene</label>
    <select id="explorer-scene" class="scene-select" data-section="explorer">{options}</select>
  </div>
  <div class="scrub-list">
{blocks}
  </div>
</section>"""
