"""Module that provides utility functions for interacting with the GoFile API."""

from __future__ import annotations

import logging
import sys
from urllib.parse import urlencode, urlsplit

import requests

from .config import (
    COMMON_HEADERS,
    GOFILE_API,
    GOFILE_API_ACCOUNTS,
    HTTP_STATUS_OK,
    LIST_PAGE_SIZE,
)
from .execution_log import mask
from .gofile_api import call_api


def get_content_id(url: str) -> str | None:
    """Extract and returns the content ID from a GoFile URL."""
    try:
        if url.rstrip("/").split("/")[-2] != "d":
            logging.error("Missing ID for URL: %s", url)
            return None

        return url.rstrip("/").split("/")[-1]

    except IndexError:
        logging.exception("%s is not a valid GoFile URL", url)
        return None


def generate_content_url(
    content_id: str, password: str | None = None, page: int = 1,
) -> str:
    """Generate a URL for accessing content, optionally including a password."""
    base_url = (
        f"{GOFILE_API}/contents/{content_id}"
        "?cache=true&sortField=createTime&sortDirection=1"
        f"&page={page}&pageSize={LIST_PAGE_SIZE}"
    )

    # Only add the password if it's provided
    query_params = {}
    if password:
        query_params["password"] = password

    # If there are additional query parameters, append them
    if query_params:
        return f"{base_url}&{urlencode(query_params)}"

    return base_url


def check_response_status(response: requests.Response, filename: str) -> bool:
    """Check if the server response is valid based on status codes."""
    response_is_invalid = (
        response.status_code in (403, 404, 405, 500)
        or response.status_code != HTTP_STATUS_OK
    )

    if response_is_invalid:
        logging.error(
            "Invalid response for %s. Status code: %s",
            filename,
            response.status_code,
        )
        return False

    return True


def is_unauthorized_redirect(url: str) -> bool:
    """Check whether a download ended on the web page of the file.

    Without authorization GoFile does not return an error: it redirects to
    https://gofile.io/d/<id>, whose HTML must not be saved as the file.
    """
    parts = urlsplit(url)
    return parts.hostname in ("gofile.io", "www.gofile.io") or parts.path.startswith(
        "/d/",
    )


def get_account_token() -> str:
    """Retrieve the access token for the created account."""
    logging.getLogger(__name__).info("Creating a guest account")
    account_response = call_api("POST", GOFILE_API_ACCOUNTS, lambda: COMMON_HEADERS)

    if account_response.get("status") != "ok":
        logging.error("Account creation failed: %s", account_response.get("status"))
        sys.exit(1)

    token = account_response["data"]["token"]
    logging.getLogger(__name__).info("Guest account created, token %s", mask(token))
    return token
