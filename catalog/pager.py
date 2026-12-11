"""Pure Pager window logic (mirrors prototypes/prototype-kattumaram.html)."""

# The Pager shows at most this many page numbers at once.
WINDOW = 10


def window(start, pages):
    """First and last page number shown, with `start` clamped so the window stays full."""
    start = min(max(1, start), max(1, pages - WINDOW + 1))
    return start, min(pages, start + WINDOW - 1)


def go_page(page, start, pages):
    """Window start after clicking `page`: the last number slides forward, the first slides back."""
    first, last = window(start, pages)
    if page == last and last < pages:
        return page
    if page == first and first > 1:
        return max(1, page - WINDOW + 1)
    return first
