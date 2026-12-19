"""Build dist/blendloop-addon.zip with Blender 'Install from Disk' layout.

Zip layout (a single top-level package folder):
    blendloop/__init__.py
    blendloop/*.py
    blendloop/prompts/generator_system.md
    blendloop/prompts/examples/*.md

The prompts are bundled inside the package so the installed add-on finds them
without the repository layout. Deterministic output (sorted entries, fixed
timestamps, no __pycache__).
"""

import argparse
import os
import sys
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE_NAME = "blendloop"
ADDON_SRC = os.path.join(REPO_ROOT, "addon", PACKAGE_NAME)
PROMPTS_SRC = os.path.join(REPO_ROOT, "prompts")
DEFAULT_OUT = os.path.join(REPO_ROOT, "dist", "blendloop-addon.zip")
FIXED_DATE = (2026, 1, 1, 0, 0, 0)
FILE_MODE = 0o644


def _add_file(archive, src_path, arcname):
    info = zipfile.ZipInfo(arcname, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = FILE_MODE << 16
    with open(src_path, "rb") as handle:
        archive.writestr(info, handle.read())


def _collect_entries(addon_src, prompts_src):
    entries = []
    for name in sorted(os.listdir(addon_src)):
        path = os.path.join(addon_src, name)
        if os.path.isfile(path) and name.endswith(".py"):
            entries.append((path, "%s/%s" % (PACKAGE_NAME, name)))
    if not any(arc == "%s/__init__.py" % PACKAGE_NAME for _src, arc in entries):
        raise FileNotFoundError("missing %s/__init__.py" % addon_src)
    system_prompt = os.path.join(prompts_src, "generator_system.md")
    if not os.path.isfile(system_prompt):
        raise FileNotFoundError(system_prompt)
    entries.append((system_prompt, "%s/prompts/generator_system.md" % PACKAGE_NAME))
    examples_dir = os.path.join(prompts_src, "examples")
    if os.path.isdir(examples_dir):
        for name in sorted(os.listdir(examples_dir)):
            if name.endswith(".md"):
                entries.append(
                    (
                        os.path.join(examples_dir, name),
                        "%s/prompts/examples/%s" % (PACKAGE_NAME, name),
                    )
                )
    return entries


def build_zip(out_path=DEFAULT_OUT, addon_src=ADDON_SRC, prompts_src=PROMPTS_SRC):
    entries = _collect_entries(addon_src, prompts_src)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for src_path, arcname in entries:
            _add_file(archive, src_path, arcname)
    return out_path, len(entries)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the BlendLoop add-on zip")
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    out_path, count = build_zip(out_path=args.out)
    print("built %s (%d files)" % (out_path, count))
    return 0


if __name__ == "__main__":
    sys.exit(main())
