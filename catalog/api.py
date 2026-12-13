"""Token-protected API for the Import job."""
from functools import wraps

from django.http import JsonResponse

from catalog.models import Category, ImportToken, ParkedVideo, Video

BEARER_PREFIX = "Bearer "
# HTTP "Unauthorized": the status the Import job treats as "stop and create a new token".
HTTP_UNAUTHORIZED = 401


def require_import_token(view):
    """Reuse on every API view: missing, wrong or expired Import tokens get 401."""

    @wraps(view)
    def guarded(request, *args, **kwargs):
        header = request.headers.get("Authorization", "")
        secret = header.removeprefix(BEARER_PREFIX) if header.startswith(BEARER_PREFIX) else ""
        if not ImportToken.is_valid(secret):
            return JsonResponse({"error": "invalid or expired import token"}, status=HTTP_UNAUTHORIZED)
        return view(request, *args, **kwargs)

    return guarded


@require_import_token
def categories(request):
    return JsonResponse({"categories": list(Category.objects.values_list("name", flat=True))})


# The Import job asks for ids in pages this big; a full page carries a cursor to the next one.
KNOWN_IDS_PAGE_SIZE = 1000


@require_import_token
def known_ids(request):
    """Ids of Videos in the Catalog plus parked ids, sorted, one page after the `after` cursor."""
    after = request.GET.get("after", "")
    known, parked = (
        model.objects.filter(youtube_id__gt=after).values_list("youtube_id", flat=True)
        for model in (Video, ParkedVideo)
    )
    page = list(known.union(parked).order_by("youtube_id")[: KNOWN_IDS_PAGE_SIZE + 1])
    has_more = len(page) > KNOWN_IDS_PAGE_SIZE
    page = page[:KNOWN_IDS_PAGE_SIZE]
    return JsonResponse({"ids": page, "next": page[-1] if has_more else None})
