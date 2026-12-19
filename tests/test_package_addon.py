"""Tests for the add-on zip packager and bundled prompt resolution."""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

from blendloop import prompt_builder

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "package_addon.py"


def test_package_addon_zip_layout_and_importability(tmp_path):
    out_zip = tmp_path / "blendloop-addon.zip"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out", str(out_zip)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert out_zip.exists()

    with zipfile.ZipFile(out_zip) as archive:
        names = archive.namelist()
        assert all(name.startswith("blendloop/") for name in names)
        assert len({name.split("/", 1)[0] for name in names}) == 1
        assert "blendloop/__init__.py" in names
        assert "blendloop/prompts/generator_system.md" in names
        assert "blendloop/prompts/examples/placement.md" in names
        for module in (REPO_ROOT / "addon" / "blendloop").glob("*.py"):
            assert "blendloop/%s" % module.name in names
        assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)
        archive.extractall(tmp_path / "extract")

    extract_root = tmp_path / "extract"
    probe = (
        "import sys; sys.path.insert(0, %r); "
        "import blendloop, blendloop.dsl, blendloop.prompt_builder as pb; "
        "text, digest = pb.load_system_prompt(); "
        "assert pb.DEFAULT_PROMPTS_DIR.startswith(blendloop.__file__.rsplit('/', 1)[0]); "
        "assert len(digest) == 64 and 'set_transform' in text; "
        "assert 'bpy' not in sys.modules; print('OK')" % str(extract_root)
    )
    probe_result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=False
    )
    assert probe_result.returncode == 0, probe_result.stderr
    assert "OK" in probe_result.stdout


def test_resolve_prompts_dir_prefers_bundled_prompts(tmp_path):
    bundled = tmp_path / "blendloop" / "prompts"
    bundled.mkdir(parents=True)
    (bundled / "generator_system.md").write_text("BUNDLED", encoding="utf-8")
    assert prompt_builder.resolve_prompts_dir(str(tmp_path / "blendloop")) == str(bundled)

    bare_package = tmp_path / "repo" / "addon" / "blendloop"
    bare_package.mkdir(parents=True)
    repo_prompts = tmp_path / "repo" / "prompts"
    repo_prompts.mkdir(parents=True)
    (repo_prompts / "generator_system.md").write_text("REPO", encoding="utf-8")
    assert prompt_builder.resolve_prompts_dir(str(bare_package)) == str(repo_prompts)


def test_gitignore_excludes_zip_artifacts():
    ignore = (REPO_ROOT / ".gitignore").read_text()
    assert "dist/" in ignore
    assert "*.zip" in ignore
