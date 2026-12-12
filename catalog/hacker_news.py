"""Narrow Hacker News client: reads story URLs from the Algolia search API (no key)."""
import json
import logging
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


class HackerNewsError(Exception):
    """Hacker News could not be reached or answered with something unusable."""


def _request_page(page: int, since: int | None = None) -> dict:
    filters = f"points>={MIN_POINTS}" + (f",created_at_i>{since}" if since is not None else "")
    query = urlencode({
        "tags": "story",
        "numericFilters": filters,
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


def fetch_stories(since: int | None = None) -> tuple[list[tuple[str, int]], list[int]]:
    """((url, points) of every story matching the YouTube search, failed page numbers), after `since` if given. Page 0 failing raises: without it the page count is unknown."""
    stories, failed, page, pages = [], [], 0, 1
    while page < pages:
        try:
            body = _request_page(page, since)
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
