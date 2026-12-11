from catalog.models import Video

# URL sort name -> Video field. Unknown names fall back to Default order.
SORT_FIELDS = {
    "title": "title",
    "duration": "duration_seconds",
    "views": "views",
    "likes": "likes",
    "uploaded": "uploaded_at",
}
DEFAULT_ORDER = ("-uploaded_at", "-likes")
PAGE_SIZES = (5, 10)
DEFAULT_PAGE_SIZE = PAGE_SIZES[0]


def listing_videos(category, sort=None, direction="asc", query=None):
    """Visible Videos of a Category, in Default order (newest upload, then most likes)
    unless a known `sort` column is given.

    With `query`, matches Video titles across the whole Catalog instead of one Category.
    """
    videos = Video.objects.filter(hidden=False)
    if query is not None:
        videos = videos.filter(title__icontains=query) if query else videos.none()
    else:
        videos = videos.filter(category=category)
    if sort not in SORT_FIELDS:
        return videos.order_by(*DEFAULT_ORDER)
    field = SORT_FIELDS[sort]
    return videos.order_by(f"-{field}" if direction == "desc" else field, "pk")


def next_sort(current, direction, column):
    """Direction after clicking a header: same column flips; a new one is text asc, numbers desc."""
    if column == current:
        return "desc" if direction == "asc" else "asc"
    return "asc" if column == "title" else "desc"
