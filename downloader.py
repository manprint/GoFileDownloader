"""Downloader module for downloading files from GoFile.

Example usage:
    python3 gofile_downloader.py <album_url>
    python3 gofile_downloader.py <album_url> <password>
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import TYPE_CHECKING

from src.config import (
    DEFAULT_USAGE,
    DOWNLOAD_FOLDER,
    EXTENDED_HEADERS,
    LOCALE,
    MAX_WORKERS,
    PASSWORD_USAGE,
    parse_arguments,
)
from src.download_utils import save_file_with_progress
from src.execution_log import execution_log, record
from src.file_utils import create_download_directory, is_within, sanitize_name
from src.general_utils import clear_terminal
from src.gofile_api import call_api, send_request
from src.gofile_utils import (
    check_response_status,
    generate_content_url,
    get_account_token,
    get_content_id,
    is_unauthorized_redirect,
)
from src.managers.live_manager import LiveManager, initialize_managers
from src.website_token import generate_website_token

if TYPE_CHECKING:
    from argparse import Namespace

logger = logging.getLogger(__name__)
DEFAULT_DOWNLOAD_PATH = Path.cwd() / DOWNLOAD_FOLDER


class Downloader:
    """Class to handle downloading files from a specified URL in parallel.

    It manages the download process, including handling authentication, partial
    downloads, and error checking. This class supports resuming interrupted downloads,
    verifying file integrity, and organizing downloads into appropriate directories.
    """

    def __init__(
        self,
        url: str,
        live_manager: LiveManager,
        args: Namespace | None = None,
    ) -> None:
        """Initialize the downloader with the given parameters."""
        self.url = url
        self.live_manager = live_manager
        # Prefer the GOFILE_PASSWORD environment variable: a password given on the
        # command line is visible to other users on the machine via `ps`.
        self.password = (
            os.environ.get("GOFILE_PASSWORD")
            or (args.password if "password" in args else None)
        )
        self.max_workers = MAX_WORKERS
        self.token = get_account_token()
        self.max_size = args.download_max_size

        # Resolve now: a relative --custom-path would point elsewhere after the chdir below
        self.download_path = (
            Path(args.custom_path)
            if args.custom_path is not None
            else DEFAULT_DOWNLOAD_PATH
        ).resolve()
        created = not self.download_path.exists()
        self.download_path.mkdir(parents=True, exist_ok=True)

        # Refresh mode works in a private folder: nothing already on disk is skipped
        # or deleted
        self.refresh_mode = args.delete_downloaded_files
        self.created_path = self.download_path if created else None
        if self.refresh_mode:
            self.download_path = Path(
                tempfile.mkdtemp(prefix="refresh-", dir=self.download_path),
            )

        os.chdir(self.download_path)

    def download_item(self, current_task: int, file_info: tuple) -> None:
        """Download a single file."""
        filename = file_info["filename"]
        final_path = Path(file_info["download_path"]) / filename
        download_link = file_info["download_link"]

        # Never write outside the download folder, whatever the API returned
        if not is_within(final_path, self.download_path):
            record("failed", filename)
            self.live_manager.update_log(
                event="Refused download",
                details=f"{filename} would be saved outside the download folder.",
            )
            return

        # Skip file if it already exists and is not empty
        if Path(final_path).exists():
            record("skipped")
            self.live_manager.update_log(
                event="Skipped download",
                details=f"{filename} has already been downloaded.",
            )
            return

        # Perform the download and handle possible errors
        logger.info("Downloading %s", filename)
        with send_request(
            "GET",
            download_link,
            lambda: self._prepare_headers(url=download_link),
            stream=True,
            timeout=(10, 30),
        ) as response:
            logger.debug(
                "%s: HTTP %s, Content-Length %s, from %s",
                filename, response.status_code,
                response.headers.get("Content-Length"), response.url,
            )
            if not check_response_status(response, filename):
                record("failed", filename)
                return

            if is_unauthorized_redirect(response.url):
                record("failed", filename)
                self.live_manager.update_log(
                    event="Failed download",
                    details=f"GoFile did not authorize the download of {filename}.",
                )
                return

            task_id = self.live_manager.add_task(current_task=current_task)

            if self.max_size is None:
                save_file_with_progress(
                    response, final_path, task_id, self.live_manager,
                )
                record("downloaded")
                return

            # A truncated file must not be taken for a complete one by the next run
            short_name = filename.encode()[:250].decode(errors="ignore")
            part_path = final_path.with_name(f"{short_name}.part")
            truncated = save_file_with_progress(
                response, part_path, task_id, self.live_manager, self.max_size,
            )
            record("downloaded")
            if truncated:
                record("truncated")
            else:
                part_path.replace(final_path)

    def run_in_parallel(self, content_directory: str, files_info: tuple) -> None:
        """Execute the file downloads in parallel."""
        os.chdir(content_directory)

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(self.download_item, current_task, item_info): item_info
                for current_task, item_info in enumerate(files_info)
            }

            # SystemExit raised in a thread does not stop the program by itself
            for future in as_completed(futures):
                error = future.exception()
                if isinstance(error, SystemExit):
                    executor.shutdown(cancel_futures=True)
                    raise error

                # Without this, errors in a thread would be silently lost
                if error is not None:
                    name = futures[future]["filename"]
                    record("failed", name)
                    logger.error(
                        "Download of %s failed: %r", name, error, exc_info=error,
                    )

        os.chdir(self.download_path)

    def _prepare_headers(
        self,
        url: str | None = None,
        *,
        include_auth: bool = False,
    ) -> dict:
        """Prepare the HTTP headers for the request."""
        # Base headers common for all requests. Copy them: this runs in several
        # threads, and editing the shared dict leaked the auth headers into every
        # later request.
        headers = dict(EXTENDED_HEADERS)

        # Add authentication headers if required
        if include_auth:
            headers["Authorization"] = f"Bearer {self.token}"
            headers["X-Website-Token"] = generate_website_token(self.token)
            headers["X-BL"] = LOCALE

        else:
            # Add Referer and Origin headers if URL is provided
            if url:
                adjusted_url = url + ("/" if not url.endswith("/") else "")
                headers["Referer"] = adjusted_url
                headers["Origin"] = url

            # Add Cookie header when URL is not needed
            headers["Cookie"] = f"accountToken={self.token}"

        return headers

    def _fetch_content(self, identifier: str, password: str | None) -> dict | None:
        """Get a file or a folder, reading all the pages of the folder."""
        content = None
        page = 1

        while True:
            content_url = generate_content_url(identifier, password=password, page=page)
            response = call_api(
                "GET",
                content_url,
                lambda: self._prepare_headers(include_auth=True),
            )
            if response.get("status") != "ok":
                self.live_manager.update_log(
                    event="Failed request",
                    details=f"Failed to get a link as response from {content_url}.",
                )
                # Keep the pages already read, if any
                return content

            data = response["data"]
            children = data.get("children") or {}
            logger.info(
                "Read %s page %d: type=%s name=%s items=%d hasNextPage=%s canAccess=%s",
                identifier, page, data.get("type"), data.get("name"), len(children),
                response.get("metadata", {}).get("hasNextPage"), data.get("canAccess"),
            )
            if content is None:
                content = data
                new_children = bool(children)
            else:
                new_children = not children.keys() <= content["children"].keys()
                content["children"].update(children)

            # A page without new items ends the reading: never loop forever
            has_next_page = response.get("metadata", {}).get("hasNextPage")
            if not has_next_page or not new_children:
                return content

            page += 1

    def parse_links(
        self,
        identifier: str,
        files_info: tuple,
        password: str | None = None,
    ) -> None:
        """Parse the URL for file links and populates a list with file information."""

        def append_file_info(files_info: tuple, data: dict) -> None:
            record("found")
            logger.info(
                "Found file %s, %s bytes, %s downloads so far",
                data["name"], data.get("size"), data.get("downloadCount"),
            )
            files_info.append(
                {
                    "download_path": str(Path.cwd()),
                    "filename": sanitize_name(data["name"]),
                    "download_link": data["link"],
                },
            )

        def check_password(data: dict) -> bool:
            password_exists = "password" in data
            password_status_ok = data.get("passwordStatus") == "passwordOk"
            return password_exists and not password_status_ok

        data = self._fetch_content(identifier, password)
        if data is None:
            return

        if check_password(data):
            self.live_manager.update_log(
                event="Missing password",
                details="The URL requires a valid password. "
                "Please provide one to proceed.",
            )
            return

        # Handle folder
        if data["type"] == "folder":
            folder_name = sanitize_name(data["name"])
            create_download_directory(folder_name)
            os.chdir(folder_name)

            for child_id in data["children"]:
                child = data["children"][child_id]

                if child["type"] == "folder":
                    self.parse_links(child["id"], files_info, password)
                else:
                    append_file_info(files_info, child)

            os.chdir(os.path.pardir)

        # Handle file
        else:
            append_file_info(files_info, data)

    def initialize_download(self) -> None:
        """Initialize the download process."""
        content_id = get_content_id(self.url)
        content_directory = self.download_path / content_id
        create_download_directory(content_directory)

        files_info = []
        hashed_password = (
            hashlib.sha256(self.password.encode()).hexdigest()
            if self.password
            else self.password
        )
        self.parse_links(content_id, files_info, hashed_password)

        logger.info("Listing finished: %d files", len(files_info))
        if not files_info:
            logger.error("No file to download in %s", self.url)

        # Remove the root content directory if there's no file or subdirectory.
        if not os.listdir(content_directory) and not files_info:
            Path(content_directory).rmdir()
            return

        self.live_manager.add_overall_task(
            description=content_id,
            num_tasks=len(files_info),
        )
        self.run_in_parallel(content_directory, files_info)

    def delete_downloaded_files(self) -> None:
        """Delete what has been downloaded in refresh mode."""
        if not self.refresh_mode:
            return

        logger.info("Deleting %s", self.download_path)
        shutil.rmtree(self.download_path, ignore_errors=True)
        if self.download_path.exists():
            logging.error("Cannot delete %s", self.download_path)
            return

        # Remove the download folder too, if this run created it
        if self.created_path and not any(self.created_path.iterdir()):
            self.created_path.rmdir()

        self.live_manager.update_log(
            event="Deleted files",
            details="The downloaded files have been deleted.",
        )


def handle_download_process(
    url: str,
    live_manager: LiveManager,
    args: Namespace | None = None,
) -> None:
    """Handle the process of downloading content from a specified URL."""
    if url is None:
        logging.error(
            "Default usage: %s\nPassword usage: %s\n",
            DEFAULT_USAGE,
            PASSWORD_USAGE,
        )
        sys.exit(1)

    logger.info("==== URL: %s ====", url)
    initial_directory = Path.cwd()
    downloader = Downloader(url=url, live_manager=live_manager, args=args)

    try:
        downloader.initialize_download()

    finally:
        os.chdir(initial_directory)
        downloader.delete_downloaded_files()


def main() -> None:
    """Process command-line arguments to download an album from a specified URL."""
    clear_terminal()
    args = parse_arguments()
    live_manager = initialize_managers()

    try:
        with execution_log(args), live_manager.live:
            handle_download_process(args.url, live_manager, args=args)
            live_manager.stop()

    except KeyboardInterrupt:
        sys.exit(1)


if __name__ == "__main__":
    main()
