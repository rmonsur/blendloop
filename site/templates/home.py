"""Home page: plain explanation, big add-on download, and site navigation."""
from . import install, layout, util

HOW_STEPS = (
    ("Pick a picture and what can move.",
     "You choose a reference image, such as a render or a concept still, and tick boxes for what BlendLoop may change: objects, lights, shape keys, or materials."),
    ("An AI model suggests small, safe edits.",
     "An open-weight model on Fireworks Nexus sends a few JSON edits, such as moving one object 0.2 m or warming one light. It cannot run code."),
    ("Blender renders each edit and a pixel check picks the winner.",
     "A plain pixel comparison, with no AI in it, scores how close each render is to the reference picture. The best edit is kept, and the loop repeats until the time budget runs out."),
)


def _metric(summary, system, key):
    return (((summary.get("systems") or {}).get(system) or {}).get("metrics") or {}).get(key)


def _results_facts(summary):
    families = summary.get("families") or {}
    n = int(families.get("placement", 0)) + int(families.get("lighting", 0))
    if not n:
        n = int(summary.get("n_instances") or 0)
    s2b_rate = _metric(summary, "S2b", "B3_success_rate")
    s1_rate = _metric(summary, "S1", "B3_success_rate")
    s2b_cost = _metric(summary, "S2b", "B7_usd_total")
    s1_cost = _metric(summary, "S1", "B7_usd_total")
    s2b_solved = int(round((s2b_rate or 0.0) * n))
    s1_solved = int(round((s1_rate or 0.0) * n))
    blend_shapes = ((summary.get("family_breakdown") or {}).get("blend_shapes") or {}).get("S2b") or {}
    shape_rate = blend_shapes.get("B3_success_rate")
    facts = []
    if n:
        facts.append(
            f"<strong>{n} BlenderGym tasks</strong> were picked with a fixed random seed before any run. The hidden goal scenes stayed hidden from the loop."
        )
    if s2b_rate is not None:
        facts.append(
            f"On those tasks, BlendLoop's default setup (S2b) improved <strong>{s2b_solved} of {n}</strong> scenes for <strong>{util.fmt_usd(s2b_cost)}</strong> in total."
        )
    if s1_rate is not None and s1_cost is not None:
        facts.append(
            f"BlenderGym's own AI judge improved <strong>{s1_solved} of {n}</strong> scenes for <strong>{util.fmt_usd(s1_cost)}</strong>. BlendLoop came within a few points of it for about one fifth of the cost."
        )
    if shape_rate is not None:
        facts.append(
            f"On a separate set of 10 shape-key tasks, it improved <strong>{util.fmt_pct(shape_rate)}</strong> of scenes."
        )
    facts.append(
        "Every miss is published, and failed hypotheses stay in the tables. The repo also includes the add-on, a locked voxel demo, a browser challenge, and a one-command check that re-scores the saved results."
    )
    return "".join(f"<li>{fact}</li>" for fact in facts)


def render_home(summary, addon_meta):
    if addon_meta:
        name = util.esc(addon_meta["name"])
        size = util.esc(addon_meta.get("size_kb", 0))
        download = (
            f'<a class="btn btn-download" href="{name}" download>Download the BlendLoop add-on'
            f'<span class="btn-note">blendloop-addon.zip, about {size} KB</span></a>'
        )
    else:
        download = '<p class="empty">The add-on download is not available in this build.</p>'
    steps = "".join(
        f'<li><h3>{util.esc(title)}</h3><p>{util.esc(body)}</p></li>'
        for title, body in HOW_STEPS
    )
    cards = "".join(
        f'<li><a class="nav-card" href="{filename}"><span class="nav-card-title">{label}</span>'
        f'<span class="nav-card-text">{util.esc(blurb)}</span></a></li>'
        for _key, filename, label, blurb in layout.PAGES
    )
    return f"""<section class="home-hero">
  <h1>Match your Blender blockout to the frame you approved, before you pay to generate video.</h1>
  <p class="home-lede">BlendLoop is a Blender add-on for AI filmmakers and small studios who block shots out in Blender before generating video. It moves the objects and lights until the blockout matches your approved frame, and a plain pixel check, not the AI, decides what to keep. About 3 cents a run, in at most 60 seconds. On 30 pre-registered scenes it improved 13 of 30, against 14 of 30 for the AI judge, at a fifth of the cost. BlendLoop does not move the camera: fSpy does that today, and BlendLoop matches the objects and lights in front of it.</p>
  <div class="home-actions">
    {download}
    <a class="btn btn-secondary" href="play/index.html">Try the 60-second challenge</a>
    <a class="btn btn-secondary" href="results.html">See the full results</a>
  </div>
</section>

<section class="home-section" aria-labelledby="how-title">
  <h2 id="how-title">How BlendLoop works</h2>
  <ol class="how-steps">{steps}</ol>
</section>

<section class="home-section" aria-labelledby="value-title">
  <h2 id="value-title">Who it is for, and is it worth it?</h2>
  <p class="section-note">For AI filmmakers and small studios who block shots out in Blender before generating video. Tools such as the <a href="https://higgsfield.ai/plugins/blender">Higgsfield Blender plugin</a> and <a href="https://github.com/ahujasid/blender-mcp">Blender MCP</a> put a blockout in Blender. They do not check that it matches the frame you approved. BlendLoop does.</p>
  <h3>What you get (measured on 30 pre-registered BlenderGym tasks)</h3>
  <ul class="fact-list">
    <li>About 3 cents a run, in at most 60 seconds. All 30 runs together cost $0.97.</li>
    <li>13 of 30 against 14 of 30 at a fifth of the cost: BlendLoop improved 13 of 30 tasks, and BlenderGym's AI judge improved 14 of 30. Cost per improved task was $0.074 against $0.386. When BlendLoop helped, it removed a median 44% of the hidden 3D error.</li>
    <li>Generation test: <code>bench/generation_test</code> asked whether the fixed blockout makes a generated frame closer to the approved frame. With Nano Banana Pro (image-to-image, 4 images per side, same prompt and settings) the fixed blockout did not win on median verifier V: before 0.2712, after 0.4281. The silhouette term slightly favoured after: 0.7371 against 0.7499. The result is reported as-is in <a href="https://github.com/rmonsur/blendloop/blob/main/bench/generation_test/result.json">bench/generation_test/result.json</a>.</li>
  </ul>
  <h3>What to weigh before you adopt it</h3>
  <ul class="fact-list">
    <li>The camera gap: BlendLoop does not move the camera. fSpy matches the camera to a still today. BlendLoop matches the objects and lights in front of it, and camera is the next edit family.</li>
    <li>It needs Blender 5.3 and a Fireworks API key, and you pay per run.</li>
    <li>It only moves objects and lights and adjusts shape keys and materials. It does not model, texture or add objects.</li>
    <li>It helps on about 4 tasks in 10, and placement is its weakest family (5 of 15).</li>
    <li>A limit, not the headline: the hidden 3D scene got worse on 9 of 30 tasks, against 11 of 30 for BlenderGym's AI judge. One camera cannot see depth, so on some tasks the picture matched better while the 3D got further from the goal. Check Before/After: one Ctrl+Z undoes the whole run, and it only touches what you allow.</li>
  </ul>
  <p class="section-note">Sources: <code>bench/value_audit.py</code> recomputes these from <code>bench/results/instances</code>; it is a post-hoc audit, not a pre-registered test. The generation test is in <code>bench/generation_test</code>.</p>
</section>

<section class="home-section" aria-labelledby="results-title">
  <h2 id="results-title">What the results say</h2>
  <ul class="fact-list">{_results_facts(summary)}</ul>
</section>

<section class="home-section" aria-labelledby="explore-title">
  <h2 id="explore-title">Explore the results</h2>
  <p class="section-note">Seven pages, each with a short explanation of what it shows and why it matters.</p>
  <ul class="nav-grid">{cards}</ul>
</section>

{install.render_install(addon_meta, show_button=False)}"""
