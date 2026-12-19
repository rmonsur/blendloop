"""Hero section: curtain-wipe slider across Start -> BlendLoop Final -> Ground Truth."""
from . import install, util


def _scene_block(instance):
    iid = util.esc(instance["instance_id"])
    images = instance.get("images") or {}
    final = instance.get("final") or {}
    param_errors = (instance.get("param_errors") or {}).get("final") or {}
    param_badge = util.esc(f"3D param error: {util.param_error_summary(param_errors)}")
    cost_badge = util.esc(f"{util.fmt_usd(final.get('est_usd_total'))} per scene")
    mix_badge = util.esc(f"model mix: {util.model_mix_summary(final.get('model_mix'))}")
    return f"""    <article class="wipe-scene" data-scene="{iid}" data-name-start="Start" data-name-final="BlendLoop Final" data-name-goal="Hidden Ground Truth">
      <div class="scene-head">
        <h3>{iid} <span class="family-chip">{util.esc(instance.get("task_family", ""))}</span></h3>
        <p class="scene-desc">{util.esc(instance.get("edit_description", ""))}</p>
      </div>
      <div class="wipe-stage">
        <img class="wipe-layer" data-layer="goal" src="assets/{util.esc(images.get("goal", ""))}" alt="Hidden ground truth render for {iid}">
        <img class="wipe-layer" data-layer="final" src="assets/{util.esc(images.get("final", ""))}" alt="BlendLoop final render for {iid}">
        <img class="wipe-layer" data-layer="start" src="assets/{util.esc(images.get("start", ""))}" alt="Start scene render for {iid}">
        <div class="wipe-divider" aria-hidden="true"><span class="wipe-handle"></span></div>
      </div>
      <div class="wipe-controls">
        <label class="wipe-label" for="wipe-{iid}">Wipe position</label>
        <input id="wipe-{iid}" class="wipe-range" type="range" min="0" max="1000" step="1" value="0" aria-valuetext="Start">
        <div class="wipe-legend"><span>Start</span><span>BlendLoop Final</span><span>Hidden Ground Truth</span></div>
        <output class="wipe-stage-name" for="wipe-{iid}" aria-live="polite">Start</output>
      </div>
      <ul class="badge-row">
        <li class="badge badge-param">{param_badge}</li>
        <li class="badge badge-cost">{cost_badge}</li>
        <li class="badge badge-mix">{mix_badge}</li>
      </ul>
    </article>"""


def render_hero(instances, addon_meta=None):
    options = "".join(
        f'<option value="{util.esc(i["instance_id"])}">{util.esc(i["instance_id"])} &middot; {util.esc(i.get("task_family", ""))}</option>'
        for i in instances
    )
    blocks = "\n".join(_scene_block(instance) for instance in instances)
    install_html = install.render_install(addon_meta)
    return f"""<section id="hero" class="panel active" role="tabpanel" aria-label="Curtain wipe slider">
  <div class="section-head">
    <h2>Start &rarr; BlendLoop Final &rarr; Hidden Ground Truth</h2>
    <p class="lede">Drag the curtain across real BlenderGym scenes. The hidden goal scene is the answer key the loop never saw. Badges show the final 3D parameter error, cost per scene, and the Nexus serving-model mix.</p>
  </div>
  <div class="scene-picker">
    <label for="hero-scene">Scene</label>
    <select id="hero-scene" class="scene-select" data-section="hero">{options}</select>
  </div>
  <div class="wipe-list">
{blocks}
  </div>
{install_html}
</section>"""
