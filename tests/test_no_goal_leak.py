"""Static isolation guard: the live add-on must never touch BlenderGym goal data.

BlenderGym ships a hidden ``goal.py`` / goal render per task instance. The
BlendLoop add-on is only ever allowed to see the user's reference image and
the current scene, so no module under ``addon/blendloop/`` may reference any
``goal*`` path, file, or identifier. This is a pure static scan (no imports,
no Blender) so it runs in the plain pytest environment.
"""

import re
from pathlib import Path
from typing import List, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
ADDON_DIR = REPO_ROOT / "addon" / "blendloop"

# Any occurrence of the token "goal" (case-insensitive) is treated as a leak.
GOAL_TOKEN = re.compile(r"goal", re.IGNORECASE)
SKIP_DIR_NAMES = {"__pycache__", ".git", ".mypy_cache", ".pytest_cache"}
MAX_SCANNED_BYTES = 2 * 1024 * 1024


def find_goal_references(text: str) -> List[Tuple[int, str]]:
    """Return (line_number, stripped_line) for every line mentioning goal."""
    hits: List[Tuple[int, str]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if GOAL_TOKEN.search(line):
            hits.append((line_number, line.strip()))
    return hits


def scan_tree(root: Path) -> List[str]:
    """Scan every text file under root; return 'relpath:line: text' findings."""
    findings: List[str] = []
    if not root.is_dir():
        return findings
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in SKIP_DIR_NAMES for part in relative.parts):
            continue
        try:
            if path.stat().st_size > MAX_SCANNED_BYTES:
                continue
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for line_number, line in find_goal_references(text):
            findings.append("{}:{}: {}".format(relative, line_number, line))
    return findings


def test_clean_synthetic_module_is_not_flagged(tmp_path: Path) -> None:
    module = tmp_path / "scene_state.py"
    module.write_text(
        'REFERENCE_IMAGE = "reference.png"\n'
        'def extract_scene(scene):\n'
        '    """Read transforms from the user scene."""\n'
        '    return {"lights": []}\n',
        encoding="utf-8",
    )
    assert scan_tree(tmp_path) == []


@pytest.mark.parametrize(
    "source",
    [
        'script_path = os.path.join(base, "goal.py")\n',
        'GOAL_DIR = "goal_render"\n',
        'with open(f"{root}/goal/start.py") as handle:\n',
        'goal_state = extract_state()\n',
        'paths = ["renders/Goal1.png"]\n',
    ],
)
def test_goal_reference_in_synthetic_module_is_flagged(
    tmp_path: Path, source: str
) -> None:
    (tmp_path / "leaky.py").write_text(source, encoding="utf-8")
    findings = scan_tree(tmp_path)
    assert len(findings) == 1
    assert findings[0].startswith("leaky.py:1:")


def test_scan_recurses_into_subdirectories_and_reports_line_numbers(
    tmp_path: Path,
) -> None:
    nested = tmp_path / "sub" / "deep"
    nested.mkdir(parents=True)
    (nested / "reader.py").write_text(
        "first = 1\nsecond = 2\nopen('goal.py')\n", encoding="utf-8"
    )
    findings = scan_tree(tmp_path)
    assert findings == ["sub/deep/reader.py:3: open('goal.py')"]


def test_scan_ignores_binary_and_cache_directories(tmp_path: Path) -> None:
    cache = tmp_path / "__pycache__"
    cache.mkdir()
    (cache / "compiled.pyc").write_bytes(b"\x00goal\x00\xff\xfe")
    (tmp_path / "binary.bin").write_bytes(b"\xff\xfegoal")
    assert scan_tree(tmp_path) == []


def test_addon_modules_reference_no_goal_path() -> None:
    if not ADDON_DIR.is_dir():
        pytest.skip("addon/blendloop/ not created yet (parallel build)")
    source_files = [
        path
        for path in ADDON_DIR.rglob("*")
        if path.is_file()
        and not any(part in SKIP_DIR_NAMES for part in path.relative_to(ADDON_DIR).parts)
    ]
    if not source_files:
        pytest.skip("addon/blendloop/ has no source files yet (parallel build)")
    findings = scan_tree(ADDON_DIR)
    assert findings == [], "goal references found in addon: {}".format(findings)
