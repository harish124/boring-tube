"""Narrow Hacker News client: reads story URLs from the Algolia search API (no key)."""
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
# Stories below this score are mostly noise; 50 keeps only links the community valued.
MIN_POINTS = 50
# Algolia's maximum page size; fewer requests per run.
HITS_PER_PAGE = 1000
REQUEST_TIMEOUT_SECONDS = 10


class HackerNewsError(Exception):
    """Hacker News could not be reached or answered with something unusable."""


def _request_page(page: int) -> dict:
    query = urlencode({
        "tags": "story",
        "numericFilters": f"points>={MIN_POINTS}",
        # Prefix match on the url field: "youtu" covers youtube.com and youtu.be; callers re-check the host.
        "query": "youtu",
        "restrictSearchableAttributes": "url",
        "hitsPerPage": HITS_PER_PAGE,
        "page": page,
    })
    try:
        with urlopen(f"{HN_SEARCH_URL}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            return json.load(resp)
    except (URLError, OSError, ValueError) as exc:
        raise HackerNewsError(f"hacker news search failed: {exc!r}") from exc


def fetch_stories() -> list[tuple[str, int]]:
    """(url, points) of every story with at least MIN_POINTS points that matches the YouTube search."""
    stories, page, pages = [], 0, 1
    while page < pages:
        body = _request_page(page)
        stories.extend((hit["url"], hit["points"]) for hit in body.get("hits", []) if hit.get("url"))
        pages = body.get("nbPages", 0)
        page += 1
    return stories
