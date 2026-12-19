"""Photo-to-Scene qualitative gallery tab (simple cards + rich voxel showcase)."""
from . import scrub, util

SHIFT_ORDER = ("position_error_m", "energy_rel_pct", "color_rgb_distance", "rotation_error_deg")


def _fmt_shift(key, start_value, final_value):
    if key == "energy_rel_pct":
        return f"{util.fmt_num(start_value)}% -> {util.fmt_num(final_value)}%"
    if key == "color_rgb_distance":
        return f"{util.fmt_num(start_value, 3)} -> {util.fmt_num(final_value, 3)}"
    text = f"{util.fmt_num(start_value, 3)} -> {util.fmt_num(final_value, 3)}"
    unit = util.ERROR_UNITS.get(key, "")
    return f"{text} {unit}".strip()


def _simple_card(entry):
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


def _badges(entry):
    badges = []
    ratio = entry.get("improvement_ratio")
    if ratio is not None:
        outcome = "success" if entry.get("success") else "miss"
        badges.append(f"improvement ratio {util.fmt_num(ratio)} ({outcome})")
    if entry.get("rounds") is not None:
        badges.append(f"{entry.get('rounds')} rounds")
    if entry.get("est_usd") is not None:
        badges.append(f"{util.fmt_usd(entry.get('est_usd'))} total")
    if entry.get("cache_hit_pct") is not None:
        badges.append(f"{entry.get('cache_hit_pct'):.1f}% cache (last round)")
    if entry.get("model"):
        badges.append(f"served {entry.get('model')}")
    errors = entry.get("param_errors") or {}
    start_err = errors.get("start") or {}
    final_err = errors.get("final") or {}
    for key in SHIFT_ORDER:
        if key in start_err and key in final_err:
            badges.append(f"{util.ERROR_LABELS[key]} {_fmt_shift(key, start_err[key], final_err[key])}")
    if entry.get("wall_clock_s") is not None:
        badges.append(f"{util.fmt_num(entry.get('wall_clock_s'), 1)} s wall clock")
    return "".join(f'<li class="badge">{util.esc(text)}</li>' for text in badges)


def _showcase_card(entry):
    iid = util.esc(entry.get("instance_id", "voxel_diorama"))
    title = util.esc(entry.get("title", ""))
    start_image = util.esc(entry.get("start_image", ""))
    reference = util.esc(entry.get("reference_image", ""))
    final = util.esc(entry.get("final_render", ""))
    caveats = entry.get("caveats") or []
    caveat_html = ""
    if caveats:
        items = "".join(f"<li>{util.esc(caveat)}</li>" for caveat in caveats)
        caveat_html = f'<ul class="caveat-list">{items}</ul>'
    rounds_html = ""
    if entry.get("rounds_data"):
        rounds_html = (
            f'<div class="scrub-scene photo-rounds" data-scene="{iid}">'
            f'{scrub.render_rounds(entry.get("instance_id", "voxel_diorama"), entry["rounds_data"])}</div>'
        )
    return f"""    <article class="photo-card photo-showcase" data-scene="{iid}">
      <div class="scene-head">
        <h3>{title} <span class="family-chip">demo</span></h3>
        <p class="scene-desc">{util.esc(entry.get("edit_description", ""))}</p>
      </div>
      <div class="wipe-scene photo-wipe" data-name-start="Start" data-name-final="Reference" data-name-goal="BlendLoop Final">
        <div class="wipe-stage">
          <img class="wipe-layer" data-layer="goal" src="assets/{final}" alt="BlendLoop final render for {title}">
          <img class="wipe-layer" data-layer="final" src="assets/{reference}" alt="Hidden reference render for {title}">
          <img class="wipe-layer" data-layer="start" src="assets/{start_image}" alt="Start scene render for {title}">
          <div class="wipe-divider" aria-hidden="true"><span class="wipe-handle"></span></div>
        </div>
        <div class="wipe-controls">
          <label class="wipe-label" for="wipe-{iid}">Curtain wipe position</label>
          <input id="wipe-{iid}" class="wipe-range" type="range" min="0" max="1000" step="1" value="0" aria-valuetext="Start">
          <div class="wipe-legend"><span>Start</span><span>Reference</span><span>BlendLoop Final</span></div>
          <output class="wipe-stage-name" for="wipe-{iid}" aria-live="polite">Start</output>
        </div>
      </div>
      <ul class="badge-row demo-badges">{_badges(entry)}</ul>
      <p class="photo-note">{util.esc(entry.get("note", ""))}</p>
      {caveat_html}
      {rounds_html}
    </article>"""


def render_photo(summary):
    entries = summary.get("photo_to_scene") or []
    if entries:
        cards = []
        for entry in entries:
            if entry.get("rounds_data") or entry.get("start_image"):
                cards.append(_showcase_card(entry))
            else:
                cards.append(_simple_card(entry))
        content = "\n".join(cards)
    else:
        content = '<p class="empty">No photo-to-scene demos recorded in this run yet.</p>'
    return f"""<section id="photo" class="panel" role="tabpanel" aria-label="Photo-to-Scene gallery">
  <div class="section-head">
    <h2>Photo-to-Scene</h2>
    <p class="lede">Qualitative showcase: a reference photo or concept still on the left, the BlendLoop final render on the right. Not part of the quantitative benchmark &mdash; examples of the live add-on matching real-world lighting and placement.</p>
  </div>
  <div class="photo-list">
{content}
  </div>
</section>"""
