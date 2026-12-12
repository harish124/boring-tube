"""Narrow Hacker News client: reads story URLs from the Algolia search API (no key)."""
import json
import logging
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

log = logging.getLogger("catalog.hacker_news")
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
# Stories below this score are mostly noise; 50 keeps only links the community valued.
MIN_POINTS = 50
# Algolia's maximum page size; fewer requests per run.
HITS_PER_PAGE = 1000
REQUEST_TIMEOUT_SECONDS = 10
# Algolia serves at most 1000 hits per query however many pages; a slice above this is split in two.
RESULT_CAP = 1000
# A too-big slice is cut in half, so the number of requests grows only with the stories in each period.
HALVES = 2
# Shortly before the first Hacker News story (Oct 2006), so full history starts at the beginning.
HN_EPOCH_SECONDS = 1160000000


class HackerNewsError(Exception):
    """Hacker News could not be reached or answered with something unusable."""


def _request_page(page: int, window: str = "") -> dict:
    query = urlencode({
        "tags": "story",
        "numericFilters": f"points>={MIN_POINTS}{window}",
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


def fetch_stories(since: int | None = None, window: str = "") -> tuple[list[tuple[str, int]], list[int]]:
    """((url, points) of every story matching the YouTube search, failed page numbers), after `since` or inside `window`. Page 0 failing raises: without it the page count is unknown."""
    window = window or (f",created_at_i>{since}" if since is not None else "")
    stories, failed, page, pages = [], [], 0, 1
    while page < pages:
        try:
            body = _request_page(page, window)
        except HackerNewsError as exc:
            if page == 0:
                raise
            log.error("hacker news page %d failed, continuing with the rest: %s", page, exc)
            failed.append(page)
        else:
            stories.extend((hit["url"], hit["points"]) for hit in body.get("hits", []) if hit.get("url"))
            pages = body.get("nbPages", 0)
        page += 1
    return stories, failed


def fetch_all_stories(start: int = HN_EPOCH_SECONDS, end: int | None = None) -> tuple[list[tuple[str, int]], list[int]]:
    """Full history: every story in [start, end) seconds, halving any slice Algolia would truncate."""
    end = end if end is not None else int(time.time()) + 1
    window = f",created_at_i>={start},created_at_i<{end}"
    if end - start > 1 and _request_page(0, window).get("nbHits", 0) > RESULT_CAP:
        middle = start + (end - start) // HALVES
        low, low_failed = fetch_all_stories(start, middle)
        high, high_failed = fetch_all_stories(middle, end)
        return low + high, low_failed + high_failed
    return fetch_stories(window=window)
