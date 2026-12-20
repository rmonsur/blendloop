"""Prompt building for BlendLoop's VLM rounds (spec 5.7). Pure stdlib, no bpy.

Cache-friendly prefix order:
    msg 0 system: versioned role + DSL schema + conventions + examples (hashed)
    msg 1 user:   static scene JSON + reference image (data URI)
    msg 2+ user:  per-round render + signed residual heatmap + quadrant JSON + history
"""

import base64
import hashlib
import json
import os
from typing import Any, Dict, List, Optional, Tuple

SYSTEM_PROMPT_FILENAME = "generator_system.md"
EXAMPLES_DIRNAME = "examples"
MAX_HISTORY_ITEMS = 3
REPEAT_GUARD_NOTE = (
    "Edits are absolute against the start scene. Do not resubmit any candidate "
    "listed in the last round result (accepted_new_best, rejected, duplicate, "
    "no_change, failed); propose a different edit set relative to the current best."
)
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))


def resolve_prompts_dir(package_dir=None):
    """Prefer prompts bundled inside the add-on package, else the repo-root prompts/."""
    pkg = package_dir or _PACKAGE_DIR
    candidates = [
        os.path.join(pkg, "prompts"),
        os.path.join(os.path.dirname(os.path.dirname(pkg)), "prompts"),
    ]
    for candidate in candidates:
        if os.path.isfile(os.path.join(candidate, SYSTEM_PROMPT_FILENAME)):
            return candidate
    return candidates[-1]


DEFAULT_PROMPTS_DIR = resolve_prompts_dir()


def text_part(text: str) -> Dict[str, Any]:
    return {"type": "text", "text": text}


def image_part(data_uri: str) -> Dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": data_uri}}


def image_bytes_data_uri(data: bytes, mime: str = "image/jpeg") -> str:
    encoded = base64.b64encode(data).decode("ascii")
    return "data:%s;base64,%s" % (mime, encoded)


def image_file_data_uri(path: str) -> str:
    with open(path, "rb") as handle:
        data = handle.read()
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    return image_bytes_data_uri(data, mime)


def load_system_prompt(prompts_dir: Optional[str] = None) -> Tuple[str, str]:
    """Load generator_system.md + examples/*.md -> (static prefix text, sha256)."""
    root = prompts_dir or DEFAULT_PROMPTS_DIR
    chunks: List[str] = []
    with open(os.path.join(root, SYSTEM_PROMPT_FILENAME), "r", encoding="utf-8") as handle:
        chunks.append(handle.read().strip())
    examples_dir = os.path.join(root, EXAMPLES_DIRNAME)
    if os.path.isdir(examples_dir):
        for name in sorted(os.listdir(examples_dir)):
            if name.endswith(".md"):
                with open(os.path.join(examples_dir, name), "r", encoding="utf-8") as handle:
                    chunks.append(handle.read().strip())
    text = "\n\n".join(chunks) + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text, digest


def _box_to_dict(box: Any) -> Optional[Dict[str, Any]]:
    if isinstance(box, dict):
        data = box
    else:
        data = {
            "object": getattr(box, "object", None),
            "u0": getattr(box, "u0", None),
            "v0": getattr(box, "v0", None),
            "u1": getattr(box, "u1", None),
            "v1": getattr(box, "v1", None),
            "quadrant": getattr(box, "quadrant", None),
        }
    if data.get("u0") is None or data.get("object") is None:
        return None
    return {
        "object": data["object"],
        "u0": round(float(data["u0"]), 4),
        "v0": round(float(data["v0"]), 4),
        "u1": round(float(data["u1"]), 4),
        "v1": round(float(data["v1"]), 4),
        "quadrant": data.get("quadrant"),
    }


def build_prefix(
    system_text: str,
    scene_dict: Dict[str, Any],
    reference_image_uri: str,
    task_text: Optional[str] = None,
    boxes: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Static prefix shared by every round of a run (kept byte-identical)."""
    static_parts: List[Dict[str, Any]] = []
    if task_text:
        static_parts.append(text_part("TASK: %s" % task_text))
    scene = dict(scene_dict)
    if boxes is not None:
        scene["projected_boxes"] = [
            item for item in (_box_to_dict(box) for box in boxes) if item is not None
        ]
    scene_json = json.dumps(scene, separators=(",", ":"), sort_keys=True)
    static_parts.append(text_part("SCENE STATE (JSON):\n%s" % scene_json))
    static_parts.append(image_part(reference_image_uri))
    return {
        "system": system_text,
        "static_user": static_parts,
        "system_hash": hashlib.sha256(system_text.encode("utf-8")).hexdigest(),
    }


def make_round_message(
    round_idx: int,
    candidate_render_uri: str,
    heatmap_uri: str,
    quadrant_errors: Dict[str, Any],
    top_history: Optional[List[Dict[str, Any]]] = None,
    note: Optional[str] = None,
    last_round: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Dynamic per-round user message appended after the static prefix."""
    history = list(top_history or [])[-MAX_HISTORY_ITEMS:]
    header = "ROUND %d\nQuadrant errors (JSON): %s\nTop-%d history (JSON): %s" % (
        int(round_idx),
        json.dumps(quadrant_errors or {}, separators=(",", ":"), sort_keys=True),
        MAX_HISTORY_ITEMS,
        json.dumps(history, separators=(",", ":"), sort_keys=True),
    )
    if last_round:
        header += "\nLast round candidates (JSON): %s" % json.dumps(
            list(last_round), separators=(",", ":"), sort_keys=True
        )
        note = REPEAT_GUARD_NOTE if note is None else "%s %s" % (note, REPEAT_GUARD_NOTE)
    if note:
        header += "\nNOTE: %s" % note
    return {
        "role": "user",
        "content": [
            text_part(header),
            text_part("Current best candidate render:"),
            image_part(candidate_render_uri),
            text_part(
                "Signed spatial residual heatmap (red = reference brighter, "
                "blue = candidate brighter, grey = matched):"
            ),
            image_part(heatmap_uri),
        ],
    }


def correction_message(error_text: str) -> Dict[str, Any]:
    """User message fed back after an invalid JSON or DSL validation failure."""
    return {
        "role": "user",
        "content": [
            text_part(
                "Your previous reply was rejected: %s\n"
                'Reply again with strict JSON only, matching the schema (a single object '
                'with a "candidates" array of 4 items).' % error_text
            )
        ],
    }
