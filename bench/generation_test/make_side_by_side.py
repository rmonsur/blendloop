"""Build demo/generation_test/side_by_side.png (1920x1080) from result.json.

Panels: approved frame | generated from BEFORE blockout | generated from AFTER
blockout, using the median-V image on each side, with V under each panel.
"""

import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RESULT_PATH = HERE / "result.json"
OUT_PATH = REPO / "demo" / "generation_test" / "side_by_side.png"
WIDTH, HEIGHT = 1920, 1080
BG = (255, 248, 223)
SURFACE = (255, 255, 255)
INK = (22, 32, 50)
MUTED = (86, 96, 114)
NAVY = (8, 41, 74)
PASS = (22, 101, 52)
FAIL = (180, 35, 24)
FONT_BOLD = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc")
FONT_REGULAR = ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc")
PANEL_W, PANEL_H = 605, 340
PANEL_Y = 196
PANEL_X = (30, 650, 1270)


def _font(size, bold=False):
    for path in (FONT_BOLD if bold else FONT_REGULAR):
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _paste_panel(canvas, path, x, y):
    image = Image.open(path).convert("RGB").resize((PANEL_W, PANEL_H), Image.LANCZOS)
    frame = Image.new("RGB", (PANEL_W + 4, PANEL_H + 4), NAVY)
    frame.paste(image, (2, 2))
    canvas.paste(frame, (x - 2, y - 2))


def main() -> int:
    result = json.loads(RESULT_PATH.read_text(encoding="utf-8"))
    by_file = {item["file"]: item for item in result["images"]}
    before_file = result["median_images"]["before"]["file"]
    after_file = result["median_images"]["after"]["file"]
    before = by_file[before_file]
    after = by_file[after_file]
    medians = result["medians"]
    canvas = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(canvas)

    draw.text((30, 42), "Blockout BEFORE vs AFTER: generated frames against the approved frame", font=_font(40, True), fill=NAVY)
    draw.text(
        (30, 100),
        "One Higgsfield model (Nano Banana Pro, image-to-image), same prompt and settings, 4 images per side. "
        "The median-V image from each side is shown.",
        font=_font(21), fill=MUTED,
    )

    panels = [
        ("Approved frame", "demo/showcase/reference.png", REPO / "demo" / "showcase" / "reference.png", None),
        ("Generated from BEFORE blockout", "%s  |  V %.4f" % (Path(before_file).name, before["V"]), REPO / before_file, before),
        ("Generated from AFTER blockout", "%s  |  V %.4f" % (Path(after_file).name, after["V"]), REPO / after_file, after),
    ]
    for index, (title, subtitle, image_path, item) in enumerate(panels):
        x = PANEL_X[index]
        _paste_panel(canvas, image_path, x, PANEL_Y)
        draw.text((x, PANEL_Y + PANEL_H + 18), title, font=_font(24, True), fill=INK)
        if item is None:
            draw.text((x, PANEL_Y + PANEL_H + 52), subtitle, font=_font(18), fill=MUTED)
        else:
            color = PASS if item["V"] < (medians["before"]["V"] if item["side"] == "before" else medians["after"]["V"]) else INK
            draw.text((x, PANEL_Y + PANEL_H + 52), subtitle, font=_font(20, True), fill=NAVY)
            draw.text(
                (x, PANEL_Y + PANEL_H + 82),
                "silhouette term %.4f" % item["silhouette_term"],
                font=_font(18), fill=MUTED,
            )

    box_y = 690
    draw.rounded_rectangle((30, box_y, WIDTH - 30, 1000), radius=14, fill=SURFACE, outline=(220, 213, 190), width=2)
    lines = [
        ("Median V over 4 images per side (lower is better)", _font(24, True), NAVY),
        (
            "BEFORE %.4f   vs   AFTER %.4f   ->   winner by median V: %s" % (
                medians["before"]["V"], medians["after"]["V"], result["winner_by_median_V"].upper()
            ),
            _font(30, True), INK,
        ),
        (
            "Median silhouette term: BEFORE %.4f   vs   AFTER %.4f   ->   %s" % (
                medians["before"]["silhouette_term"], medians["after"]["silhouette_term"],
                result["winner_by_median_silhouette"].upper(),
            ),
            _font(21), INK,
        ),
        (
            "All V values: BEFORE %.4f, %.4f, %.4f, %.4f | AFTER %.4f, %.4f, %.4f, %.4f" % tuple(
                [item["V"] for item in result["images"] if item["side"] == "before"]
                + [item["V"] for item in result["images"] if item["side"] == "after"]
            ),
            _font(19), MUTED,
        ),
        (
            "Bias: the AFTER blockout came from BlendLoop run 2, which was tuned to lower the verifier V on this "
            "same reference image. That favours AFTER.",
            _font(18), MUTED,
        ),
    ]
    y = box_y + 26
    for text, font, color in lines:
        draw.text((58, y), text, font=font, fill=color)
        y += 48 if font.size >= 30 else 38
    draw.text(
        (30, 1028),
        "Verifier V against the approved frame on the same 256x256 center crop the loop uses. No model calls were made for scoring.",
        font=_font(17), fill=MUTED,
    )
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(OUT_PATH)
    print("SIDE_BY_SIDE_OK %s" % OUT_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
