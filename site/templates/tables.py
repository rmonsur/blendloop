"""Results page: metrics, plain glossary, hypotheses, charts, and post-freeze checks."""
import math

from . import layout, post_freeze, util

COLUMNS = (
    ("B1 photometric", "B1_photometric", "num3"),
    ("B1 CLIP", "B1_clip", "num3"),
    ("B2 median ratio", "B2_median_improvement_ratio", "num2"),
    ("B3 improved", "B3_success_rate", "pct"),
    ("B5 rounds", "B5_rounds", "int"),
    ("B5 final error", "B5_final_param_error", "num2"),
    ("B6 held-out photo", "B6_heldout_photometric", "num3"),
    ("B6 silhouette IoU", "B6_silhouette_iou", "num2"),
    ("B7 cost per improved task", "B7_usd_per_solved_scene", "usd"),
    ("B7 cache %", "B7_cache_hit_pct", "num1"),
    ("B7 invalid JSON", "B7_invalid_json_rate", "num2"),
    ("B7 rounds median", "B7_rounds_median", "int"),
)
GLOSSARY = (
    ("Success (B3)", "Share of tasks where the final scene is closer to the hidden goal than the start scene. A ratio below 1 means it improved."),
    ("Median ratio (B2)", "Final error divided by start error. Lower is better; 1.0 means no change."),
    ("B1 photometric and CLIP", "Official BlenderGym image scores from its evaluation script. Lower photometric is better; higher CLIP is better."),
    ("B5", "Speed race: rounds finished and final 3D error within 60 seconds."),
    ("B6", "Held-out view: how close the final scene looks from a camera the loop never saw."),
    ("B7", "Cost, prompt cache hit rate, invalid JSON rate, and median rounds."),
    ("B8", "Published leaderboard numbers for context only. They were not re-run here."),
)
HYPOTHESIS_TITLES = {
    "H1": "Does our pixel checker beat BlenderGym's AI judge on median ratio?",
    "H2": "Is the ultra-fast model faster on the same 60-second budget?",
    "H3": "Does the polishing step lower 3D error compared with no polish?",
    "H4": "Does BlendLoop improve at least 65% of tasks?",
}
TTFT_W = 640
TTFT_H = 200
TTFT_PAD_L = 52
TTFT_PAD_R = 18
TTFT_PAD_T = 18
TTFT_PAD_B = 32
CHART_LINE = "#08294A"
CHART_DOT = "#08294A"
CHART_GRID = "#E4DDC8"


def _cell(value, kind):
    if value is None:
        return "-"
    if kind == "pct":
        return util.fmt_pct(value)
    if kind == "usd":
        return util.fmt_usd(value)
    if kind == "int":
        return util.fmt_int(value)
    if kind == "num1":
        return util.fmt_num(value, 1)
    if kind == "num3":
        return util.fmt_num(value, 3)
    return util.fmt_num(value, 2)


def _metrics_table(summary):
    systems = summary.get("systems", {})
    head = "".join(f'<th scope="col">{util.esc(label)}</th>' for label, _, _ in COLUMNS)
    rows = []
    for sys_id, system in systems.items():
        metrics = system.get("metrics", {})
        cells = "".join(
            f'<td class="num">{util.esc(_cell(metrics.get(key), kind))}</td>'
            for _, key, kind in COLUMNS
        )
        rows.append(
            f'<tr><th scope="row">{util.esc(sys_id)} <span class="sys-label">{util.esc(system.get("label", ""))}</span></th>{cells}</tr>'
        )
    return f"""  <div class="table-scroll">
    <table class="metrics-table">
      <caption>B1 to B8 metrics by system. S1 is BlenderGym's AI judge; S2a and S2b use the deterministic pixel score, and S2b adds a cheap polishing step. Lower is better for error and cost; higher is better for CLIP, IoU, and improved-task share.</caption>
      <thead><tr><th scope="col">System</th>{head}</tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </div>"""


def _glossary():
    items = "".join(f"<div><dt>{util.esc(term)}</dt><dd>{util.esc(text)}</dd></div>" for term, text in GLOSSARY)
    return f'  <dl class="glossary">{items}</dl>'


def _model_mix(summary):
    items = []
    for sys_id, system in summary.get("systems", {}).items():
        mix = (system.get("metrics") or {}).get("B7_model_mix")
        if mix:
            items.append(f'<li><strong>{util.esc(sys_id)}</strong>: {util.esc(util.model_mix_summary(mix))}</li>')
    if not items:
        return ""
    return f'  <div class="model-mix-block"><h3>Which model actually answered</h3><p class="caption">Read from the response.model field on every call.</p><ul>{"".join(items)}</ul></div>'


def _hypotheses(summary):
    cards = []
    for hyp_id, hyp in summary.get("hypotheses", {}).items():
        verdict = str(hyp.get("verdict", "inconclusive")).lower()
        title = HYPOTHESIS_TITLES.get(hyp_id, hyp.get("statement", ""))
        cards.append(
            f'    <article class="hypothesis-card" data-verdict="{util.esc(verdict)}">'
            f'<header><h3>{util.esc(hyp_id)}: {util.esc(title)}</h3><span class="verdict verdict-{util.esc(verdict)}">{util.esc(verdict.upper())}</span></header>'
            f'<p class="hyp-detail">{util.esc(hyp.get("detail", ""))}</p></article>'
        )
    return "\n".join(cards)


def _ttft_svg(curve):
    if not curve:
        return '<p class="empty">No prompt-cache curve in this results directory yet.</p>'
    max_x = max(point["round_idx"] for point in curve) or 1
    max_y = max(point["ttft_ms_mean"] for point in curve) or 1
    max_y = math.ceil(max_y / 100.0) * 100.0
    plot_w = TTFT_W - TTFT_PAD_L - TTFT_PAD_R
    plot_h = TTFT_H - TTFT_PAD_T - TTFT_PAD_B
    coords = []
    for point in curve:
        x = TTFT_PAD_L + plot_w * point["round_idx"] / max_x
        y = TTFT_PAD_T + plot_h * (1.0 - point["ttft_ms_mean"] / max_y)
        coords.append((round(x, 1), round(y, 1), point))
    poly = " ".join(f"{x},{y}" for x, y, _ in coords)
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="3.5" fill="{CHART_DOT}"/>' for x, y, _ in coords)
    labels = "".join(
        f'<text x="{x}" y="{(y + 16) if (y - TTFT_PAD_T) < 24 else (y - 10)}" text-anchor="middle">'
        f'{point["ttft_ms_mean"]:.0f}</text>'
        for x, y, point in coords
    )
    axis = (
        f'<line x1="{TTFT_PAD_L}" y1="{TTFT_H - TTFT_PAD_B}" x2="{TTFT_W - TTFT_PAD_R}" y2="{TTFT_H - TTFT_PAD_B}" stroke="{CHART_GRID}" stroke-width="1"/>'
        f'<text x="{TTFT_PAD_L - 8}" y="{TTFT_PAD_T + 4}" text-anchor="end">{max_y:.0f} ms</text>'
        f'<text x="{TTFT_PAD_L - 8}" y="{TTFT_H - TTFT_PAD_B + 4}" text-anchor="end">0</text>'
        f'<text x="{TTFT_PAD_L}" y="{TTFT_H - 8}">Round 0</text>'
        f'<text x="{TTFT_W - TTFT_PAD_R}" y="{TTFT_H - 8}" text-anchor="end">Round {max_x}</text>'
    )
    return (
        f'<svg class="ttft-curve" viewBox="0 0 {TTFT_W} {TTFT_H}" role="img" '
        f'aria-label="Mean wait for the first token by round, with the cached prompt prefix">'
        f'{axis}<polyline points="{poly}" fill="none" stroke="{CHART_LINE}" stroke-width="2.5" stroke-linejoin="round"/>'
        f'{dots}{labels}</svg>'
    )


def _cost_table(summary):
    rows = "".join(
        f'<tr><th scope="row">{util.esc(row.get("system", ""))}</th>'
        f'<td class="num">{util.esc(util.fmt_usd(row.get("usd_per_solved_scene")))}</td></tr>'
        for row in summary.get("cost_per_solved", [])
    )
    if not rows:
        return ""
    return f"""  <div class="table-scroll cost-wrap">
    <table class="cost-table">
      <caption>Cost per improved task (B7)</caption>
      <thead><tr><th scope="col">System</th><th scope="col">USD per improved task</th></tr></thead>
      <tbody>{rows}</tbody>
    </table>
  </div>"""


def _context_b8(summary):
    context = summary.get("context_b8")
    if not context:
        return ""
    rows = "".join(
        f'<li><span>{util.esc(row.get("name", ""))}</span><span class="b8-score">{util.esc(row.get("score", ""))}</span></li>'
        for row in context.get("rows", [])
    )
    return f"""  <div class="context-block">
    <h3>B8: external context, not re-run</h3>
    <p>{util.esc(context.get("note", ""))}</p>
    <ul>{rows}</ul>
  </div>"""


def render_tables(summary):
    explain = layout.explain_box(
        "Every system ran on the same 30 BlenderGym tasks, chosen before any run. S0 is the start scene (do nothing). S1 is BlenderGym's own AI judge. "
        "S2a and S2b use our deterministic pixel score; S2b adds a cheap polishing step. S3 and S4 are the speed race. A task counts as improved when the final scene is closer to the goal than the start scene (ratio below 1).",
        "The tasks, rules, and success measure were fixed before running. Every number is reported, including failed hypotheses (H1, H3, and H4 failed) and misses. "
        "On these 30 tasks, S2b improved 13 tasks for $0.97 total ($0.074 per improved task). BlenderGym's AI judge improved 14 tasks for $5.40 ($0.386 per improved task). "
        "That is close to the AI judge's success rate for about one fifth of the cost. The post-freeze tables below show what happened when we changed the loop and tried a faster request pattern, including where they did worse.",
    )
    return f"""<div class="page-head">
  <h1>The scoreboard</h1>
  <p class="lede">30 pre-registered BlenderGym tasks, every system, and every failure kept in the table.</p>
</div>
{explain}
  <h2>B1 to B8 metrics</h2>
{_metrics_table(summary)}
{_glossary()}
{_model_mix(summary)}
{post_freeze.render_post_freeze_placement(summary)}
{post_freeze.render_post_freeze_race(summary)}
  <h2>Pre-registered hypotheses</h2>
  <div class="hypothesis-grid">
{_hypotheses(summary)}
  </div>
  <div class="curve-row">
    <div class="ttft-block">
      <h2>Wait time by round</h2>
      {_ttft_svg(summary.get("ttft_curve", []))}
      <p class="caption">Mean time to the first token on each round. The fixed start of the prompt is cached after round 0, so later rounds wait less.</p>
    </div>
    <div class="cost-block">
      <h2>Cost per improved task</h2>
{_cost_table(summary)}
    </div>
  </div>
{_context_b8(summary)}"""
