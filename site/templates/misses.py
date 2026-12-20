"""Honest misses page: the worst failures with a plain cause for each one."""
from . import layout, util


def _card(miss):
    iid = util.esc(miss.get("instance_id", ""))
    images = miss.get("images") or {}
    ratio = miss.get("improvement_ratio")
    ratio_text = util.esc(f"Improvement ratio {util.fmt_num(ratio)}: worse than the start scene" if ratio is not None else "Improvement ratio not available")
    figures = (
        ("start", "Start scene"),
        ("final", "BlendLoop final"),
        ("goal", "Goal (hidden)"),
    )
    triptych = "".join(
        f'<figure><img src="assets/{util.esc(images.get(key, ""))}" alt="{label} for {iid}">'
        f'<figcaption>{label}</figcaption></figure>'
        for key, label in figures
    )
    return f"""    <article class="miss-card" data-tag="{util.esc(miss.get("tag", ""))}">
      <header>
        <h3>{iid}</h3>
        <span class="family-chip">{util.esc(miss.get("task_family", ""))}</span>
        <span class="tag-chip">{util.esc(miss.get("tag", ""))}</span>
      </header>
      <div class="miss-triptych">{triptych}</div>
      <p class="root-cause">{util.esc(miss.get("root_cause", ""))}</p>
      <p class="miss-stat">{ratio_text}</p>
    </article>"""


def render_misses(summary):
    misses = summary.get("misses", [])
    if misses:
        content = "\n".join(_card(miss) for miss in misses)
    else:
        content = '<p class="empty">No misses recorded in this run.</p>'
    explain = layout.explain_box(
        "These are the five worst results from the 30-task run. Each card shows the start scene, BlendLoop's final scene, and the hidden goal, plus a short reason it failed. "
        "An improvement ratio above 1 means the final scene is farther from the goal than doing nothing.",
        "Most benchmark pages show only wins. Publishing the failures makes the 13-of-30 result checkable and shows the real limits. "
        "A single camera can make a wrong 3D position look right, and the model sometimes sends invalid JSON. "
        "When we fixed the loop, it helped the voxel demo (1 of 5 to 3 of 5) but not these placement tasks (5 of 15 to 4 of 15), and we report that too.",
    )
    return f"""<div class="page-head">
  <h1>Where BlendLoop failed</h1>
  <p class="lede">The worst failures first, each with the cause written out in plain words.</p>
</div>
{explain}
  <div class="misses-gallery">
{content}
  </div>"""
