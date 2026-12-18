import logging
from urllib.parse import urlencode

from django.db.models import Case, CharField, F, Func, IntegerField, Q, Value, When
from django.urls import reverse

from catalog.fuzzy import matches_needed
from catalog.models import Video
from catalog.pager import WINDOW, go_page, window

log = logging.getLogger(__name__)


# URL sort name -> Video field. Unknown names fall back to Default order.
SORT_FIELDS = {
    "title": "title",
    "category": "category__name",
    "duration": "duration_seconds",
    "views": "views",
    "likes": "likes",
    "uploaded": "uploaded_at",
}
DEFAULT_ORDER = ("-uploaded_at", "-likes", "pk")
PAGE_SIZES = (5, 10)
DEFAULT_PAGE_SIZE = PAGE_SIZES[0]


def listing_videos(sort=None, direction="asc", query=None):
    """Visible Videos (or those whose title matches `query`, typos forgiven), in Default order unless `sort` is a known column."""
    videos = Video.visible().select_related("category")
    lead = ()
    if query is not None:
        videos = _matching(videos, query.casefold())
        lead = ("exact", "-score") if query else ()
    if sort not in SORT_FIELDS:
        return videos.order_by(*lead, *DEFAULT_ORDER)
    field = SORT_FIELDS[sort]
    return videos.order_by(f"-{field}" if direction == "desc" else field, "pk")


def _matching(videos, folded_query):
    """Titles containing the query, plus titles close to enough of its words; exact ones are marked 0, closer ones score more."""
    if not folded_query:
        return videos.none()
    folded = Func(F("title"), function="CASEFOLD", output_field=CharField())
    score = Func(Value(folded_query), F("folded"), function="MATCH_COUNT", output_field=IntegerField())
    exact = Case(When(folded__contains=folded_query, then=0), default=1, output_field=IntegerField())
    close = Q(score__gte=matches_needed(folded_query))
    return videos.annotate(folded=folded).annotate(score=score, exact=exact).filter(Q(exact=0) | close)


def next_sort(current, direction, column):
    """Direction after clicking a header: same column flips; a new one is text asc, numbers desc."""
    if column == current:
        return "desc" if direction == "asc" else "asc"
    return "asc" if column in ALPHABETICAL_COLUMNS else "desc"


SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600

# Left-aligned in the Listing; the other columns are numbers.
TEXT_COLUMNS = ("title", "category", "uploaded")
# Sorted A to Z on the first click; the other columns start with the biggest.
ALPHABETICAL_COLUMNS = ("title", "category")
COLUMNS = (("title", "Title"), ("category", "Category"), ("duration", "Length"), ("views", "Views"),
           ("likes", "👍"), ("uploaded", "Uploaded"))


def format_duration(total_seconds):
    hours, rest = divmod(total_seconds, SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, SECONDS_PER_MINUTE)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _int(value, default):
    try:
        log.debug("trying: return int(value)")
        return int(value)
    except (TypeError, ValueError) as exc:
        log.warning("bad query parameter %r, using default: %s", value, exc)
        return default


def build_listing(params, query, full_path):
    """Rows, headers and pager for one Listing page from the raw query-string `params`; a bad param falls back to its default."""
    sort = params.get("sort") if params.get("sort") in SORT_FIELDS else None
    direction = "desc" if params.get("dir") == "desc" else "asc"
    size = _int(params.get("size"), DEFAULT_PAGE_SIZE)
    size = size if size in PAGE_SIZES else DEFAULT_PAGE_SIZE

    videos = listing_videos(sort, direction, query)
    total = videos.count()
    pages = max(1, -(-total // size))
    page = min(max(1, _int(params.get("page"), 1)), pages)
    start, end = window(_int(params.get("start"), 1), pages)

    url = _url_builder(query, sort, direction, size)
    offset = (page - 1) * size
    return {"total": total, "rows": _rows(full_path, videos[offset:offset + size], offset),
            "headers": _headers(url, sort, direction),
            "pager": _pager(url, pages, page, start, end, size)}


def _url_builder(query, sort, direction, size):
    """A function that builds a Listing URL from the current state, overridden by keyword arguments."""
    def url(**over):
        state = {"q": query or None, "sort": sort, "dir": direction, "size": size, "page": 1, "start": 1, **over}
        return "?" + urlencode({key: value for key, value in state.items() if value is not None})
    return url


def _rows(full_path, page_videos, offset):
    back = urlencode({"back": full_path})
    return [
        {"n": offset + number, "video": video, "url": reverse("video", args=[video.pk]) + "?" + back,
         "duration": format_duration(video.duration_seconds)}
        for number, video in enumerate(page_videos, start=1)
    ]


def _headers(url, sort, direction):
    return [
        {"label": label, "active": key == sort, "dir": direction, "numeric": key not in TEXT_COLUMNS,
         "url": url(sort=key, dir=next_sort(sort, direction, key))}
        for key, label in COLUMNS
    ]


def _pager(url, pages, page, start, end, size):
    return {
        "pages": pages,
        # The arrows jump a whole window: page start-1 ends the previous window, end+1 starts the next.
        "prev": url(page=start - 1, start=window(start - WINDOW, pages)[0]) if start > 1 else None,
        "next": url(page=end + 1, start=end + 1) if end < pages else None,
        "numbers": [
            {"n": number, "current": number == page, "url": url(page=number, start=go_page(number, start, pages))}
            for number in range(start, end + 1)
        ],
        "sizes": [{"n": option, "current": option == size, "url": url(size=option)} for option in PAGE_SIZES],
    }
