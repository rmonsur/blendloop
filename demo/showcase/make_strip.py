"""Compose the showcase side-by-side strip: reference | start | final (Pillow).

Usage: .venv/bin/python demo/showcase/make_strip.py [--dir demo/showcase]
"""

import argparse
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
TILE = 512
LABEL_HEIGHT = 44
BG = (11, 14, 20)
INK = (232, 237, 245)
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


def _center_crop_square(image):
    width, height = image.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    return image.crop((left, top, left + side, top + side))


def make_strip(directory: Path) -> Path:
    reference = _center_crop_square(Image.open(directory / "reference.png").convert("RGB"))
    reference = reference.resize((TILE, TILE), Image.LANCZOS)
    start = Image.open(directory / "start.png").convert("RGB").resize((TILE, TILE), Image.LANCZOS)
    final = Image.open(directory / "final.png").convert("RGB").resize((TILE, TILE), Image.LANCZOS)
    panels = [
        ("Reference (user image)", reference),
        ("Start (blocked-out scene)", start),
        ("Final (BlendLoop winner)", final),
    ]
    strip = Image.new("RGB", (TILE * len(panels), TILE + LABEL_HEIGHT), BG)
    draw = ImageDraw.Draw(strip)
    font = _font(22)
    for index, (label, image) in enumerate(panels):
        x = index * TILE
        strip.paste(image, (x, 0))
        draw.text((x + 14, TILE + 10), label, font=font, fill=INK)
    out = directory / "side_by_side.png"
    strip.save(out)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", default=str(HERE))
    args = parser.parse_args()
    print("STRIP_OK %s" % make_strip(Path(args.dir).resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
