"""Build the 1920x1080 'aha' comparison images from committed S2b assets only.

Usage: .venv/bin/python demo/aha/make_aha.py
Reads bench/results/assets/<id>_{start,final,goal}.png and
bench/results/instances/<id>.json (headline S2b run) and writes
demo/aha/placement_0011.png and demo/aha/lighting_0008.png.
"""

import json
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ASSETS = REPO / "bench" / "results" / "assets"
INSTANCES = REPO / "bench" / "results" / "instances"
INSTANCE_IDS = ("placement_0011", "lighting_0008")
WIDTH, HEIGHT = 1920, 1080
PANEL = 600
GAP = 30
MARGIN = 30
PANEL_Y = 200
BG = (11, 14, 20)
INK = (232, 237, 245)
MUTED = (154, 167, 189)
FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def _font(size):
    for path in FONT_CANDIDATES:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _error_removed_pct(record):
    start = float(record["param_errors"]["start"]["total"])
    final = float(record["param_errors"]["final"]["total"])
    return 100.0 * (start - final) / start if start else 0.0


def build_image(instance_id):
    record = json.loads((INSTANCES / ("%s.json" % instance_id)).read_text(encoding="utf-8"))
    cost = float(record["final"]["est_usd_total"])
    removed = _error_removed_pct(record)
    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(canvas)
    labels = (
        "Start",
        "BlendLoop (one run, $%.4f)" % cost,
        "Hidden answer (never shown to the loop)",
    )
    files = (
        ASSETS / ("%s_start.png" % instance_id),
        ASSETS / ("%s_final.png" % instance_id),
        ASSETS / ("%s_goal.png" % instance_id),
    )
    label_font = _font(26)
    sub_font = _font(22)
    for index, (label, path) in enumerate(zip(labels, files)):
        x = MARGIN + index * (PANEL + GAP)
        image = Image.open(path).convert("RGB").resize((PANEL, PANEL), Image.LANCZOS)
        canvas.paste(image, (x, PANEL_Y))
        draw.text((x + 4, PANEL_Y + PANEL + 16), label, font=label_font, fill=INK)
        if index == 1:
            draw.text((x + 4, PANEL_Y + PANEL + 50), "3D error removed: %.1f%%" % removed,
                      font=sub_font, fill=MUTED)
    out = HERE / ("%s.png" % instance_id)
    canvas.save(out)
    return out


def main():
    for instance_id in INSTANCE_IDS:
        print("AHA_OK %s" % build_image(instance_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
