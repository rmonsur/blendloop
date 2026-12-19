"""Honest misses gallery: worst failures with diagnostic tags and root causes."""
from . import util


def _card(miss):
    iid = util.esc(miss.get("instance_id", ""))
    images = miss.get("images") or {}
    ratio = miss.get("improvement_ratio")
    ratio_text = util.esc(f"improvement ratio {util.fmt_num(ratio)} - worse than the start scene" if ratio is not None else "improvement ratio n/a")
    figures = (
        ("start", "Start render"),
        ("final", "BlendLoop final render"),
        ("goal", "Hidden ground truth render"),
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
    return f"""<section id="misses" class="panel" role="tabpanel" aria-label="Honest misses gallery">
  <div class="section-head">
    <h2>Honest Misses</h2>
    <p class="lede">Worst failures first, each with a diagnostic tag and a one-sentence root cause. Published alongside every win.</p>
  </div>
  <div class="misses-gallery">
{content}
  </div>
</section>"""
