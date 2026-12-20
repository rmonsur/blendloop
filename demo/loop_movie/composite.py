"""Composite the loop movie's overlays, heatmap inset and reference fade, then encode.

Plain Python (.venv: Pillow + numpy) plus ffmpeg; run by make_movie.py after
Blender renders the 3D frames. Reads only replay data from the variant dir.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import replay  # noqa: E402

BG_COLOR = (11, 14, 20)
PANEL_COLOR = (11, 14, 20, 205)
PANEL_OUTLINE = (94, 234, 212, 150)
ACCENT = (94, 234, 212, 255)
TEXT = (236, 241, 246, 255)
MUTED = (165, 178, 194, 255)
BORDER = (236, 241, 246, 235)
HEATMAP_INSET_FRACTION = 0.28
PANEL_MARGIN = 40
FONT_CANDIDATES_BOLD = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)
FONT_CANDIDATES_REGULAR = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for path in (FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES_REGULAR):
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _smoothstep(value: float) -> float:
    clamped = min(max(value, 0.0), 1.0)
    return clamped * clamped * (3.0 - 2.0 * clamped)


def _reference_panel(variant_dir: str, width: int, height: int) -> Image.Image:
    panel = Image.new("RGB", (width, height), BG_COLOR)
    ref_path = os.path.join(variant_dir, "reference.png")
    if os.path.isfile(ref_path):
        reference = Image.open(ref_path).convert("RGB").resize((height, height), Image.LANCZOS)
        panel.paste(reference, ((width - height) // 2, 0))
    return panel


def _heatmap_inset(variant_dir: str, round_data: Dict[str, Any], size: int) -> Any:
    relative = round_data.get("heatmap")
    if not relative:
        return None
    path = os.path.join(variant_dir, relative)
    if not os.path.isfile(path):
        return None
    image = Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS)
    border = Image.new("RGB", (size + 6, size + 6), BORDER)
    border.paste(image, (3, 3))
    return border


def _draw_panel(frame: Image.Image, lines: List[Tuple[str, Any, Tuple[int, ...]]], x: int, y: int) -> None:
    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    line_height = 0
    max_width = 0
    for text, font, _color in lines:
        box = draw.textbbox((0, 0), text, font=font)
        max_width = max(max_width, box[2] - box[0])
        line_height = max(line_height, box[3] - box[1])
    spacing = max(8, line_height // 4)
    total_height = len(lines) * line_height + (len(lines) - 1) * spacing
    padding = max(14, line_height // 2)
    draw.rounded_rectangle(
        (x, y, x + max_width + padding * 2, y + total_height + padding * 2),
        radius=12,
        fill=PANEL_COLOR,
        outline=PANEL_OUTLINE,
        width=2,
    )
    cursor_y = y + padding
    for text, font, color in lines:
        draw.text((x + padding, cursor_y), text, font=font, fill=color)
        cursor_y += line_height + spacing
    frame.paste(Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB"))


def _overlay_lines(phase, round_data, index, round_count, movie, scale):
    title = _font(int(34 * scale), bold=True)
    body = _font(int(23 * scale))
    small = _font(int(18 * scale))
    if phase == replay.PHASE_INTRO:
        return [
            ("BlendLoop loop replay — variant_04", title, ACCENT),
            ("post-freeze S2b-v2 · logged loop.json · no model calls", body, TEXT),
            (
                "start V %.4f · %d rounds · %s s budget" % (
                    movie["start_v"], round_count, movie["budget_s"] or "-"
                ),
                small, MUTED,
            ),
        ]
    if phase == replay.PHASE_OUTRO:
        return [
            ("FINAL  V %.4f" % float(movie["best_v"] or 0.0), title, ACCENT),
            (
                "total $%.4f · stop: %s" % (
                    float(movie["est_usd_total"] or 0.0), movie["stop_reason"] or "-"
                ),
                body, TEXT,
            ),
            ("cross-fading to locked reference (hidden goal)", small, MUTED),
        ]
    phase_label = {
        replay.PHASE_GHOST: "target pose preview",
        replay.PHASE_SLIDE: "applying winning edits",
        replay.PHASE_HOLD: "round evaluated",
    }.get(phase, "")
    changed = round_data["changed_objects"]
    edit_line = (
        "edited: " + ", ".join(changed) if changed else "no new edit accepted (leader unchanged)"
    )
    return [
        ("ROUND %d/%d  ·  %s" % (index + 1, round_count, phase_label), title, ACCENT),
        (
            "V %.4f  (start %.4f)" % (round_data["v_score"], round_data["start_v"]),
            body, TEXT,
        ),
        ("served  %s" % round_data["served_model"], small, TEXT),
        (
            "tps %.1f  ·  round $%.4f  ·  total $%.4f" % (
                round_data["tps"], round_data["est_usd"], round_data["cumulative_usd"]
            ),
            small, TEXT,
        ),
        (edit_line, small, MUTED),
    ]


def composite(variant_dir: str, frames_dir: str, out_path: str, fps: int) -> None:
    loop, start_state = replay.load_variant(variant_dir)
    movie = replay.build_replay(loop, start_state)
    rounds = movie["rounds"]
    frame_paths = sorted(glob.glob(os.path.join(frames_dir, "frame_*.png")))
    if not frame_paths:
        raise FileNotFoundError("no frames in %s" % frames_dir)
    with Image.open(frame_paths[0]) as probe:
        width, height = probe.size
    scale = height / 1080.0
    duration = replay.total_duration(len(rounds))
    reference_panel = _reference_panel(variant_dir, width, height)
    inset_size = int(height * HEATMAP_INSET_FRACTION)
    insets = {index: _heatmap_inset(variant_dir, data, inset_size) for index, data in enumerate(rounds)}
    comp_dir = os.path.join(frames_dir, "composited")
    os.makedirs(comp_dir, exist_ok=True)
    margin = int(PANEL_MARGIN * scale)
    for frame_index, frame_path in enumerate(frame_paths):
        time_s = frame_index / fps
        phase, index, progress = replay.frame_phase(time_s, len(rounds))
        with Image.open(frame_path) as source:
            frame = source.convert("RGB")
        if phase == replay.PHASE_OUTRO and progress > 0.0:
            frame = Image.blend(frame, reference_panel, _smoothstep(progress))
        if phase in (replay.PHASE_GHOST, replay.PHASE_SLIDE, replay.PHASE_HOLD) and index is not None:
            inset = insets.get(index)
            if inset is not None:
                frame.paste(inset, (width - inset.width - margin, height - inset.height - margin))
                caption = _font(int(18 * scale))
                overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
                ImageDraw.Draw(overlay).text(
                    (width - inset.width - margin, height - inset.height - margin - int(28 * scale)),
                    "signed residual heatmap · round %d" % index,
                    font=caption, fill=MUTED,
                )
                frame = Image.alpha_composite(frame.convert("RGBA"), overlay).convert("RGB")
        lines = _overlay_lines(phase, rounds[index] if index is not None else {}, index, len(rounds), movie, scale)
        _draw_panel(frame, lines, margin, margin)
        frame.save(os.path.join(comp_dir, "frame_%04d.png" % frame_index))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    pattern = os.path.join(comp_dir, "frame_%04d.png")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", pattern,
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "22", "-preset", "medium",
         "-movflags", "+faststart", out_path],
        check=True,
    )
    shutil.rmtree(comp_dir, ignore_errors=True)
    size_mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
    print("COMPOSITE_OK %s %.2f MB %d frames %.1f s" % (out_path, size_mb, len(frame_paths), duration))


def main(argv):
    parser = argparse.ArgumentParser(description="Composite and encode the loop movie")
    parser.add_argument("--variant-dir", required=True)
    parser.add_argument("--frames-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--fps", type=int, default=replay.FPS)
    args = parser.parse_args(argv)
    composite(os.path.abspath(args.variant_dir), os.path.abspath(args.frames_dir),
              os.path.abspath(args.out), args.fps)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
