"""Round-by-round page: candidate render, heatmap, JSON edit, telemetry."""
import json

from . import layout, util


def _ms(value):
    if value is None:
        return "-"
    return f"{round(value):,} ms"


def _pills(rnd):
    before = rnd.get("V_before_polish")
    after = rnd.get("V_after_polish")
    polish_text = "skipped (invalid round)" if before is None and after is None else f"{util.fmt_num(before, 3)} -> {util.fmt_num(after, 3)}"
    round_cost = rnd.get("est_usd")
    items = [
        ("model that answered", util.esc(rnd.get("served_model", ""))),
        ("model requested", util.esc(rnd.get("requested_model", ""))),
        ("tokens per second", util.esc(util.fmt_num(rnd.get("tps"), 1))),
        ("prompt cache hit", util.esc(f"{rnd.get('cache_hit_pct', 0):.1f}%")),
        ("wait for reply", util.esc(_ms(rnd.get("ttft_ms")))),
        ("prompt tokens", util.esc(util.fmt_int(rnd.get("prompt_tokens")))),
        ("cached prompt tokens", util.esc(util.fmt_int(rnd.get("cached_tokens")))),
        ("answer tokens", util.esc(util.fmt_int(rnd.get("completion_tokens")))),
        ("round cost", util.esc(f"${round_cost:.4f}" if round_cost is not None else "-")),
        ("render time", util.esc(_ms(rnd.get("render_ms")))),
        ("polish time", util.esc(_ms(rnd.get("polish_ms")))),
        ("pixel score before and after polish", util.esc(polish_text)),
        ("invalid candidates", util.esc(str(rnd.get("invalid_json_count", 0)))),
    ]
    return "".join(
        f'<li class="pill"><span class="pill-key">{key}</span><span class="pill-val">{value}</span></li>'
        for key, value in items
    )


def _panel(instance_id, rnd, is_first):
    iid = util.esc(instance_id)
    idx = util.esc(rnd.get("round_idx", 0))
    hidden = "" if is_first else " hidden"
    dsl_text = util.esc(json.dumps(rnd.get("dsl", {}), indent=2))
    return f"""      <div class="round-panel" data-round="{idx}"{hidden}>
        <div class="round-visuals">
          <figure>
            <img src="assets/{util.esc(rnd.get("candidate_render", ""))}" alt="Candidate render for {iid} round {idx}">
            <figcaption>Best candidate from round {idx}</figcaption>
          </figure>
          <figure>
            <img src="assets/{util.esc(rnd.get("heatmap", ""))}" alt="Heatmap for {iid} round {idx}: red means the goal is brighter, blue means the candidate is brighter">
            <figcaption>Heatmap: red means the goal picture is brighter there, blue means the candidate is brighter</figcaption>
          </figure>
        </div>
        <div class="round-meta">
          <ul class="telemetry-pills">{_pills(rnd)}</ul>
          <div class="dsl-wrap">
            <h4>The exact JSON edit sent in round {idx}</h4>
            <pre class="dsl-block"><code>{dsl_text}</code></pre>
          </div>
        </div>
      </div>"""


def render_rounds(scene_id, rounds):
    """Round chips and panels shared by the round explorer and the demo page."""
    chips = "".join(
        f'<button class="round-chip{" is-active" if i == 0 else ""}" type="button" role="tab" '
        f'data-round="{util.esc(rnd.get("round_idx", 0))}" aria-selected="{"true" if i == 0 else "false"}">'
        f'R{util.esc(rnd.get("round_idx", 0))}</button>'
        for i, rnd in enumerate(rounds)
    )
    panels = "\n".join(_panel(scene_id, rnd, i == 0) for i, rnd in enumerate(rounds))
    return (
        f'<div class="scrub-bar" role="tablist" aria-label="Rounds for {util.esc(scene_id)}">{chips}</div>\n'
        f"{panels}"
    )


def _scene_block(instance):
    iid = util.esc(instance["instance_id"])
    rounds_html = render_rounds(instance["instance_id"], instance.get("rounds", []))
    return f"""    <article class="scrub-scene" data-scene="{iid}">
      <div class="scene-head">
        <h3>{iid} <span class="family-chip">{util.esc(instance.get("task_family", ""))}</span></h3>
        <p class="scene-desc">{util.esc(instance.get("edit_description", ""))}</p>
      </div>
      {rounds_html}
    </article>"""


def render_scrub(instances):
    options = "".join(
        f'<option value="{util.esc(i["instance_id"])}">{util.esc(i["instance_id"])} &middot; {util.esc(i.get("task_family", ""))}</option>'
        for i in instances
    )
    blocks = "\n".join(_scene_block(instance) for instance in instances)
    explain = layout.explain_box(
        "A task is one Blender scene plus one goal picture. In each round the model suggests up to four edits. Blender renders each edit and the pixel score keeps the best one. "
        "Pick a task, then click R0, R1, and so on to see the best candidate from that round: the rendered picture, a heatmap of where it differs from the goal, the exact JSON edit the model sent, and what the call cost.",
        "The model can only send a few safe, bounded JSON edits. It cannot run code or touch anything outside the objects and lights you allowed. "
        "A plain pixel comparison, not the model, decides which edit wins. Every number behind each decision is on this page: the model that answered, tokens, cache hits, render time, and cost.",
    )
    return f"""<div class="page-head">
  <h1>Watch one task, one round at a time</h1>
  <p class="lede">Pick a task and step through the rounds to see what the model tried and what the pixel score kept.</p>
</div>
{explain}
  <section id="explorer" aria-label="Round explorer results">
  <div class="scene-picker">
    <label for="explorer-scene">Pick a task</label>
    <select id="explorer-scene" class="scene-select" data-section="explorer">{options}</select>
  </div>
  <div class="scrub-list">
{blocks}
  </div>
  </section>"""
