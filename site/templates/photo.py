"""Photo-to-Scene qualitative gallery tab."""
from . import util


def _card(entry):
    title = util.esc(entry.get("title", ""))
    reference = util.esc(entry.get("reference_image", ""))
    final = util.esc(entry.get("final_render", ""))
    pills = (
        f'<li class="pill"><span class="pill-key">served model</span><span class="pill-val">{util.esc(entry.get("model", ""))}</span></li>'
        f'<li class="pill"><span class="pill-key">rounds</span><span class="pill-val">{util.esc(entry.get("rounds", 0))}</span></li>'
        f'<li class="pill"><span class="pill-key">est cost</span><span class="pill-val">{util.esc(util.fmt_usd(entry.get("est_usd")))}</span></li>'
    )
    return f"""    <article class="photo-card">
      <h3>{title}</h3>
      <div class="photo-pair">
        <figure>
          <img src="assets/{reference}" alt="Reference image for {title}">
          <figcaption>Reference image (photo or concept art)</figcaption>
        </figure>
        <figure>
          <img src="assets/{final}" alt="BlendLoop final render for {title}">
          <figcaption>BlendLoop final render</figcaption>
        </figure>
      </div>
      <p class="photo-note">{util.esc(entry.get("note", ""))}</p>
      <ul class="telemetry-pills">{pills}</ul>
    </article>"""


def render_photo(summary):
    entries = summary.get("photo_to_scene") or []
    if entries:
        content = "\n".join(_card(entry) for entry in entries)
    else:
        content = '<p class="empty">No photo-to-scene demos recorded in this run yet.</p>'
    return f"""<section id="photo" class="panel" role="tabpanel" aria-label="Photo-to-Scene gallery">
  <div class="section-head">
    <h2>Photo-to-Scene</h2>
    <p class="lede">Qualitative showcase: a reference photo or concept still on the left, the BlendLoop final render on the right. Not part of the quantitative benchmark &mdash; one example of the live add-on matching real-world lighting and placement.</p>
  </div>
  <div class="photo-list">
{content}
  </div>
</section>"""
