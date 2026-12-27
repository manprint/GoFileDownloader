"""Utilities for handling file downloads with progress tracking."""

import logging
from pathlib import Path
from time import monotonic

from requests import Response

from src.managers.progress_manager import ProgressManager

from .config import LARGE_FILE_CHUNK_SIZE, PROGRESS_LOG_SEC, THRESHOLDS

logger = logging.getLogger(__name__)


def get_chunk_size(file_size: int) -> int:
    """Determine the optimal chunk size based on the file size."""
    for threshold, chunk_size in THRESHOLDS:
        if file_size < threshold:
            return chunk_size

    return LARGE_FILE_CHUNK_SIZE


def save_file_with_progress(
    response: Response,
    download_path: str,
    task: int,
    progress_manager: ProgressManager,
    max_size: int | None = None,
) -> bool:
    """Save the file from the response to the specified path.

    Stop after `max_size` bytes, if given. Return True if the file was truncated.
    """
    file_size = int(response.headers.get("Content-Length", -1))
    if file_size == -1:
        logging.exception("Content length not provided in response headers")

    chunk_size = get_chunk_size(file_size)
    total_downloaded = 0
    truncated = False
    expected_size = file_size if max_size is None else min(file_size, max_size)

    logged_at = monotonic()
    with Path(download_path).open("wb") as file:
        for chunk in response.iter_content(chunk_size=chunk_size):
            if chunk is not None:
                if max_size is not None and total_downloaded + len(chunk) > max_size:
                    chunk = chunk[: max_size - total_downloaded]  # noqa: PLW2901
                    truncated = True

                file.write(chunk)
                total_downloaded += len(chunk)
                completed = (total_downloaded / expected_size) * 100
                progress_manager.update_task(task, completed=completed)

                # Heartbeat: shows where a slow or stuck download stopped
                if monotonic() - logged_at > PROGRESS_LOG_SEC:
                    logged_at = monotonic()
                    logger.debug(
                        "%s: %d of %d bytes",
                        Path(download_path).name, total_downloaded, expected_size,
                    )

                # Stop as soon as the limit is reached: another update would count
                # the finished task twice in the progress bar
                if max_size is not None and total_downloaded >= max_size:
                    truncated = truncated or file_size != total_downloaded
                    break

    if total_downloaded < expected_size:
        message = f"incomplete download: {total_downloaded} of {expected_size} bytes"
        raise OSError(message)

    logger.info("%s: saved %d bytes", Path(download_path).name, total_downloaded)
    return truncated
