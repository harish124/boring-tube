"""Token-protected API for the Feeder: checks the token and the JSON shape, then hands the rows to catalog.rows."""
import json
import logging
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from catalog import rows
from catalog.models import Category, ImportToken, ParkedVideo, Video
from contract import upload

logger = logging.getLogger(__name__)

BEARER_PREFIX = "Bearer "
# HTTP "Unauthorized": the status the Feeder treats as "stop and create a new token".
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


# The Feeder asks for ids in pages this big; a full page carries a cursor to the next one.
KNOWN_IDS_PAGE_SIZE = 1000


@require_import_token
def known_ids(request):
    """One sorted page, after the `after` cursor, of Video and parked ids; `videos_only=1` drops the parked."""
    after = request.GET.get("after", "")
    # A LABELLING_FAILED row below the attempt limit is not final: the job may still retry that id.
    final_parked = ParkedVideo.objects.exclude(
        reason=ParkedVideo.Reason.LABELLING_FAILED, attempts__lt=upload.MAX_LABEL_SKIPS)
    known, parked = (
        queryset.filter(youtube_id__gt=after).values_list("youtube_id", flat=True)
        for queryset in (Video.objects, final_parked)
    )
    ids = known if request.GET.get("videos_only") == "1" else known.union(parked)
    page = list(ids.order_by("youtube_id")[: KNOWN_IDS_PAGE_SIZE + 1])
    has_more = len(page) > KNOWN_IDS_PAGE_SIZE
    page = page[:KNOWN_IDS_PAGE_SIZE]
    return JsonResponse({"ids": page, "next": page[-1] if has_more else None})


HTTP_BAD_REQUEST = 400
HTTP_METHOD_NOT_ALLOWED = 405


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


def _parse_upload(request):
    """Returns (videos, parked) lists from the request body, or None when the shape is wrong."""
    try:
        logger.debug("trying: body = json.loads(request.body)")
        body = json.loads(request.body)
    except ValueError:
        logger.warning("upload body is not JSON")
        return None
    if not isinstance(body, dict):
        return None
    lists = (body.get("videos", []), body.get("parked", []))
    for row_list in lists:
        if not isinstance(row_list, list) or len(row_list) > upload.MAX_ROWS_PER_UPLOAD:
            return None
        if not all(isinstance(row, dict) for row in row_list):
            return None
    return lists


@csrf_exempt
@require_import_token
def upload_videos(request):
    if request.method != "POST":
        return _error("POST only", HTTP_METHOD_NOT_ALLOWED)
    parsed = _parse_upload(request)
    if parsed is None:
        return _error(f"body must be JSON with videos and parked lists of at most {upload.MAX_ROWS_PER_UPLOAD} objects each", HTTP_BAD_REQUEST)
    videos, parked = parsed
    # Rows commit one by one: the job stops on any rejection and may re-send, which re-applies the same values.
    accepted, rejected = rows.apply_rows(videos, parked)
    return JsonResponse({"accepted": accepted, "rejected": rejected})
