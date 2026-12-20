"""Post-freeze checks: S2b vs S2b-v2 placement, and the S3-v2 / S4-v2 fast-lane race."""
from . import util


def _stop_summary(counts):
    if not counts:
        return "-"
    return ", ".join(f"{reason} {count}" for reason, count in sorted(counts.items()))


def render_post_freeze_placement(summary):
    block = summary.get("post_freeze_placement")
    if not block:
        return ""
    base = block.get("baseline", "S2b")
    cand = block.get("candidate", "S2b-v2")
    label = block.get("label", "post-freeze")
    n_paired = int(block.get("n_paired", 0))
    median = block.get("median_ratio") or {}
    success = block.get("success") or {}
    stops = block.get("stop_reasons") or {}
    instance_rows = []
    for item in block.get("instances", []):
        ratio = item.get("ratio") or {}
        ok = item.get("success") or {}
        stop = item.get("stop_reason") or {}
        instance_rows.append(
            f'<tr><th scope="row">{util.esc(item.get("instance_id", ""))}</th>'
            f'<td class="num">{util.esc(util.fmt_num(ratio.get(base), 3))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(ratio.get(cand), 3))}</td>'
            f'<td>{util.esc(item.get("outcome", ""))}</td>'
            f'<td>{util.esc(util.fmt_num(ok.get(base)))} &rarr; {util.esc(util.fmt_num(ok.get(cand)))}</td>'
            f'<td>{util.esc(stop.get(base) or "-")} &rarr; {util.esc(stop.get(cand) or "-")}</td></tr>'
        )
    summary_row = (
        f'<tr><th scope="row">{util.esc(label)} placement</th>'
        f'<td class="num">{n_paired}</td>'
        f'<td class="num">{int(block.get("improved", 0))} / {int(block.get("unchanged", 0))} / {int(block.get("worse", 0))}</td>'
        f'<td class="num">{util.esc(util.fmt_num(median.get(base), 3))} &rarr; {util.esc(util.fmt_num(median.get(cand), 3))}</td>'
        f'<td class="num">{int(success.get(base, 0))}/{n_paired} &rarr; {int(success.get(cand, 0))}/{n_paired}</td>'
        f'<td>{util.esc(_stop_summary(stops.get(base)))}</td>'
        f'<td>{util.esc(_stop_summary(stops.get(cand)))}</td></tr>'
    )
    return f"""  <h3>Post-freeze check: {util.esc(base)} vs {util.esc(cand)} (placement tasks only)</h3>
  <p class="section-note">After the main benchmark was frozen, we changed how the loop talks to the model and re-ran the 15 placement tasks. These rows are separate from the headline numbers above.</p>
  <div class="table-scroll">
    <table class="post-freeze-table">
      <caption>{util.esc(label)} S2b vs S2b-v2 on the {n_paired} pre-registered placement tasks (same goals, pixel score, model, and 60 s budget). Lower ratio is better. Every task is listed, including misses.</caption>
      <thead><tr><th scope="col">Check</th><th scope="col">Tasks</th><th scope="col">Improved / unchanged / worse</th><th scope="col">Median ratio {util.esc(base)} &rarr; {util.esc(cand)}</th><th scope="col">Improved tasks {util.esc(base)} &rarr; {util.esc(cand)}</th><th scope="col">Why runs stopped ({util.esc(base)})</th><th scope="col">Why runs stopped ({util.esc(cand)})</th></tr></thead>
      <tbody>{summary_row}</tbody>
    </table>
  </div>
  <div class="table-scroll">
    <table class="post-freeze-instances-table">
      <caption>{util.esc(label)} per-task placement results</caption>
      <thead><tr><th scope="col">Task</th><th scope="col">{util.esc(base)} ratio</th><th scope="col">{util.esc(cand)} ratio</th><th scope="col">Outcome</th><th scope="col">Improved {util.esc(base)} &rarr; {util.esc(cand)}</th><th scope="col">Stop reason {util.esc(base)} &rarr; {util.esc(cand)}</th></tr></thead>
      <tbody>{"".join(instance_rows)}</tbody>
    </table>
  </div>"""


def render_post_freeze_race(summary):
    block = summary.get("post_freeze_race")
    if not block:
        return ""
    systems = block.get("systems") or []
    if len(systems) < 2:
        return ""
    base_id, cand_id = systems[0], systems[1]
    metrics = block.get("metrics") or {}
    label = block.get("label", "post-freeze")
    hypothesis = block.get("hypothesis") or {}
    system_rows = []
    for sys_id in systems:
        m = metrics.get(sys_id) or {}
        system_rows.append(
            f'<tr><th scope="row">{util.esc(sys_id)}</th>'
            f'<td class="num">{util.esc(util.fmt_int(m.get("n")))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(m.get("median_rounds"), 1))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(m.get("median_final_param_error"), 3))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(m.get("median_improvement_ratio"), 3))}</td>'
            f'<td class="num">{int(m.get("success") or 0)}/{int(m.get("n") or 0)}</td>'
            f'<td class="num">{util.esc(util.fmt_pct(m.get("invalid_json_rate")))}</td>'
            f'<td class="num">{util.esc(util.fmt_usd(m.get("cost_usd_total")))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(m.get("median_wall_time_s"), 1))} s</td></tr>'
        )
    instance_rows = []
    for item in block.get("instances", []):
        base = item.get(base_id) or {}
        cand = item.get(cand_id) or {}

        def summary_cell(data):
            ok = "yes" if data.get("success") else "no"
            return (
                f'{util.esc(util.fmt_num(data.get("rounds"), 0))} rounds / '
                f'{util.esc(util.fmt_num(data.get("final_param_error"), 2))} error / '
                f'{util.esc(util.fmt_num(data.get("improvement_ratio"), 3))} ratio ({ok})'
            )

        instance_rows.append(
            f'<tr><th scope="row">{util.esc(item.get("instance_id", ""))}</th>'
            f'<td>{util.esc(item.get("task_family", ""))}</td>'
            f'<td>{summary_cell(base)}</td><td>{summary_cell(cand)}</td>'
            f'<td class="num">{util.esc(util.fmt_num(base.get("invalid_rounds"), 0))}/'
            f'{util.esc(util.fmt_num(base.get("rounds_total"), 0))}</td>'
            f'<td class="num">{util.esc(util.fmt_num(cand.get("invalid_rounds"), 0))}/'
            f'{util.esc(util.fmt_num(cand.get("rounds_total"), 0))}</td></tr>'
        )
    return f"""  <h3>Post-freeze race: {util.esc(base_id)} vs {util.esc(cand_id)} (fast lane, 60 s)</h3>
  <p class="section-note">The fast lane fires four single-candidate requests at once instead of one request for four, and keeps running until the 60-second budget is used. Same verifier, polish, and budget as the main run.</p>
  <div class="table-scroll">
    <table class="post-freeze-race-table">
      <caption>{util.esc(label)} fast-lane race on {int(block.get("n_paired") or 0)} pre-registered tasks. Misses are listed as-is below.</caption>
      <thead><tr><th scope="col">System</th><th scope="col">Tasks</th><th scope="col">Median rounds</th><th scope="col">Median final 3D error</th><th scope="col">Median ratio</th><th scope="col">Improved tasks</th><th scope="col">Rounds with an invalid candidate</th><th scope="col">Cost</th><th scope="col">Median wall time</th></tr></thead>
      <tbody>{"".join(system_rows)}</tbody>
    </table>
  </div>
  <p class="caption">{util.esc(hypothesis.get("id", ""))} {util.esc(str(hypothesis.get("verdict", "")).upper())}: {util.esc(hypothesis.get("statement", ""))}. {util.esc(hypothesis.get("detail", ""))}</p>
  <div class="table-scroll">
    <table class="post-freeze-race-instances-table">
      <caption>{util.esc(label)} per-task race results (rounds, final 3D error, ratio, and whether the task improved)</caption>
      <thead><tr><th scope="col">Task</th><th scope="col">Family</th><th scope="col">{util.esc(base_id)}</th><th scope="col">{util.esc(cand_id)}</th><th scope="col">Invalid rounds {util.esc(base_id)}</th><th scope="col">Invalid rounds {util.esc(cand_id)}</th></tr></thead>
      <tbody>{"".join(instance_rows)}</tbody>
    </table>
  </div>"""
