from catalog.models import Video


def listing_videos(category):
    """Visible Videos of a Category in Default order: newest upload, then most likes.

    Later tickets add sort, paging and search here.
    """
    return Video.objects.filter(category=category, hidden=False).order_by("-uploaded_at", "-likes")
