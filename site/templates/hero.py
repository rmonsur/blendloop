"""Curtain wipe page: compare Start, BlendLoop final, and the hidden goal."""
from . import layout, util


def _scene_block(instance):
    iid = util.esc(instance["instance_id"])
    images = instance.get("images") or {}
    final = instance.get("final") or {}
    param_errors = (instance.get("param_errors") or {}).get("final") or {}
    param_badge = util.esc(f"Final 3D error: {util.param_error_summary(param_errors)}")
    cost_badge = util.esc(f"Cost: {util.fmt_usd(final.get('est_usd_total'))} for this scene")
    mix_badge = util.esc(f"Models: {util.model_mix_summary(final.get('model_mix'))}")
    return f"""    <article class="wipe-scene" data-scene="{iid}" data-name-start="Start" data-name-final="BlendLoop final" data-name-goal="Goal (hidden)">
      <div class="scene-head">
        <h3>{iid} <span class="family-chip">{util.esc(instance.get("task_family", ""))}</span></h3>
        <p class="scene-desc">{util.esc(instance.get("edit_description", ""))}</p>
      </div>
      <div class="wipe-stage">
        <img class="wipe-layer" data-layer="goal" src="assets/{util.esc(images.get("goal", ""))}" alt="Hidden goal render for {iid}">
        <img class="wipe-layer" data-layer="final" src="assets/{util.esc(images.get("final", ""))}" alt="BlendLoop final render for {iid}">
        <img class="wipe-layer" data-layer="start" src="assets/{util.esc(images.get("start", ""))}" alt="Start scene render for {iid}">
        <div class="wipe-divider" aria-hidden="true"><span class="wipe-handle"></span></div>
      </div>
      <div class="wipe-controls">
        <label class="wipe-label" for="wipe-{iid}">Drag to compare the three pictures</label>
        <input id="wipe-{iid}" class="wipe-range" type="range" min="0" max="1000" step="1" value="0" aria-valuetext="Start">
        <div class="wipe-legend"><span>Start</span><span>BlendLoop final</span><span>Goal (hidden)</span></div>
        <output class="wipe-stage-name" for="wipe-{iid}" aria-live="polite">Start</output>
      </div>
      <ul class="badge-row">
        <li class="badge badge-param">{param_badge}</li>
        <li class="badge badge-cost">{cost_badge}</li>
        <li class="badge badge-mix">{mix_badge}</li>
      </ul>
    </article>"""


def render_hero(instances):
    options = "".join(
        f'<option value="{util.esc(i["instance_id"])}">{util.esc(i["instance_id"])} &middot; {util.esc(i.get("task_family", ""))}</option>'
        for i in instances
    )
    blocks = "\n".join(_scene_block(instance) for instance in instances)
    explain = layout.explain_box(
        "Each slider compares three pictures of one scene. <strong>Start</strong> is the scene before BlendLoop touched it. "
        "<strong>BlendLoop final</strong> is what BlendLoop produced. <strong>Goal (hidden)</strong> is the answer picture the loop was trying to match. "
        "Drag the slider to wipe from one to the next. The badges below show how far the final scene is from the goal in 3D, what the scene cost, and which models answered.",
        "BlendLoop never saw the goal scene file, only the goal picture. Every change was rendered and scored by a simple pixel comparison, not by an AI judge. "
        "It improved 13 of the 30 benchmark scenes (and 6 of 10 shape-key scenes). The hidden goal is shown here after the run so you can check the result yourself. "
        "Lower 3D error is better.",
    )
    return f"""<div class="page-head">
  <h1>See what BlendLoop changed</h1>
  <p class="lede">Pick a task, then drag the slider to compare the start scene, BlendLoop's result, and the hidden goal.</p>
</div>
{explain}
  <section id="hero" class="single-column" aria-label="Curtain wipe results">
  <div class="scene-picker">
    <label for="hero-scene">Pick a task</label>
    <select id="hero-scene" class="scene-select" data-section="hero">{options}</select>
  </div>
  <div class="wipe-list">
{blocks}
  </div>
  </section>"""
