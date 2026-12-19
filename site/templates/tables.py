"""Summary tables: B1-B8 metrics, H1-H4 verdicts, TTFT curve, cost per solved scene."""
import math

from . import util

COLUMNS = (
    ("B1 photometric", "B1_photometric", "num3"),
    ("B1 CLIP", "B1_clip", "num3"),
    ("B2 median ratio", "B2_median_improvement_ratio", "num2"),
    ("B3 success", "B3_success_rate", "pct"),
    ("B5 rounds", "B5_rounds", "int"),
    ("B5 final error", "B5_final_param_error", "num2"),
    ("B6 held-out photo", "B6_heldout_photometric", "num3"),
    ("B6 silhouette IoU", "B6_silhouette_iou", "num2"),
    ("B7 $/solved", "B7_usd_per_solved_scene", "usd"),
    ("B7 cache %", "B7_cache_hit_pct", "num1"),
    ("B7 invalid JSON", "B7_invalid_json_rate", "num2"),
    ("B7 rounds median", "B7_rounds_median", "int"),
)
TTFT_W = 640
TTFT_H = 200
TTFT_PAD_L = 52
TTFT_PAD_R = 18
TTFT_PAD_T = 18
TTFT_PAD_B = 32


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
      <caption>B1-B8 metrics by system. B4 ablation: S1 (AI verifier) vs S2a (deterministic VLM-only) vs S2b (deterministic + micro-polish) on identical instances and budget. Lower is better for error and cost; higher is better for CLIP, IoU, and success.</caption>
      <thead><tr><th scope="col">System</th>{head}</tr></thead>
      <tbody>{"".join(rows)}</tbody>
    </table>
  </div>"""


def _model_mix(summary):
    items = []
    for sys_id, system in summary.get("systems", {}).items():
        mix = (system.get("metrics") or {}).get("B7_model_mix")
        if mix:
            items.append(f'<li><strong>{util.esc(sys_id)}</strong>: {util.esc(util.model_mix_summary(mix))}</li>')
    if not items:
        return ""
    return f'  <div class="model-mix-block"><h3>Nexus model mix (<code>response.model</code>)</h3><ul>{"".join(items)}</ul></div>'


def _hypotheses(summary):
    cards = []
    for hyp_id, hyp in summary.get("hypotheses", {}).items():
        verdict = str(hyp.get("verdict", "inconclusive")).lower()
        cards.append(
            f'    <article class="hypothesis-card" data-verdict="{util.esc(verdict)}">'
            f'<header><h3>{util.esc(hyp_id)}</h3><span class="verdict verdict-{util.esc(verdict)}">{util.esc(verdict.upper())}</span></header>'
            f'<p class="hyp-statement">{util.esc(hyp.get("statement", ""))}</p>'
            f'<p class="hyp-detail">{util.esc(hyp.get("detail", ""))}</p></article>'
        )
    return "\n".join(cards)


def _ttft_svg(curve):
    if not curve:
        return '<p class="empty">No TTFT curve in this results directory yet.</p>'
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
    dots = "".join(f'<circle cx="{x}" cy="{y}" r="3.5" fill="#5eead4"/>' for x, y, _ in coords)
    labels = "".join(
        f'<text x="{x}" y="{(y + 16) if (y - TTFT_PAD_T) < 24 else (y - 10)}" text-anchor="middle">'
        f'{point["ttft_ms_mean"]:.0f}</text>'
        for x, y, point in coords
    )
    axis = (
        f'<line x1="{TTFT_PAD_L}" y1="{TTFT_H - TTFT_PAD_B}" x2="{TTFT_W - TTFT_PAD_R}" y2="{TTFT_H - TTFT_PAD_B}" stroke="#1f2a40" stroke-width="1"/>'
        f'<text x="{TTFT_PAD_L - 8}" y="{TTFT_PAD_T + 4}" text-anchor="end">{max_y:.0f} ms</text>'
        f'<text x="{TTFT_PAD_L - 8}" y="{TTFT_H - TTFT_PAD_B + 4}" text-anchor="end">0</text>'
        f'<text x="{TTFT_PAD_L}" y="{TTFT_H - 8}">Round 0</text>'
        f'<text x="{TTFT_W - TTFT_PAD_R}" y="{TTFT_H - 8}" text-anchor="end">Round {max_x}</text>'
    )
    return (
        f'<svg class="ttft-curve" viewBox="0 0 {TTFT_W} {TTFT_H}" role="img" '
        f'aria-label="Mean time to first token by round under the cached prompt prefix">'
        f'{axis}<polyline points="{poly}" fill="none" stroke="#5eead4" stroke-width="2.5" stroke-linejoin="round"/>'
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
      <caption>Cost per solved scene (B7)</caption>
      <thead><tr><th scope="col">System</th><th scope="col">USD per solved scene</th></tr></thead>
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
    <h3>B8 - External context (not re-run)</h3>
    <p>{util.esc(context.get("note", ""))}</p>
    <ul>{rows}</ul>
  </div>"""


def render_tables(summary):
    return f"""<section id="results" class="panel" role="tabpanel" aria-label="Summary and ablation tables">
  <div class="section-head">
    <h2>Summary &amp; Ablation Tables</h2>
    <p class="lede">Run <code>{util.esc(summary.get("run_id", ""))}</code> over {util.esc(summary.get("n_instances", 0))} instances. Every number is reported, pass or fail.</p>
  </div>
  <h3>B1-B8 metrics</h3>
{_metrics_table(summary)}
{_model_mix(summary)}
  <h3>H1-H4 pre-registered hypotheses</h3>
  <div class="hypothesis-grid">
{_hypotheses(summary)}
  </div>
  <div class="curve-row">
    <div class="ttft-block">
      <h3>Prompt-caching TTFT curve</h3>
      {_ttft_svg(summary.get("ttft_curve", []))}
      <p class="caption">Mean time to first token per round; the static prefix is cached after round 0.</p>
    </div>
    <div class="cost-block">
      <h3>Cost per solved scene</h3>
{_cost_table(summary)}
    </div>
  </div>
{_context_b8(summary)}
</section>"""
