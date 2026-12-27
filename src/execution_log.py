"""Detailed log of every execution, saved in logs/executions-<date>_<time>.log.

Every step is written before and after it happens, so when the program fails or hangs
the last lines of the file show where. Tokens and passwords are never written.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

from .config import LOG_FOLDER
from .version import get_version_string

if TYPE_CHECKING:
    from argparse import Namespace
    from collections.abc import Iterator

logger = logging.getLogger(__name__)

SECRETS = re.compile(r"(password=|accountToken=|Bearer )[^&;\s'\"]+")

_lock = Lock()
_stats = Counter()
_errors: list[str] = []
_failed_files: list[str] = []


def mask(secret: str) -> str:
    """Hide a secret, keeping just enough to tell two of them apart."""
    return f"{secret[:4]}…({len(secret)} chars)"


def record(outcome: str, filename: str | None = None) -> None:
    """Count a file for the final summary, keeping the names of the failed ones."""
    with _lock:
        _stats[outcome] += 1
        if outcome == "failed":
            _failed_files.append(filename)


class _RedactingFormatter(logging.Formatter):
    """Remove secrets from messages and tracebacks."""

    def format(self, log_record: logging.LogRecord) -> str:
        return SECRETS.sub(r"\1***", super().format(log_record))


class _ConsoleHandler(logging.Handler):
    """Show warnings and errors on screen, as before the log file was added."""

    def emit(self, log_record: logging.LogRecord) -> None:
        # Events of the live table are already on screen
        if not getattr(log_record, "ui", False):
            # sys.stderr is read every time, since the live display replaces it
            print(self.format(log_record), file=sys.stderr)  # noqa: T201


class _ErrorCollector(logging.Handler):
    """Keep the errors, to list them again in the final summary."""

    def emit(self, log_record: logging.LogRecord) -> None:
        _errors.append(SECRETS.sub(r"\1***", log_record.getMessage()))


def _log_summary(outcome: str, started_at: float) -> None:
    """Write the final result of the execution."""
    logger.info("==== SUMMARY ====")
    logger.info(
        "Files found: %d | downloaded: %d (truncated: %d) | skipped: %d | failed: %d",
        _stats["found"],
        _stats["downloaded"],
        _stats["truncated"],
        _stats["skipped"],
        _stats["failed"],
    )
    for filename in _failed_files:
        logger.info("Failed file: %s", filename)

    for number, error in enumerate(list(_errors), start=1):
        logger.info("Error %d: %s", number, error)

    logger.info("Duration: %.1fs", monotonic() - started_at)
    logger.info("==== RESULT: %s ====", outcome)


@contextmanager
def execution_log(args: Namespace) -> Iterator[Path]:
    """Record the whole execution in its own log file."""
    # wrapper.sh chooses the name, to know which log to read at the end
    started = datetime.now(tz=timezone.utc).astimezone()
    path = Path(
        os.environ.get("EXECUTION_LOG")
        or Path.cwd() / LOG_FOLDER / f"executions-{started:%Y-%m-%d_%H-%M-%S}.log",
    )
    path.parent.mkdir(parents=True, exist_ok=True)

    file_handler = logging.FileHandler(path, encoding="utf-8")
    file_handler.setFormatter(
        _RedactingFormatter(
            "%(asctime)s %(levelname)-8s [%(threadName)s] %(message)s",
        ),
    )
    console_handler = _ConsoleHandler(logging.WARNING)
    console_handler.setFormatter(_RedactingFormatter("%(levelname)s: %(message)s"))
    handlers = [file_handler, console_handler, _ErrorCollector(logging.ERROR)]

    root = logging.getLogger()
    previous_level = root.level
    root.setLevel(logging.DEBUG)
    # urllib3 would log the query string, password hash included
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    for handler in handlers:
        root.addHandler(handler)

    _stats.clear()
    _errors.clear()
    _failed_files.clear()
    started_at = monotonic()
    logger.info("==== RUN START: %s ====", get_version_string())
    logger.info("Python %s on %s", platform.python_version(), platform.platform())
    logger.info(
        "Options: url=%s, password given: %s, max_size=%s delete_after=%s custom_path=%s",
        getattr(args, "url", "(from URLs.txt)"),
        "yes" if getattr(args, "password", None) else "no",
        args.download_max_size,
        args.delete_downloaded_files,
        args.custom_path,
    )

    outcome = "CRASHED"
    try:
        yield path
        outcome = "COMPLETED WITH ERRORS" if _errors else "OK"

    except KeyboardInterrupt:
        outcome = "INTERRUPTED BY THE USER"
        raise

    except SystemExit as error:
        outcome = f"ABORTED (exit: {error.code})"
        raise

    except BaseException:
        logger.exception("Unexpected error")
        raise

    finally:
        _log_summary(outcome, started_at)
        for handler in handlers:
            root.removeHandler(handler)
            handler.close()
        root.setLevel(previous_level)
        print(f"Result: {outcome}. Log: {path}")  # noqa: T201
