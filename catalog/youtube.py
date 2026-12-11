"""Narrow YouTube client: details for up to 50 video ids via one videos.list call.

The refresh job reuses fetch_details. search.list is never used. The API key is
read from the YOUTUBE_API_KEY environment variable and stays on the server.
"""
import json
import os
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import urlopen

from django.core.exceptions import ImproperlyConfigured

API_KEY_ENV = "YOUTUBE_API_KEY"
VIDEOS_LIST_URL = "https://www.googleapis.com/youtube/v3/videos"
# videos.list accepts at most 50 ids per call.
MAX_IDS_PER_CALL = 50
REQUEST_TIMEOUT_SECONDS = 10
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
DURATION_RE = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}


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
    d, h, m, s = (int(x or 0) for x in DURATION_RE.match(iso_duration).groups())
    return ((d * 24 + h) * 60 + m) * 60 + s


def fetch_details(ids: list[str]) -> dict[str, VideoDetails]:
    """Details of the public videos among ids; missing or non-public ids are absent."""
    if len(ids) > MAX_IDS_PER_CALL:
        raise ValueError(f"at most {MAX_IDS_PER_CALL} ids per call")
    if not ids:
        return {}
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise ImproperlyConfigured(f"{API_KEY_ENV} is not set")
    query = urlencode({
        "part": "snippet,contentDetails,statistics,status",
        "id": ",".join(ids),
        "maxResults": MAX_IDS_PER_CALL,
        "key": key,
    })
    with urlopen(f"{VIDEOS_LIST_URL}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as resp:
        items = json.load(resp)["items"]
    return {
        i["id"]: VideoDetails(
            title=i["snippet"]["title"],
            description=i["snippet"].get("description", ""),
            duration_seconds=_seconds(i["contentDetails"]["duration"]),
            views=int(i["statistics"].get("viewCount", 0)),
            likes=int(i["statistics"].get("likeCount", 0)),
            uploaded_at=date.fromisoformat(i["snippet"]["publishedAt"][:10]),
            embeddable=bool(i["status"].get("embeddable", False)),
        )
        for i in items
        if i["status"].get("privacyStatus") == "public"
    }


def extract_video_id(url: str) -> str | None:
    """The 11-character video id in a YouTube link, or None if it is not a video link."""
    try:
        p = urlparse(url.strip())
    except ValueError:
        return None
    if p.hostname == "youtu.be":
        cand = p.path.lstrip("/")
    elif p.hostname in YOUTUBE_HOSTS:
        if p.path == "/watch":
            cand = (parse_qs(p.query).get("v") or [""])[0]
        else:
            m = re.match(r"^/(?:shorts|embed)/([^/]+)", p.path)
            cand = m.group(1) if m else ""
    else:
        return None
    return cand if VIDEO_ID_RE.match(cand) else None
