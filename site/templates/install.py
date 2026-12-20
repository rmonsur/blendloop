"""Download button and 30-second install steps for the BlendLoop add-on."""
from . import util

INSTALL_STEPS = (
    "Open <strong>Blender 5.3.1</strong> and go to <strong>Edit &gt; Preferences &gt; Add-ons</strong>.",
    "Click <strong>Install from Disk</strong> (top-right menu) and pick <code>blendloop-addon.zip</code>.",
    "Open the <strong>BlendLoop</strong> tab in the 3D Viewport sidebar (press N), paste your Fireworks Nexus API key in BlendLoop preferences, and press <strong>Run</strong>.",
)


def render_install(addon_meta, show_button=True):
    if addon_meta:
        name = util.esc(addon_meta["name"])
        size = util.esc(addon_meta.get("size_kb", 0))
        button = ""
        if show_button:
            button = f'<a class="btn btn-secondary" href="{name}" download>Download {name} (~{size} KB)</a>'
        steps = "".join(f"<li>{step}</li>" for step in INSTALL_STEPS)
        return f"""  <div class="install-block">
    <div class="install-head">
      <h2>Install in 30 seconds</h2>
      {button}
    </div>
    <ol class="install-steps">{steps}</ol>
    <p class="install-meta">The zip contains the add-on only. Your API key stays in Blender preferences and is never written to this site or the repository.</p>
  </div>"""
    return """  <div class="install-block install-empty">
    <h2>Install in 30 seconds</h2>
    <p>The add-on download is not available in this build. Run <code>scripts/package_addon.sh</code>, then rebuild the site to attach <code>blendloop-addon.zip</code>.</p>
  </div>"""
