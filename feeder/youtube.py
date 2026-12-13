"""Narrow YouTube client: one videos.list call per batch of ids; search.list is never used."""
import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import date
from urllib.error import URLError
from urllib.parse import parse_qs as parse_query_string, urlencode, urlparse
from urllib.request import urlopen

log = logging.getLogger(__name__)

API_KEY_ENV = "YOUTUBE_API_KEY"
VIDEOS_URL_ENV = "YOUTUBE_VIDEOS_URL"
# Overridable so a moved endpoint needs no code change; read per call, so a new value applies on the next run.
DEFAULT_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
# videos.list accepts at most 50 ids per call.
MAX_IDS_PER_CALL = 50
REQUEST_TIMEOUT_SECONDS = 10
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
VIDEO_PATH_PATTERN = re.compile(r"^/(?:shorts|embed|live)/([^/]+)")
# A watch link is /watch?v=<id>; parse_query_string maps each key to a list of values.
WATCH_PATH = "/watch"
VIDEO_ID_QUERY_KEY = "v"
ISO_DURATION_PATTERN = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtube-nocookie.com", "www.youtube-nocookie.com"}
# An ISO duration omits units that are zero, and a video may hide its counts: both mean none.
NO_COUNT = 0
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
HOURS_PER_DAY = 24
# publishedAt is an ISO timestamp; its first 10 characters are the YYYY-MM-DD date.
ISO_DATE_LENGTH = 10


class YouTubeError(Exception):
    """YouTube could not be reached or answered with something unusable."""


class YouTubeNotConfigured(YouTubeError):
    """The API key is missing, so no call was made."""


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
    days, hours, minutes, seconds = (int(part or NO_COUNT) for part in ISO_DURATION_PATTERN.match(iso_duration).groups())
    return (days * HOURS_PER_DAY + hours) * SECONDS_PER_HOUR + minutes * SECONDS_PER_MINUTE + seconds


def _request_items(ids: list[str]) -> list[dict]:
    """The raw `items` of one videos.list call for ids."""
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise YouTubeNotConfigured(f"{API_KEY_ENV} is not set")
    query = urlencode({
        "part": "snippet,contentDetails,statistics,status",
        "id": ",".join(ids),
        "maxResults": MAX_IDS_PER_CALL,
        "key": key,
    })
    try:
        log.debug("trying: with urlopen(f'{os.environ.get(VIDEOS_URL_ENV, DEF")
        with urlopen(f"{os.environ.get(VIDEOS_URL_ENV, DEFAULT_VIDEOS_URL)}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return json.load(response)["items"]
    except (URLError, OSError, ValueError, KeyError) as exc:  # HTTPError is a URLError
        log.error("videos.list failed: %r", exc)  # exc, never the URL: it carries the API key
        raise YouTubeError(f"videos.list failed: {exc!r}") from exc


def _to_details(item: dict) -> VideoDetails:
    stats = item.get("statistics", {})
    return VideoDetails(
        title=item["snippet"]["title"],
        description=item["snippet"].get("description", ""),
        duration_seconds=_seconds(item["contentDetails"]["duration"]),
        views=int(stats.get("viewCount", NO_COUNT)),
        likes=int(stats.get("likeCount", NO_COUNT)),
        uploaded_at=date.fromisoformat(item["snippet"]["publishedAt"][:ISO_DATE_LENGTH]),
        embeddable=bool(item.get("status", {}).get("embeddable", False)),
    )


def fetch_details(ids: list[str]) -> dict[str, VideoDetails]:
    """Details of the public videos among ids; missing or non-public ids are absent."""
    if len(ids) > MAX_IDS_PER_CALL:
        raise ValueError(f"at most {MAX_IDS_PER_CALL} ids per call")
    if not ids:
        log.debug("no ids to look up, skipping the YouTube call")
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
        log.debug("video link has no scheme, assuming https: %s", url)
        url = "https://" + url
    try:
        log.debug("parsing video link: %s", url)
        parts = urlparse(url)
    except ValueError as exc:
        log.warning("unparseable video link: %s", exc)
        return None
    if parts.hostname in ("youtu.be", "www.youtu.be"):
        video_id_candidate = parts.path.lstrip("/")
    elif parts.hostname in YOUTUBE_HOSTS:
        if parts.path == WATCH_PATH:
            watch_ids = parse_query_string(parts.query).get(VIDEO_ID_QUERY_KEY, [])
            video_id_candidate = watch_ids[0] if watch_ids else ""
        else:
            log.debug("not a /watch link, looking for a shorts, embed or live path: %s", parts.path)
            match = VIDEO_PATH_PATTERN.match(parts.path)
            video_id_candidate = match.group(1) if match else ""
    else:
        log.debug("not a YouTube video link: host %s", parts.hostname)
        return None
    if VIDEO_ID_PATTERN.match(video_id_candidate):
        return video_id_candidate
    log.debug("not an 11-character video id: %r", video_id_candidate)
    return None
