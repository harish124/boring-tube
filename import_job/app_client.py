"""Reads from the App's token-protected API (see catalog/api.py). Tests stub urlopen here."""
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)

# A slow host should fail the run, not hang it.
REQUEST_TIMEOUT_SECONDS = 30
# HTTP "Unauthorized": the token is missing, wrong or expired.
HTTP_UNAUTHORIZED = 401
# The only host allowed over plain http, so local testing needs no certificate.
PLAINTEXT_HOST = "localhost"
# Enough rejected rows in the error to diagnose without flooding the terminal.
REJECTED_SHOWN = 3


class AppError(Exception):
    """The App could not be reached or answered with something unusable."""


class UnauthorizedError(AppError):
    """The App answered 401: create a new Import token in admin."""


def validate_app_url(app_url: str) -> str:
    """The address without a trailing slash; raises AppError unless it is https or localhost."""
    parts = urlparse(app_url)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname == PLAINTEXT_HOST):
        raise AppError(f"refusing {app_url!r}: the Import token must travel over https (http only for {PLAINTEXT_HOST})")
    return app_url.rstrip("/")


class AppClient:
    def __init__(self, app_url: str, token: str):
        self.base_url, self.token = validate_app_url(app_url), token

    def get_json(self, path: str) -> dict:
        return self.call(path)

    def call(self, path: str, body: dict | None = None) -> dict:
        """GET, or POST of `body` as JSON; any failure raises AppError."""
        headers = {"Authorization": f"Bearer {self.token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.base_url + path, headers=headers,
                          data=None if body is None else json.dumps(body).encode())
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except HTTPError as exc:
            log.error("app answered %s for %s", exc.code, path)
            if exc.code == HTTP_UNAUTHORIZED:
                raise UnauthorizedError("the App answered 401: the Import token is invalid or expired; "
                                        "create a new one in admin") from exc
            raise AppError(f"the App answered {exc.code} for {path}") from exc
        except (URLError, OSError, ValueError) as exc:
            log.error("app request %s failed: %r", path, exc)
            raise AppError(f"the App could not be read at {path}: {exc!r}") from exc

    def fetch_categories(self) -> list[str]:
        return self.get_json("/api/categories/")["categories"]

    def fetch_known_ids(self) -> list[str]:
        """Known and parked ids, following the `next` cursor until it is null."""
        ids, cursor = [], ""
        while cursor is not None:
            page = self.get_json(f"/api/known-ids/?after={quote(cursor)}")
            ids += page["ids"]
            cursor = page["next"]
        return ids

    def upload(self, videos: list[dict], parked: list[dict]) -> None:
        """Send one batch; raises AppError if the App rejects any row, so the run stops."""
        answer = self.call("/api/videos/", {"videos": videos, "parked": parked})
        if answer["rejected"]:
            raise AppError(f"the App rejected rows: {answer['rejected'][:REJECTED_SHOWN]}")
