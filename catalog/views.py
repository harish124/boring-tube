from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from catalog.listing import build_listing
from catalog.models import Category, Video


def categories(request):
    return render(request, "catalog/categories.html", {"categories": Category.objects.order_by("name")})


def listing(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    return _render_listing(request, category, category.name, "No videos in this category.", None)


def search(request):
    query = request.GET.get("q", "").strip()
    return _render_listing(request, None, f"Search: {query}", f"No videos match \u201c{query}\u201d.", query)


def _render_listing(request, category, heading, empty, query):
    page = build_listing(request.GET, category, query, request.get_full_path())
    return render(request, "catalog/listing.html", {"heading": heading, "empty": empty, "q": query or "", "current_category_id": category.pk if category else None, **page})


def video(request, video_id):
    video = get_object_or_404(Video.visible(), pk=video_id)
    back = request.GET.get("back", "")
    # Only same-site paths: Back must never become an open redirect.
    if not (back.startswith("/") and url_has_allowed_host_and_scheme(back, allowed_hosts=None)):
        back = reverse("listing", args=[video.category_id])
    return render(request, "catalog/video.html", {"video": video, "back": back, "current_category_id": video.category_id})
