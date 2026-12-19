"""Download button and 30-second install copy for the BlendLoop add-on."""
from . import util

INSTALL_STEPS = (
    "Open <strong>Blender 5.3.1</strong> and go to <strong>Edit &gt; Preferences &gt; Add-ons</strong>.",
    "Click <strong>Install from Disk</strong> (top-right menu) and pick <code>blendloop-addon.zip</code>.",
    "Open the <strong>BlendLoop</strong> tab in the 3D Viewport sidebar (N), paste your Nexus API key in BlendLoop preferences, and press <strong>Run</strong>.",
)


def render_install(addon_meta):
    if addon_meta:
        name = util.esc(addon_meta["name"])
        size = util.esc(addon_meta.get("size_kb", 0))
        button = (
            f'<a class="download-btn" href="{name}" download>Download {name} (~{size} KB)</a>'
        )
        steps = "".join(f"<li>{step}</li>" for step in INSTALL_STEPS)
        return f"""  <div class="install-block">
    <div class="install-head">
      <h3>Download &amp; 30-second install</h3>
      {button}
    </div>
    <ol class="install-steps">{steps}</ol>
    <p class="install-meta">Package layout <code>blendloop/...</code>, built by <code>scripts/package_addon.sh</code>. Works offline once installed; the key stays in Blender preferences.</p>
  </div>"""
    return """  <div class="install-block install-empty">
    <h3>Download &amp; 30-second install</h3>
    <p>Add-on package not built yet. Run <code>scripts/package_addon.sh</code>, then rebuild the site to attach <code>blendloop-addon.zip</code>.</p>
  </div>"""
