"""Speed race page: standard vs ultra-fast model on the same 60-second budget."""
import math

from . import layout, util

SVG_W = 640
SVG_H = 240
PAD_L = 54
PAD_R = 18
PAD_T = 38
PAD_B = 38
PLOT_W = SVG_W - PAD_L - PAD_R
PLOT_H = SVG_H - PAD_T - PAD_B
SYSTEM_ORDER = ("S3", "S4")
COLORS = {"S3": "#64748B", "S4": "#08294A"}
TITLES = {"S3": "S3: standard speed", "S4": "S4: ultra-fast"}
GRID_STROKE = "#E4DDC8"


def _scaled(series, max_t, max_err):
    """Map (t, err) pairs to [t, err, x, y, round_idx] for the SVG and JS."""
    points = []
    for idx, pair in enumerate(series):
        t, err = pair[0], pair[1]
        x = PAD_L + PLOT_W * (t / max_t if max_t else 0.0)
        y = PAD_T + PLOT_H * (1.0 - min(err, max_err) / max_err if max_err else 0.0)
        points.append([round(t, 2), round(err, 4), round(x, 1), round(y, 1), idx])
    return points


def _svg_grid(budget, max_err):
    parts = []
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = round(PAD_T + PLOT_H * (1.0 - frac), 1)
        value = max_err * frac
        parts.append(
            f'<line x1="{PAD_L}" y1="{y}" x2="{SVG_W - PAD_R}" y2="{y}" stroke="{GRID_STROKE}" stroke-width="1"/>'
            f'<text x="{PAD_L - 8}" y="{y + 4}" text-anchor="end">{value:.2f}</text>'
        )
    for frac in (0.0, 0.5, 1.0):
        x = round(PAD_L + PLOT_W * frac, 1)
        parts.append(
            f'<line x1="{x}" y1="{PAD_T}" x2="{x}" y2="{SVG_H - PAD_B}" stroke="{GRID_STROKE}" stroke-width="1"/>'
            f'<text x="{x}" y="{SVG_H - PAD_B + 16}" text-anchor="middle">{budget * frac:.0f} s</text>'
        )
    return "".join(parts)


def _svg_curves(scaled):
    parts = []
    for sys_id, points in scaled.items():
        color = COLORS[sys_id]
        poly = " ".join(f"{p[2]},{p[3]}" for p in points)
        parts.append(
            f'<polyline class="race-line" data-system="{sys_id}" points="{poly}" fill="none" '
            f'stroke="{color}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
        )
        for p in points:
            parts.append(f'<circle class="race-point" data-system="{sys_id}" cx="{p[2]}" cy="{p[3]}" r="2.5" fill="{color}"/>')
        first = points[0]
        parts.append(
            f'<circle class="race-marker" data-system="{sys_id}" cx="{first[2]}" cy="{first[3]}" '
            f'r="6" fill="{color}" stroke="#FFFFFF" stroke-width="2"/>'
        )
    return "".join(parts)


def _side_card(sys_id, system, points):
    first, last = points[0], points[-1]
    return f"""      <div class="race-side" data-system="{sys_id}">
        <div class="race-side-head"><span class="race-dot" style="background:{COLORS[sys_id]}"></span><strong>{TITLES[sys_id]}</strong></div>
        <p class="race-model">{util.esc(system.get("model", ""))}</p>
        <p class="race-live" data-live="{sys_id}" aria-live="polite">time 0.0 s &middot; round 0 &middot; error {first[1]:.3f}</p>
        <p class="race-total">{util.esc(system.get("rounds", len(points) - 1))} rounds finished &middot; final error {last[1]:.2f}</p>
      </div>"""


def _board(instance):
    iid = util.esc(instance["instance_id"])
    race = instance["race"]
    try:
        budget = float(race.get("budget_s", 60))
    except (TypeError, ValueError):
        budget = 60.0
    budget_label = f"{budget:g}"
    systems = {sys_id: race[sys_id] for sys_id in SYSTEM_ORDER if sys_id in race}
    max_err_raw = max(err for system in systems.values() for _, err in system["series"])
    max_err = max(0.1, math.ceil(max_err_raw * 10) / 10.0)
    scaled = {sys_id: _scaled(system["series"], budget, max_err) for sys_id, system in systems.items()}
    payload = {"budget": budget, "systems": scaled}
    sides = "\n".join(_side_card(sys_id, systems[sys_id], scaled[sys_id]) for sys_id in scaled)
    return f"""    <article class="race-board" data-scene="{iid}" data-series="{util.data_json(payload)}">
      <div class="scene-head">
        <h3>{iid} <span class="family-chip">{util.esc(instance.get("task_family", ""))}</span></h3>
        <p class="scene-desc">{util.esc(instance.get("edit_description", ""))}</p>
      </div>
      <div class="race-controls">
        <button class="race-play" type="button">Play the {budget_label} s race</button>
        <label class="race-label" for="race-range-{iid}">Timeline</label>
        <input id="race-range-{iid}" class="race-range" type="range" min="0" max="{int(budget * 10)}" step="1" value="0">
        <output class="race-clock" aria-live="polite">0.0 s</output>
      </div>
      <div class="race-split">
{sides}
      </div>
      <figure class="race-figure">
        <svg class="race-curve" viewBox="0 0 {SVG_W} {SVG_H}" role="img" aria-label="3D error over time for the standard and ultra-fast models">
          <text x="{PAD_L}" y="{PAD_T - 14}" class="axis-title">3D error (lower is better)</text>
          {_svg_grid(budget, max_err)}
          {_svg_curves(scaled)}
        </svg>
        <figcaption>Both systems share one {budget_label} s timer and one timeline. The error is the average distance between the scene's object and light settings and the hidden goal.</figcaption>
      </figure>
    </article>"""


def render_race(instances):
    boards = [instance for instance in instances if instance.get("race")]
    if not boards:
        content = '<p class="empty">No speed-race instances in this results directory yet.</p>'
    else:
        content = "\n".join(_board(instance) for instance in boards)
    explain = layout.explain_box(
        "Two versions of the same open model run on the same task with the same 60-second budget. S3 uses the standard-speed model and S4 uses the ultra-fast one. "
        "Press play to watch the 3D error drop as each round finishes. Lower error means the scene is closer to the hidden goal.",
        "Speed is measured on the same tasks and the same timer, not guessed. Ultra-fast finished in about 35 seconds instead of 63 with about the same number of rounds (4.0 vs 3.5). "
        "It did not solve more tasks (14 of 30 vs 15 of 30), and the loop stopped early when it found nothing better, leaving about 25 seconds unused. "
        "That unused time is why we built the fast-lane experiment; the Results page reports what it cost and where it failed.",
    )
    return f"""<div class="page-head">
  <h1>Standard vs ultra-fast: the same 60-second race</h1>
  <p class="lede">S3 runs the standard model and S4 runs the ultra-fast model. Watch 3D error fall over time.</p>
</div>
{explain}
  <div class="race-list">
{content}
  </div>"""
