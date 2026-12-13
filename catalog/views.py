import logging
from urllib.parse import urlencode

from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from catalog.listing import DEFAULT_PAGE_SIZE, PAGE_SIZES, SORT_FIELDS, listing_videos, next_sort
from catalog.models import Category, Video
from catalog.pager import WINDOW, go_page, window
from catalog.youtube import SECONDS_PER_HOUR, SECONDS_PER_MINUTE

log = logging.getLogger(__name__)

COLUMNS = (("title", "Title"), ("duration", "Duration"), ("views", "Views"),
           ("likes", "Likes"), ("uploaded", "Uploaded"))


def format_duration(total_seconds):
    hours, rest = divmod(total_seconds, SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, SECONDS_PER_MINUTE)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def categories(request):
    return render(request, "catalog/categories.html", {"categories": Category.objects.order_by("name")})


def _int(value, default):
    try:
        log.debug("trying: return int(value)")
        return int(value)
    except (TypeError, ValueError) as exc:
        log.warning("bad query parameter %r, using default: %s", value, exc)
        return default


def listing(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    return _listing(request, category, category.name, "No videos in this category.", None)


def search(request):
    query = request.GET.get("q", "").strip()
    return _listing(request, None, f"Search: {query}", f"No videos match \u201c{query}\u201d.", query)


def _listing(request, category, heading, empty, query):
    get = request.GET
    sort = get.get("sort") if get.get("sort") in SORT_FIELDS else None
    direction = "desc" if get.get("dir") == "desc" else "asc"
    size = _int(get.get("size"), DEFAULT_PAGE_SIZE)
    size = size if size in PAGE_SIZES else DEFAULT_PAGE_SIZE

    videos = listing_videos(category, sort, direction, query)
    pages = max(1, -(-videos.count() // size))
    page = min(max(1, _int(get.get("page"), 1)), pages)
    start, end = window(_int(get.get("start"), 1), pages)

    url = _url_builder(query, sort, direction, size)
    offset = (page - 1) * size
    rows = _rows(request, videos[offset:offset + size], offset)
    headers = _headers(url, sort, direction)
    pager = _pager(url, pages, page, start, end, size)
    return render(request, "catalog/listing.html",
                  {"heading": heading, "empty": empty, "q": query or "", "rows": rows, "headers": headers, "pager": pager})


def _url_builder(query, sort, direction, size):
    """A function that builds a Listing URL from the current state, overridden by keyword arguments."""
    def url(**over):
        state = {"q": query or None, "sort": sort, "dir": direction, "size": size, "page": 1, "start": 1, **over}
        return "?" + urlencode({key: value for key, value in state.items() if value is not None})
    return url


def _rows(request, page_videos, offset):
    back = urlencode({"back": request.get_full_path()})
    return [
        {"n": offset + number, "video": video, "url": reverse("video", args=[video.pk]) + "?" + back,
         "duration": format_duration(video.duration_seconds)}
        for number, video in enumerate(page_videos, start=1)
    ]


def _headers(url, sort, direction):
    return [
        {"label": label, "active": key == sort, "dir": direction,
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


def video(request, video_id):
    video = get_object_or_404(Video.visible(), pk=video_id)
    back = request.GET.get("back", "")
    # Only same-site paths: Back must never become an open redirect.
    if not (back.startswith("/") and url_has_allowed_host_and_scheme(back, allowed_hosts=None)):
        back = reverse("listing", args=[video.category_id])
    return render(request, "catalog/video.html", {"video": video, "back": back})
