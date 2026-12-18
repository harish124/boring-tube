"""Narrow Hacker News client: reads story URLs from the Algolia search API (no key)."""
import json
import logging
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from feeder import youtube

# A missing count in an Algolia answer means none.
NO_COUNT = 0
log = logging.getLogger("feeder.hacker_news")
HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
# Stories below this score are mostly noise; 15 keeps links a few people valued and still gives a big catalog.
MIN_POINTS = 15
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
        log.debug("trying: with urlopen(f'{HN_SEARCH_URL}?{query}', timeout=R")
        with urlopen(f"{HN_SEARCH_URL}?{query}", timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return json.load(response)
    except (URLError, OSError, ValueError) as exc:
        log.debug("hacker news request failed (the caller logs the slice): %r", exc)
        raise HackerNewsError(f"hacker news search failed: {exc!r}") from exc


def _read_pages(window: str, label: str, probe: dict) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Stories of every result page of one slice, starting from its already fetched page 0."""
    stories, failed, page, pages, body = [], [], 0, 1, probe
    while page < pages:
        try:
            log.debug("trying: body = body or _request_page(page, window)")
            body = body or _request_page(page, window)
        except HackerNewsError as exc:
            log.error("hacker news slice %s page %d failed, continuing with the rest: %s", label, page, exc)
            failed.append(f"{label} page {page}")
        else:
            stories.extend((hit["url"], hit["points"], hit.get("title") or "") for hit in body.get("hits", [])
                           if hit.get("url") and youtube.extract_video_id(hit["url"]))
            pages = body.get("nbPages", NO_COUNT)
        page, body = page + 1, None
    return stories, failed


def fetch_stories(since: int | None = None) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Stories after `since` (everything if None) and the failed pages; sliced so the result cap loses nothing."""
    return fetch_all_stories(HN_EPOCH_SECONDS if since is None else since + 1)


def fetch_all_stories(start: int = HN_EPOCH_SECONDS, end: int | None = None) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Every story in [start, end) seconds, halving any slice Algolia would truncate; failed pages name their slice."""
    end = end if end is not None else int(time.time()) + 1
    label, window = f"{start}-{end}", f",created_at_i>={start},created_at_i<{end}"
    try:
        log.debug("trying: probe = _request_page(0, window)")
        probe = _request_page(0, window)
    except HackerNewsError as exc:
        log.error("hacker news slice %s page 0 failed, continuing with the rest: %s", label, exc)
        return [], [f"{label} page 0"]
    if probe.get("nbHits", NO_COUNT) > RESULT_CAP:
        if end - start > 1:
            middle = start + (end - start) // HALVES
            low, low_failed = fetch_all_stories(start, middle)
            high, high_failed = fetch_all_stories(middle, end)
            return low + high, low_failed + high_failed
        log.warning("hacker news slice %s has more than %d stories and cannot be split; some are lost", label, RESULT_CAP)
    return _read_pages(window, label, probe)
