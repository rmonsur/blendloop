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
  <h1>Match a 3D scene to a picture. Let a plain pixel check decide if it worked.</h1>
  <p class="home-lede">BlendLoop is a Blender add-on. You give it a reference picture and pick what it may change. An open AI model on Fireworks Nexus suggests small, safe edits. Blender renders each one, and a simple pixel comparison picks the winner. The model never grades its own work.</p>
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
  <p class="section-note">For anyone who needs a 3D scene to look like a picture: indie game and film makers blocking out a shot from concept art, AI filmmakers who use a 3D block-out to keep a set consistent across shots, and people matching a product or room render to a client's reference. The slow part is nudging objects and lights, re-rendering, and comparing, over and over.</p>
  <h3>What you get (measured on 30 pre-registered BlenderGym tasks)</h3>
  <ul class="fact-list">
    <li>About 3 cents and at most 60 seconds per run. All 30 runs together cost $0.97.</li>
    <li>The hidden 3D scene got closer to the goal on 13 of 30 tasks. When it helped, it removed a median 44% of the error.</li>
    <li>Fewer bad edits than an AI judge, for less money. The 3D scene got worse on 9 of 30 tasks, compared with 11 of 30 for BlenderGym's AI-judge pipeline, which cost 5.2 times as much per improved task.</li>
    <li>Time saved by hand is being measured, not assumed. Try the <a href="play/index.html">time study</a> yourself; the protocol is in <code>bench/manual_baseline/PROTOCOL.md</code>.</li>
  </ul>
  <h3>What to weigh before you adopt it</h3>
  <ul class="fact-list">
    <li>It needs Blender 5.3 and a Fireworks API key, and you pay per run.</li>
    <li>It only moves objects and lights and adjusts shape keys and materials. It does not model, texture or add objects.</li>
    <li>It helps on about 4 tasks in 10, and placement is its weakest family (5 of 15).</li>
    <li>One camera cannot see depth. On 9 of 30 tasks the picture matched better while the hidden 3D scene got further from the goal. Check Before/After: one Ctrl+Z undoes the whole run, and it only touches what you allow.</li>
  </ul>
  <p class="section-note">Source: <code>bench/value_audit.py</code> recomputes these from <code>bench/results/instances</code>. It is a post-hoc audit, not a pre-registered test.</p>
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
