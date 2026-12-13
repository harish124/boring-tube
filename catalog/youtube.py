"""Narrow YouTube client: one videos.list call per batch of ids; search.list is never used."""
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import urlopen

from django.core.exceptions import ImproperlyConfigured

log = logging.getLogger(__name__)

API_KEY_ENV = "YOUTUBE_API_KEY"
VIDEOS_LIST_URL = "https://www.googleapis.com/youtube/v3/videos"
# videos.list accepts at most 50 ids per call.
MAX_IDS_PER_CALL = 50
REQUEST_TIMEOUT_SECONDS = 10
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
DURATION_RE = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtube-nocookie.com", "www.youtube-nocookie.com"}
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
HOURS_PER_DAY = 24
# publishedAt is an ISO timestamp; its first 10 characters are the YYYY-MM-DD date.
ISO_DATE_LENGTH = 10


class YouTubeError(Exception):
    """YouTube could not be reached or answered with something unusable."""


@dataclass(frozen=True)
class VideoDetails:
    title: str
    description: str
    duration_seconds: int
    views: int
    likes: int
    uploaded_at: date
    embeddable: bool


def _seconds(iso_duration: str) -> int:
    days, hours, minutes, seconds = (int(part or 0) for part in DURATION_RE.match(iso_duration).groups())
    return (days * HOURS_PER_DAY + hours) * SECONDS_PER_HOUR + minutes * SECONDS_PER_MINUTE + seconds


def _request_items(ids: list[str]) -> list[dict]:
    """The raw `items` of one videos.list call for ids."""
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise ImproperlyConfigured(f"{API_KEY_ENV} is not set")
    query = urlencode({
        "part": "snippet,contentDetails,statistics,status",
        "id": ",".join(ids),
        "maxResults": MAX_IDS_PER_CALL,
        "key": key,
    })
    try:
        with urlopen(f"{VIDEOS_LIST_URL}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            return json.load(resp)["items"]
    except (URLError, OSError, ValueError, KeyError) as exc:  # HTTPError is a URLError
        log.error("videos.list failed: %r", exc)  # exc, never the URL: it carries the API key
        raise YouTubeError(f"videos.list failed: {exc!r}") from exc


def _to_details(item: dict) -> VideoDetails:
    stats = item.get("statistics", {})
    return VideoDetails(
        title=item["snippet"]["title"],
        description=item["snippet"].get("description", ""),
        duration_seconds=_seconds(item["contentDetails"]["duration"]),
        views=int(stats.get("viewCount", 0)),
        likes=int(stats.get("likeCount", 0)),
        uploaded_at=date.fromisoformat(item["snippet"]["publishedAt"][:ISO_DATE_LENGTH]),
        embeddable=bool(item.get("status", {}).get("embeddable", False)),
    )


def fetch_details(ids: list[str]) -> dict[str, VideoDetails]:
    """Details of the public videos among ids; missing or non-public ids are absent."""
    if len(ids) > MAX_IDS_PER_CALL:
        raise ValueError(f"at most {MAX_IDS_PER_CALL} ids per call")
    if not ids:
        return {}
    return {
        item["id"]: _to_details(item)
        for item in _request_items(ids)
        if item.get("status", {}).get("privacyStatus") == "public"
    }


def extract_video_id(url: str) -> str | None:
    """The 11-character video id in a YouTube link, or None if it is not a video link."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlparse(url)
    except ValueError as exc:
        log.warning("unparseable video link: %s", exc)
        return None
    if parts.hostname in ("youtu.be", "www.youtu.be"):
        cand = parts.path.lstrip("/")
    elif parts.hostname in YOUTUBE_HOSTS:
        if parts.path == "/watch":
            cand = (parse_qs(parts.query).get("v") or [""])[0]
        else:
            match = re.match(r"^/(?:shorts|embed|live)/([^/]+)", parts.path)
            cand = match.group(1) if match else ""
    else:
        return None
    return cand if VIDEO_ID_RE.match(cand) else None
