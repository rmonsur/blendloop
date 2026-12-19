"""Fireworks Nexus model plug-in for BlenderGym's TaskSolver.

Own implementation modeled on the TaskSolver ``claude.py`` / ``gpt4v.py``
pattern (``prepare_payload`` / ``ask`` / ``rough_guess`` / ``run_once``).
``bench/setup_blendergym.sh`` copies this file into
``BlenderGym-Open/TaskSolver/tasksolver/fireworks.py`` and registers it in
``agent.py``. Nothing from BlenderGym is vendored here.

Model names accepted by ``vision_model`` in BlenderGym configs:
    ``fireworks`` or ``fireworks-auto``   -> API model ``auto`` (Nexus router)
    ``fireworks-<api-model-id>``          -> API model ``<api-model-id>``
    any other string                      -> passed through unchanged

The API key is read from the ``BLENDLOOP_FW_KEY`` environment variable (or a
``fireworks`` entry in the TaskSolver KeyChain). It is never hardcoded.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import List, Optional, Tuple, Union

from loguru import logger

from .common import ParsedAnswer, Question, TaskSpec
from .exceptions import GPTOutputParseException, GPTMaxTriesExceededException

FIREWORKS_ENDPOINT = "https://api.fireworks.ai/inference/v1/chat/completions"
API_KEY_ENV = "BLENDLOOP_FW_KEY"
REASONING_EFFORT_ENV = "BLENDLOOP_REASONING_EFFORT"
MODEL_PREFIX = "fireworks-"
AUTO_MODEL = "auto"
DEFAULT_MAX_TOKENS = 8000
DEFAULT_TIMEOUT_S = 180
MAX_RETRIES = 3
RETRY_BACKOFF_S = 5.0
RETRYABLE_STATUS = (429, 500, 502, 503, 504)
LENGTH_RETRIES = 2
ERROR_BODY_MAX_CHARS = 500
# data URI magic prefixes -> real mime type (TaskSolver labels PNG bytes as jpeg)
IMAGE_MAGIC_TO_MIME = (
    ("iVBORw0KGgo", "image/png"),
    ("/9j/", "image/jpeg"),
    ("R0lGOD", "image/gif"),
    ("UklGR", "image/webp"),
)


def resolve_api_key(api_key: Union[str, None]) -> str:
    """Resolve the Fireworks key from a KeyChain, a string, or the env var."""
    if api_key is not None and not isinstance(api_key, str):
        keys = getattr(api_key, "keys", {})
        if isinstance(keys, dict) and keys.get("fireworks"):
            return str(keys["fireworks"])
        api_key = None
    if isinstance(api_key, str) and api_key.strip():
        return api_key.strip()
    env_key = os.environ.get(API_KEY_ENV, "").strip()
    if not env_key:
        raise RuntimeError(
            "No Fireworks API key: set the {} environment variable.".format(API_KEY_ENV)
        )
    return env_key


def to_api_model(model: str) -> str:
    """Map a BlenderGym vision_model name to a Fireworks API model id."""
    if model in ("fireworks", "fireworks-" + AUTO_MODEL):
        return AUTO_MODEL
    if model.startswith(MODEL_PREFIX):
        return model[len(MODEL_PREFIX):]
    return model


def normalize_content_parts(parts: List[dict]) -> List[dict]:
    """Make Question.get_json() parts JSON-safe and give images real mimes."""
    cleaned = []
    for part in parts:
        part = dict(part)
        part.pop("image", None)  # drop the PIL.Image handle
        if part.get("type") == "image_url":
            url = part.get("image_url", {}).get("url", "")
            if url.startswith("data:") and "," in url:
                header, payload = url.split(",", 1)
                mime = "image/jpeg"
                for magic, real_mime in IMAGE_MAGIC_TO_MIME:
                    if payload.startswith(magic):
                        mime = real_mime
                        break
                part["image_url"] = {"url": "data:{};base64,{}".format(mime, payload)}
        cleaned.append(part)
    return cleaned


class FireworksModel(object):
    """TaskSolver visual interface backed by Fireworks Nexus chat completions."""

    def __init__(self, api_key: Union[str, object, None], task: TaskSpec, model: str = "fireworks"):
        self.api_key: str = resolve_api_key(api_key)
        self.task: TaskSpec = task
        self.model: str = model
        self.api_model: str = to_api_model(model)

    @staticmethod
    def prepare_payload(
        question: Question,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        verbose: bool = False,
        prepend: Optional[dict] = None,
        **kwargs,
    ) -> dict:
        """Build an OpenAI-compatible chat completions payload."""
        content = normalize_content_parts(question.get_json())
        messages: List[dict] = []
        if prepend is not None:
            messages.append(prepend)
        messages.append({"role": "user", "content": content})
        payload = {
            "messages": messages,
            "max_tokens": max_tokens,
        }
        effort = os.environ.get(REASONING_EFFORT_ENV, "").strip()
        if effort:
            payload["reasoning_effort"] = effort
        return payload

    def _post(self, body: dict) -> dict:
        """POST one chat completion to Fireworks with bounded retries."""
        data = json.dumps(body).encode("utf-8")
        headers = {
            "Authorization": "Bearer {}".format(self.api_key),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        last_error: Optional[Exception] = None
        for attempt in range(1, MAX_RETRIES + 1):
            request = urllib.request.Request(
                FIREWORKS_ENDPOINT, data=data, headers=headers, method="POST"
            )
            try:
                with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_S) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", errors="replace")[:ERROR_BODY_MAX_CHARS]
                last_error = RuntimeError(
                    "Fireworks HTTP {}: {}".format(error.code, detail)
                )
                if error.code not in RETRYABLE_STATUS or attempt == MAX_RETRIES:
                    raise last_error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = error
                if attempt == MAX_RETRIES:
                    raise
            logger.warning(
                "Fireworks request failed (attempt {}/{}), retrying: {}",
                attempt,
                MAX_RETRIES,
                last_error,
            )
            time.sleep(RETRY_BACKOFF_S * attempt)
        raise RuntimeError("Fireworks request failed: {}".format(last_error))

    def ask(self, payload: dict, n_choices: int = 1) -> Tuple[List[dict], List[dict]]:
        """Send a prepared payload; return (messages, metadata) lists."""
        body = dict(payload)
        body["model"] = self.api_model

        results: List[Optional[Tuple[dict, dict]]] = [None] * n_choices
        errors: List[Optional[BaseException]] = [None] * n_choices

        def worker(index: int) -> None:
            try:
                results[index] = self._complete(body)
            except BaseException as error:  # capture and re-raise on the caller thread
                errors[index] = error

        if n_choices > 1:
            threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_choices)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        else:
            worker(0)
        for error in errors:
            if error is not None:
                raise error
        messages: List[dict] = []
        metadata: List[dict] = []
        for index in range(n_choices):
            result = results[index]
            if result is None:
                raise RuntimeError("Fireworks worker {} returned no result".format(index))
            messages.append(result[0])
            metadata.append(result[1])
        return messages, metadata

    def _complete(self, body: dict) -> Tuple[dict, dict]:
        """POST once and normalize the response into (message, metadata)."""
        response = self._post(body)
        choices = response.get("choices") or []
        if not choices:
            raise RuntimeError("Fireworks response had no choices: {}".format(response))
        message = choices[0].get("message", {})
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        metadata = {
            "usage": response.get("usage", {}),
            "model": response.get("model"),
            "requested_model": self.api_model,
            "id": response.get("id"),
            "finish_reason": choices[0].get("finish_reason"),
        }
        logger.info(
            "Fireworks served model={} usage={}",
            metadata["model"],
            metadata["usage"],
        )
        return {"role": "assistant", "content": content or ""}, metadata

    def rough_guess(
        self,
        question: Question,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        verbose: bool = False,
        max_tries: int = 1,
        query_id: int = 0,
        **kwargs,
    ) -> Tuple[ParsedAnswer, dict, dict, dict]:
        """Query the model and parse its answer with the task's parser."""
        payload = self.prepare_payload(question, max_tokens=max_tokens, verbose=verbose)
        reattempt = 0
        length_retries = 0
        while True:
            messages, metadata = self.ask(payload)
            response = messages[0]
            meta = metadata[0]
            content = response.get("content") or ""
            if not content.strip() or meta.get("finish_reason") == "length":
                # Reasoning models can spend the whole budget before emitting
                # content; retry the same request before failing the parse.
                if length_retries < LENGTH_RETRIES:
                    length_retries += 1
                    logger.warning(
                        "Empty/truncated Fireworks reply (finish={}); retry {}/{}",
                        meta.get("finish_reason"), length_retries, LENGTH_RETRIES,
                    )
                    continue
            try:
                parsed = self.task.answer_type.parser(content)
            except GPTOutputParseException:
                reattempt += 1
                if reattempt > max_tries:
                    logger.error("max tries ({}) exceeded.", max_tries)
                    raise GPTMaxTriesExceededException
                logger.warning("Reattempt #{} querying Fireworks", reattempt)
                continue
            return parsed, response, meta, payload

    def run_once(
        self, question: Question, max_tokens: int = DEFAULT_MAX_TOKENS, **kwargs
    ) -> Tuple[ParsedAnswer, dict, dict, dict]:
        """Entry point used by BlenderGym's GeneralAgent.think."""
        first_question = self.task.first_question(question)
        return self.rough_guess(first_question, max_tokens=max_tokens, **kwargs)
