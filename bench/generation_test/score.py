"""Score the generated BEFORE/AFTER images with the BlendLoop verifier only.

Usage: .venv/bin/python bench/generation_test/score.py
No model calls, no network. Reads bench/generation_test/out/*.png and
demo/showcase/reference.png; writes bench/generation_test/result.json.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "addon"))

from blendloop import reference_io, verifier  # noqa: E402

OUT_DIR = HERE / "out"
REFERENCE = REPO / "demo" / "showcase" / "reference.png"
RESULT_PATH = HERE / "result.json"
SIZE = reference_io.RENDER_SIZE
SIDES = ("before", "after")
N_PER_SIDE = 4


def _load_256(path: Path) -> np.ndarray:
    return reference_io.load_reference_rgb(str(path), size=SIZE)


def _edge_mask(rgb: np.ndarray) -> np.ndarray:
    return verifier._sobel_magnitude(verifier._luma(rgb)) > verifier.EDGE_MASK_THRESHOLD


def score_image(path: Path, reference_rgb: np.ndarray, reference_frame: verifier.Frame) -> Dict[str, Any]:
    rgb = _load_256(path)
    result = verifier.score(verifier.Frame(rgb=rgb), reference_frame)
    mask = _edge_mask(rgb)
    sil = verifier._silhouette_term(
        verifier.Frame(rgb=rgb, mask=mask.astype(np.float64)), reference_frame, rgb, reference_rgb
    )
    return {
        "file": str(path.relative_to(REPO)),
        "V": round(float(result.V), 6),
        "terms": {key: round(float(value), 6) for key, value in result.terms.items()},
        "silhouette_term": round(float(verifier.W_SIL * sil), 6),
    }


def main() -> int:
    reference_rgb = _load_256(REFERENCE)
    reference_frame = verifier.Frame(rgb=reference_rgb)
    images: List[Dict[str, Any]] = []
    by_side: Dict[str, List[Dict[str, Any]]] = {side: [] for side in SIDES}
    for side in SIDES:
        for index in range(1, N_PER_SIDE + 1):
            path = OUT_DIR / ("%s_%d.png" % (side, index))
            if not path.is_file():
                raise FileNotFoundError("missing generated image: %s" % path)
            entry = dict(side=side, index=index, **score_image(path, reference_rgb, reference_frame))
            images.append(entry)
            by_side[side].append(entry)
    medians = {
        side: {
            "V": round(float(np.median([item["V"] for item in by_side[side]])), 6),
            "silhouette_term": round(float(np.median([item["silhouette_term"] for item in by_side[side]])), 6),
        }
        for side in SIDES
    }
    median_images = {}
    for side in SIDES:
        median_v = medians[side]["V"]
        closest = sorted(by_side[side], key=lambda item: (abs(item["V"] - median_v), item["V"]))[0]
        median_images[side] = {"file": closest["file"], "V": closest["V"]}
    before_v, after_v = medians["before"]["V"], medians["after"]["V"]
    if after_v < before_v:
        winner = "after"
    elif before_v < after_v:
        winner = "before"
    else:
        winner = "tie"
    before_sil, after_sil = medians["before"]["silhouette_term"], medians["after"]["silhouette_term"]
    payload = {
        "schema": "blendloop-generation-test-v1",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reference": str(REFERENCE.relative_to(REPO)),
        "blockout_before": "demo/showcase/run2/start.png",
        "blockout_after": "demo/showcase/run2/final.png",
        "protocol": "bench/generation_test/PROTOCOL.md",
        "settings_file": "bench/generation_test/out/settings.json",
        "metric": {
            "V": "verifier.score(Frame(rgb=image), Frame(rgb=reference)).V on the 256x256 center crop",
            "silhouette_term": "W_SIL * (1 - IoU(edge(image), edge(reference))) with edge magnitude > 0.1",
            "lower_is_better": True,
        },
        "n_per_side": N_PER_SIDE,
        "images": images,
        "medians": medians,
        "median_image_rule": "image closest to the side median V; ties go to the lower V",
        "median_images": median_images,
        "winner_by_median_V": winner,
        "winner_by_median_silhouette": (
            "after" if after_sil < before_sil else ("before" if before_sil < after_sil else "tie")
        ),
        "bias": (
            "The AFTER blockout came from BlendLoop run 2, which was tuned to lower the verifier V on this "
            "same reference image. This biases the test in favour of AFTER."
        ),
    }
    RESULT_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for item in images:
        print("%-10s V=%.4f silhouette=%.4f  (%s)" % (
            "%s_%d" % (item["side"], item["index"]), item["V"], item["silhouette_term"], item["file"]))
    print("median V: before=%.4f after=%.4f winner=%s" % (before_v, after_v, winner))
    print("median silhouette: before=%.4f after=%.4f winner=%s" % (
        before_sil, after_sil, payload["winner_by_median_silhouette"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
