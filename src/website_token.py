"""Generate the X-Website-Token using GoFile's own web script.

GoFile rotates the secret used to sign the requests, and an invalid signature gets the
IP address banned. Instead of copying the secret into this project, the script served by
gofile.io is downloaded and its `generateWT` function is run inside an isolated V8
engine, which has no access to the filesystem or to the network.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sys
from time import monotonic

import requests
from py_mini_racer import MiniRacer

from .config import (
    COMMON_HEADERS,
    GOFILE_WT_SCRIPT,
    LOCALE,
    USER_AGENT,
    WT_SCRIPT_MAX_AGE_SEC,
)
from .gofile_api import wait_for_safe_window

logger = logging.getLogger(__name__)

# Limits for the execution of the remote script
JS_TIMEOUT_SEC = 10
JS_MAX_MEMORY = 128 * 1024 * 1024

# The only browser objects the script reads. They must match the headers we send.
BROWSER_STUB = "var navigator = " + json.dumps(
    {"userAgent": USER_AGENT, "language": LOCALE},
)

_engine: MiniRacer | None = None
_loaded_at = 0.0


def _load_engine() -> MiniRacer:
    """Download the GoFile script and load it into a new JavaScript engine."""
    logger.info("Downloading the token generator: %s", GOFILE_WT_SCRIPT)
    response = requests.get(GOFILE_WT_SCRIPT, headers=COMMON_HEADERS, timeout=10)
    response.raise_for_status()
    logger.info(
        "Token generator: %d bytes, sha256 %s",
        len(response.content), hashlib.sha256(response.content).hexdigest()[:12],
    )

    engine = MiniRacer()
    for source in (BROWSER_STUB, response.text):
        engine.eval(source, timeout_sec=JS_TIMEOUT_SEC, max_memory=JS_MAX_MEMORY)

    return engine


def generate_website_token(account_token: str) -> str:
    """Generate the dynamic X-Website-Token.

    Exits on any failure: sending a wrong token would get the IP address banned.
    """
    global _engine, _loaded_at  # noqa: PLW0603

    wait_for_safe_window()

    try:
        # Reload from time to time, so a long session never uses a retired secret
        if _engine is None or monotonic() - _loaded_at > WT_SCRIPT_MAX_AGE_SEC:
            _engine = _load_engine()
            _loaded_at = monotonic()

        logger.debug("Running generateWT")
        website_token = _engine.call(
            "generateWT",
            account_token,
            timeout_sec=JS_TIMEOUT_SEC,
            max_memory=JS_MAX_MEMORY,
        )

    # The engine raises several unrelated exception types
    except Exception:
        logging.exception("Cannot generate the website token from %s", GOFILE_WT_SCRIPT)
        sys.exit(1)

    if not (
        isinstance(website_token, str)
        and re.fullmatch(r"[0-9a-f]{64}", website_token)
    ):
        logging.error("Unexpected website token, GoFile may have changed its script")
        sys.exit(1)

    logger.debug("Website token generated")
    return website_token
