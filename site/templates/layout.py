"""Shared page shell: black navigation bar, page head, footer."""
from . import util

SITE_TITLE = "BlendLoop"
TAGLINE = "A Blender add-on that moves objects and lights until a scene matches a reference picture."
PAGES = (
    ("curtain-wipe", "curtain-wipe.html", "Curtain wipe",
     "Slide between the start scene, BlendLoop's result, and the hidden goal."),
    ("round-explorer", "round-explorer.html", "Round explorer",
     "See every round: the picture, the heatmap, the edit, and the model call."),
    ("speed-race", "speed-race.html", "Speed race",
     "Standard vs ultra-fast model on the same 60-second budget."),
    ("results", "results.html", "Results &amp; ablations",
     "The full scoreboard, failed hypotheses, and post-freeze checks."),
    ("misses", "misses.html", "Honest misses",
     "The worst failures, with the cause of each one."),
    ("photo-to-scene", "photo-to-scene.html", "Photo-to-scene",
     "A voxel diorama matched to a reference picture, outside the benchmark."),
    ("play", "play/index.html", "Play: You vs BlendLoop",
     "Try the 60-second voxel challenge yourself, then watch the recorded run."),
)
PAGE_FILES = {key: (filename, label) for key, filename, label, _blurb in PAGES}
SCRIPTS_BASE = ("assets/site.js",)
LOGO_SVG = (
    '<svg class="logo" viewBox="0 0 32 32" width="24" height="24" aria-hidden="true">'
    '<rect x="3" y="3" width="26" height="26" rx="7" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M10 16a6 6 0 0 1 10.4-4.1M22 16a6 6 0 0 1-10.4 4.1" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="16" cy="16" r="2" fill="currentColor"/>'
    "</svg>"
)
FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='7' fill='%2308294A'/%3E"
    "%3Ccircle cx='16' cy='16' r='7' fill='none' stroke='%23FFF8DF' stroke-width='3'/%3E%3C/svg%3E"
)


def nav_html(current):
    links = []
    for key, filename, label, _blurb in PAGES:
        marker = ' aria-current="page"' if key == current else ""
        links.append(f'<li><a href="{filename}"{marker}>{label}</a></li>')
    return f"""<nav class="site-nav" aria-label="Site pages">
  <div class="site-nav-inner">
    <a class="brand" href="index.html" aria-label="BlendLoop home">{LOGO_SVG}<span>BlendLoop</span></a>
    <ul class="site-nav-links">{"".join(links)}</ul>
  </div>
</nav>"""


def explain_box(what, why):
    """Plain-language explanation shown near the top of each results page."""
    return f"""  <section class="explain" aria-label="What this page shows and why it matters">
    <div class="explain-col">
      <h2>What you are looking at</h2>
      <p>{what}</p>
    </div>
    <div class="explain-col">
      <h2>Why this is impressive</h2>
      <p>{why}</p>
    </div>
  </section>"""


def render_page(summary, body, addon_meta=None, current="home", title=None, description=None, scripts=()):
    page_title = f"{title} | BlendLoop" if title else SITE_TITLE
    meta_desc = description or TAGLINE
    script_names = list(SCRIPTS_BASE) + [name for name in scripts if name not in SCRIPTS_BASE]
    script_tags = "".join(f'<script src="{name}" defer></script>' for name in script_names)
    run_id = util.esc(summary.get("run_id", ""))
    generated = util.esc(summary.get("generated_utc", ""))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{util.esc(page_title)}</title>
<meta name="description" content="{util.esc(meta_desc)}">
<link rel="icon" href="{FAVICON}">
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
{nav_html(current)}
<main id="main">
{body}
</main>
<footer class="site-footer">
  <p>BlendLoop was built during the Nexus hackathon, December 19 to 20, 2026. This site is static and works offline.</p>
  <p>Benchmark scenes and answer keys come from BlenderGym (Gu et al., CVPR 2025). They are credited here and not included in this repository. Published leaderboard numbers are external context only. Run <code>{run_id}</code>, generated {generated}.</p>
</footer>
{script_tags}
</body>
</html>
"""
