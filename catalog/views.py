from django.shortcuts import get_object_or_404, render

from catalog.listing import listing_videos
from catalog.models import Category

SECONDS_PER_HOUR = 3600
SECONDS_PER_MINUTE = 60


def format_duration(total_seconds):
    hours, rest = divmod(total_seconds, SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, SECONDS_PER_MINUTE)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def categories(request):
    return render(request, "catalog/categories.html", {"categories": Category.objects.order_by("name")})


def listing(request, category_id):
    category = get_object_or_404(Category, pk=category_id)
    rows = [
        {"video": v, "duration": format_duration(v.duration_seconds)}
        for v in listing_videos(category)
    ]
    return render(request, "catalog/listing.html", {"category": category, "rows": rows})
