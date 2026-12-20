"""Page shell: document head, header, tab navigation, footer."""
from . import util

SITE_TITLE = "BlendLoop Results Explorer"
TAGLINE = "BlenderGym evaluation &middot; open-weight models via Fireworks Nexus"
NAV_TABS = (
    ("hero", "Curtain Wipe"),
    ("explorer", "Round Explorer"),
    ("race", "Speed Race"),
    ("results", "Results &amp; Ablations"),
    ("misses", "Honest Misses"),
    ("photo", "Photo-to-Scene"),
)
SCRIPTS = ("assets/tabs.js", "assets/wipe.js", "assets/scrub.js", "assets/race.js")
LOGO_SVG = (
    '<svg class="logo" viewBox="0 0 32 32" width="28" height="28" aria-hidden="true">'
    '<rect x="3" y="3" width="26" height="26" rx="7" fill="none" stroke="currentColor" stroke-width="2"/>'
    '<path d="M10 16a6 6 0 0 1 10.4-4.1M22 16a6 6 0 0 1-10.4 4.1" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'
    '<circle cx="16" cy="16" r="2" fill="currentColor"/>'
    "</svg>"
)
FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Crect width='32' height='32' rx='7' fill='%230b0e14'/%3E"
    "%3Ccircle cx='16' cy='16' r='7' fill='none' stroke='%235eead4' stroke-width='3'/%3E%3C/svg%3E"
)


def render_page(summary, body, addon_meta=None):
    tabs = []
    for index, (target, label) in enumerate(NAV_TABS):
        selected = "true" if index == 0 else "false"
        active = " is-active" if index == 0 else ""
        tabs.append(
            f'<button class="tab{active}" type="button" role="tab" data-target="{target}" '
            f'aria-controls="{target}" aria-selected="{selected}">{label}</button>'
        )
    download = ""
    if addon_meta:
        download = (
            f'<a class="download-btn nav-download" href="{util.esc(addon_meta["name"])}" download>'
            "Download add-on</a>"
        )
    scripts = "".join(f'<script src="{src}" defer></script>' for src in SCRIPTS)
    play_link = '<a class="download-btn nav-download" href="play/index.html">Play: You vs BlendLoop</a>'
    run_id = util.esc(summary.get("run_id", ""))
    generated = util.esc(summary.get("generated_utc", ""))
    schema = util.esc(summary.get("results_schema_version", 1))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{SITE_TITLE}</title>
<meta name="description" content="Zero-login BlendLoop results explorer: curtain wipe slider, round-by-round scrubber, Standard vs Ultra-fast race, ablations, and honest misses.">
<link rel="icon" href="{FAVICON}">
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header class="site-header">
  <div class="brand">
    {LOGO_SVG}
    <div>
      <h1>{SITE_TITLE}</h1>
      <p class="tagline">{TAGLINE}</p>
    </div>
  </div>
  <nav class="tabs" role="tablist" aria-label="Explorer sections">
    {"".join(tabs)}
    {play_link}
    {download}
  </nav>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
  <p>Run <code>{run_id}</code> &middot; generated {generated} &middot; results schema v{schema}</p>
  <p>Static, zero-login, offline build. BlenderGym scenes and answer key: Gu et al., CVPR 2025 (Stanford) &mdash; credited, never vendored. Published leaderboard numbers appear as external context only.</p>
</footer>
{scripts}
</body>
</html>
"""
