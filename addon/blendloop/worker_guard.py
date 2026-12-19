"""Pure guard helpers shared by the Blender daemon and the test fake daemon.

No bpy import; importable from .venv and from inside Blender.
"""

import hashlib
import hmac
import os

TOKEN_ENV = "BLENDLOOP_WORKER_TOKEN"
NONCE_ENV = "BLENDLOOP_WORKER_NONCE"
OUT_DIR_ENV = "BLENDLOOP_OUT_DIR"

MAX_REQUEST_BYTES = 1024 * 1024
IDLE_TIMEOUT_S = 300.0
CONN_MAX_LIFETIME_S = 30.0
PARTIAL_READ_TIMEOUT_S = 15.0
CONNECTION_POLL_S = 0.5
MIN_DIMENSION = 16
MAX_DIMENSION = 2048
DEFAULT_DIMENSION = 256
MIN_SAMPLES = 1
MAX_SAMPLES = 1024
DEFAULT_SAMPLES = 8
MAX_PREFIX_LEN = 512
FORBIDDEN_PREFIX_CHARS = frozenset("*?[]\x00\n\r")


def tokens_match(expected, provided):
    """Constant-time token comparison; empty or non-string tokens never match."""
    if not isinstance(expected, str) or not expected:
        return False
    if not isinstance(provided, str):
        return False
    return hmac.compare_digest(expected, provided)


SERVER_PROOF_PREFIX = "server|"
CLIENT_PROOF_PREFIX = "client|"


def hmac_proof(token, message):
    """Hex HMAC-SHA256(token, message)."""
    return hmac.new(
        str(token).encode("utf-8"), str(message).encode("utf-8"), hashlib.sha256
    ).hexdigest()


def server_proof(token, challenge):
    """Daemon identity proof: domain-separated so it cannot be reflected by a client."""
    return hmac_proof(token, SERVER_PROOF_PREFIX + str(challenge))


def client_proof(token, challenge):
    """Client credential: domain-separated from the server's greeting proof."""
    return hmac_proof(token, CLIENT_PROOF_PREFIX + str(challenge))


def validate_out_prefix(prefix, root):
    """Resolve out_prefix and require it to stay inside the output root."""
    if not isinstance(prefix, str) or not prefix or len(prefix) > MAX_PREFIX_LEN:
        raise ValueError("invalid out_prefix")
    if any(ch in FORBIDDEN_PREFIX_CHARS for ch in prefix):
        raise ValueError("out_prefix contains forbidden characters")
    root_real = os.path.realpath(root)
    prefix_real = os.path.realpath(prefix)
    try:
        common = os.path.commonpath([root_real, prefix_real])
    except ValueError:
        raise ValueError("out_prefix outside output root")
    if common != root_real or prefix_real == root_real:
        raise ValueError("out_prefix outside output root")
    if os.path.basename(prefix_real) in ("", ".", ".."):
        raise ValueError("invalid out_prefix")
    if not os.path.isdir(os.path.dirname(prefix_real)):
        raise ValueError("out_prefix parent directory does not exist")
    return prefix_real


def clamp_int(value, low, high, name):
    """Coerce a request integer and clamp it into [low, high]."""
    if isinstance(value, bool):
        raise ValueError("%s must be an integer" % name)
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError("%s must be an integer" % name)
    return max(low, min(high, number))
