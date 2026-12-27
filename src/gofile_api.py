"""HTTP requests to GoFile, with the protections that avoid an IP ban.

It handles the rate limit, a rejected website token and a wrong system clock.
"""

from __future__ import annotations

import logging
from datetime import timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic, sleep, time
from typing import TYPE_CHECKING

import requests

from .config import (
    CLOCK_SKEW_FAIL_SEC,
    CLOCK_SKEW_WARN_SEC,
    HTTP_STATUS_TOO_MANY_REQUESTS,
    RATE_LIMIT_MAX_STREAK,
    RATE_LIMIT_PAUSE_SEC,
    WT_WINDOW_GUARD_SEC,
    WT_WINDOW_SEC,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

logger = logging.getLogger(__name__)


class FatalError(SystemExit):
    """Stop the whole program: going on would get the IP address banned."""


_lock = Lock()
_rate_limit_streak = 0
_clock_skew = 0.0  # Local clock minus GoFile clock, in seconds


def _note_server_time(headers: Mapping) -> None:
    """Measure the clock difference using the Date header of a GoFile response."""
    global _clock_skew  # noqa: PLW0603

    try:
        server_time = parsedate_to_datetime(headers.get("Date"))

    except (TypeError, ValueError):
        return

    if server_time.tzinfo is None:
        server_time = server_time.replace(tzinfo=timezone.utc)

    _clock_skew = time() - server_time.timestamp()
    logger.debug("Clock difference with GoFile: %.1fs", _clock_skew)
    if abs(_clock_skew) > CLOCK_SKEW_WARN_SEC:
        logging.warning("The system clock differs from GoFile by %ds", _clock_skew)


def wait_for_safe_window() -> None:
    """Wait until it is safe to sign a request.

    The website token depends on a time window: GoFile accepts the current and the
    previous one, never a future one.
    """
    if abs(_clock_skew) > CLOCK_SKEW_FAIL_SEC:
        message = (
            f"The system clock differs from GoFile by {_clock_skew:.0f}s: the website "
            "token would be invalid. Synchronize date and time."
        )
        raise FatalError(message)

    # Right after a new window starts, GoFile may still be in the previous one
    guard = WT_WINDOW_GUARD_SEC + max(_clock_skew, 0)
    elapsed = time() % WT_WINDOW_SEC
    if elapsed < guard:
        logging.warning("New token window, waiting %.0fs", guard - elapsed)
        sleep(guard - elapsed)


def _is_rate_limited(response: requests.Response, *, stream: bool) -> bool:
    """Check whether GoFile refused the request because of the rate limit."""
    if response.status_code == HTTP_STATUS_TOO_MANY_REQUESTS:
        return True

    # Reading the body of a streamed response would consume the file
    return not stream and _read_json(response).get("status") == "error-rateLimit"


def _read_json(response: requests.Response) -> dict:
    """Return the JSON body, or an empty dictionary if it is not a JSON object."""
    try:
        data = response.json()

    except ValueError:
        return {}

    return data if isinstance(data, dict) else {}


def send_request(
    method: str,
    url: str,
    make_headers: Callable[[], dict],
    *,
    stream: bool = False,
    timeout: float | tuple = 10,
) -> requests.Response:
    """Send a request, pausing and retrying when rate limited.

    The headers are built again at every attempt, since the website token expires.
    """
    global _rate_limit_streak  # noqa: PLW0603

    while True:
        headers = make_headers()
        logger.debug("-> %s %s", method, url)
        sent_at = monotonic()
        try:
            response = requests.request(
                method, url, headers=headers, stream=stream, timeout=timeout,
            )

        except requests.RequestException:
            logger.error("<- %s %s failed after %.1fs", method, url, monotonic() - sent_at)
            raise

        logger.debug(
            "<- HTTP %s in %.1fs from %s",
            response.status_code, monotonic() - sent_at, url,
        )

        with _lock:
            if not _is_rate_limited(response, stream=stream):
                _rate_limit_streak = 0
                return response

            _rate_limit_streak += 1
            streak = _rate_limit_streak

        response.close()
        if streak >= RATE_LIMIT_MAX_STREAK:
            message = f"{streak} rate limits in a row: stopping to avoid an IP ban."
            raise FatalError(message)

        logging.warning("Rate limited by GoFile, waiting %ds", RATE_LIMIT_PAUSE_SEC)
        sleep(RATE_LIMIT_PAUSE_SEC)


def call_api(method: str, url: str, make_headers: Callable[[], dict]) -> dict:
    """Call the GoFile API and return its JSON answer."""
    response = send_request(method, url, make_headers)
    _note_server_time(response.headers)
    data = _read_json(response)
    logger.debug("API status: %s", data.get("status", "(no JSON answer)"))

    if data.get("status") == "error-notPremium":
        message = (
            "GoFile rejected the website token (error-notPremium): stopping. The IP "
            "address may be banned for 1 hour, do not run again right away."
        )
        raise FatalError(message)

    return data
