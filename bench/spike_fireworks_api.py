"""One-off Fireworks Nexus API probe for Spike B.

Checks, using the OpenAI-compatible Fireworks endpoint:
  (a) response_format with a JSON schema on model "auto",
  (b) whether usage.prompt_tokens_details.cached_tokens is reported,
  (c) whether a two-image input still works together with response_format.

The API key is read from the BLENDLOOP_FW_KEY environment variable only and
is never printed or written to disk.

Usage:
    BLENDLOOP_FW_KEY=... .venv/bin/python bench/spike_fireworks_api.py
"""

import base64
import io
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"
API_KEY_ENV = "BLENDLOOP_FW_KEY"
MODEL = "auto"
TIMEOUT_S = 120
IMAGE_SIZE = 64

EDIT_SCHEMA = {
    "name": "blendloop_candidates",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "dx": {"type": "number"},
                        "dy": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["dx", "dy", "reason"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["candidates"],
        "additionalProperties": False,
    },
}


def make_png_data_uri(color: Tuple[int, int, int], label: int) -> str:
    """Create a small solid PNG in memory and return a data URI."""
    from PIL import Image

    image = Image.new("RGB", (IMAGE_SIZE, IMAGE_SIZE), color)
    image.putpixel((label % IMAGE_SIZE, label % IMAGE_SIZE), (255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/png;base64,{}".format(encoded)


def build_messages(image_count: int) -> List[dict]:
    parts: List[dict] = [
        {
            "type": "text",
            "text": (
                "You see a reference image and a candidate render. "
                "Return one candidate edit as JSON with numeric dx, dy and a reason."
            ),
        }
    ]
    colors = [(200, 40, 40), (40, 40, 200)]
    for index in range(image_count):
        parts.append(
            {"type": "image_url", "image_url": {"url": make_png_data_uri(colors[index], index)}}
        )
    return [{"role": "user", "content": parts}]


def post(api_key: str, body: dict) -> Tuple[Optional[int], Optional[dict], str]:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        ENDPOINT,
        data=data,
        headers={
            "Authorization": "Bearer {}".format(api_key),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw), raw
    except urllib.error.HTTPError as error:
        return error.code, None, error.read().decode("utf-8", errors="replace")


def summarize(status: Optional[int], payload: Optional[dict], raw: str) -> Dict[str, object]:
    summary: Dict[str, object] = {"http_status": status}
    if payload is None:
        summary["error_body"] = raw[:1000]
        return summary
    choices = payload.get("choices") or []
    message = (choices[0].get("message") or {}) if choices else {}
    usage = payload.get("usage") or {}
    prompt_details = usage.get("prompt_tokens_details")
    summary["response_model"] = payload.get("model")
    summary["finish_reason"] = choices[0].get("finish_reason") if choices else None
    summary["content"] = message.get("content")
    summary["usage"] = usage
    summary["has_prompt_tokens_details"] = prompt_details is not None
    summary["cached_tokens"] = (
        prompt_details.get("cached_tokens") if isinstance(prompt_details, dict) else None
    )
    return summary


def run_case(api_key: str, name: str, image_count: int, response_format: Optional[dict]) -> dict:
    body: Dict[str, object] = {
        "model": MODEL,
        "messages": build_messages(image_count),
        "max_tokens": 2048,
    }
    if response_format is not None:
        body["response_format"] = response_format
    status, payload, raw = post(api_key, body)
    summary = summarize(status, payload, raw)
    print("=== {} ===".format(name))
    print(json.dumps(summary, indent=2))
    return {"name": name, "request_has_response_format": response_format is not None,
            "image_count": image_count, "result": summary}


def main() -> int:
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_key:
        print("error: {} is not set; refusing to run".format(API_KEY_ENV), file=sys.stderr)
        return 2

    results = []
    json_schema_format = {"type": "json_schema", "json_schema": EDIT_SCHEMA}
    # (a) + (c): two images with a JSON-schema response_format.
    results.append(run_case(api_key, "two_images_json_schema", 2, json_schema_format))
    # (b): repeat the exact same request to look for prompt cache hits.
    results.append(run_case(api_key, "two_images_json_schema_repeat", 2, json_schema_format))
    # (c) control: single image with the same response_format.
    results.append(run_case(api_key, "one_image_json_schema", 1, json_schema_format))
    # Fallback probe: json_object mode, in case json_schema is rejected.
    results.append(
        run_case(api_key, "two_images_json_object", 2, {"type": "json_object"})
    )
    # Control: no response_format at all.
    results.append(run_case(api_key, "two_images_no_response_format", 2, None))

    output_path = os.path.join(os.path.dirname(__file__), "spike_fireworks_api_results.json")
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=2)
    print("saved {}".format(output_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
