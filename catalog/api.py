"""Token-protected API for the Feeder."""
import json
import logging
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from catalog.models import Category, ImportToken, ParkedVideo, Video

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
# Same limit as the Feeder: from this many skips a LABEL_SKIPPED id stays parked.
MAX_LABEL_SKIPS = 3


@require_import_token
def known_ids(request):
    """Ids of Videos in the Catalog plus parked ids, sorted, one page after the `after` cursor.

    With `videos_only` set, parked ids are left out: the Feeder's refresh walks stored Videos only."""
    after = request.GET.get("after", "")
    # A LABEL_SKIPPED row below the attempt limit is not final: the job may still retry that id.
    final_parked = ParkedVideo.objects.exclude(
        error_code=ParkedVideo.ErrorCode.LABEL_SKIPPED, attempts__lt=MAX_LABEL_SKIPS)
    known, parked = (
        queryset.filter(youtube_id__gt=after).values_list("youtube_id", flat=True)
        for queryset in (Video.objects, final_parked)
    )
    ids = known if request.GET.get("videos_only") == "1" else known.union(parked)
    page = list(ids.order_by("youtube_id")[: KNOWN_IDS_PAGE_SIZE + 1])
    has_more = len(page) > KNOWN_IDS_PAGE_SIZE
    page = page[:KNOWN_IDS_PAGE_SIZE]
    return JsonResponse({"ids": page, "next": page[-1] if has_more else None})


MAX_ROWS_PER_UPLOAD = 50  # per list, so one call stays a short database transaction
# `hidden` is the owner's alone and is never taken from a row.
VIDEO_FIELDS = ("title", "description", "duration_seconds", "views", "likes", "uploaded_at", "hn_points")
# A refresh may also flag a Video YouTube no longer serves; a new Video always starts available.
UPDATE_FIELDS = VIDEO_FIELDS + ("unavailable",)
PARKED_FIELDS = ("error_code", "attempts")
HTTP_BAD_REQUEST = 400
HTTP_METHOD_NOT_ALLOWED = 405


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


def _fields(row, names):
    return {name: row[name] for name in names if name in row}


def _category_named(name):
    category = Category.objects.filter(name=name).first()
    if category is None:
        raise ValidationError(f"unknown category: {name!r}")
    return category


def _update_video(video, row):
    """Apply the fields present in row to a stored Video, writing only those columns. Raises ValidationError."""
    changes = _fields(row, UPDATE_FIELDS)
    if "category" in row:
        changes["category"] = _category_named(row["category"])
    for name, value in changes.items():
        setattr(video, name, value)
    video.full_clean(validate_unique=False, exclude=[field.name for field in video._meta.fields if field.name not in changes])
    video.save(update_fields=list(changes))


def _store_video(row):
    """Save one Video row, or update it when its youtube_id is already stored. Raises ValidationError."""
    existing = Video.objects.filter(youtube_id=row.get("youtube_id")).first()
    if existing is not None:
        return _update_video(existing, row)
    video = Video(youtube_id=row.get("youtube_id"), category=_category_named(row.get("category")),
                  **_fields(row, VIDEO_FIELDS))
    video.full_clean(validate_unique=False)
    try:
        logger.debug("trying: video.save()")
        video.save()
    except IntegrityError:  # another request stored this youtube_id first: a duplicate
        logger.info("upload race on %s, kept the first row", video.youtube_id)


def _store_parked(row):
    """Save one ParkedVideo row; an already parked id is kept as is. Raises ValidationError."""
    parked = ParkedVideo(youtube_id=row.get("youtube_id"), **_fields(row, PARKED_FIELDS))
    parked.full_clean(validate_unique=False)
    row, created = ParkedVideo.objects.get_or_create(
        youtube_id=parked.youtube_id,
        defaults={"error_code": parked.error_code, "attempts": parked.attempts},
    )
    stale = row.error_code == ParkedVideo.ErrorCode.LABEL_SKIPPED
    if not created and stale and parked.error_code != ParkedVideo.ErrorCode.LABEL_SKIPPED:
        row.error_code, row.attempts = parked.error_code, parked.attempts
        row.save()


def _store_rows(rows, store):
    """Run store on each row; returns the accepted ids and the rejected {youtube_id, reason} list."""
    accepted, rejected = [], []
    for row in rows:
        try:
            logger.debug("trying: with transaction.atomic():")
            with transaction.atomic():  # per row: one bad row never undoes the good ones
                store(row)
            accepted.append(row["youtube_id"])
        except (ValidationError, DataError, KeyError, TypeError, ValueError) as error:
            logger.warning("upload row rejected: %r (%s)", row.get("youtube_id"), error)
            rejected.append({"youtube_id": row.get("youtube_id"), "reason": str(error)})
    return accepted, rejected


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
    for rows in lists:
        if not isinstance(rows, list) or len(rows) > MAX_ROWS_PER_UPLOAD:
            return None
        if not all(isinstance(row, dict) for row in rows):
            return None
    return lists


@csrf_exempt
@require_import_token
def upload_videos(request):
    if request.method != "POST":
        return _error("POST only", HTTP_METHOD_NOT_ALLOWED)
    parsed = _parse_upload(request)
    if parsed is None:
        return _error(f"body must be JSON with videos and parked lists of at most {MAX_ROWS_PER_UPLOAD} objects each", HTTP_BAD_REQUEST)
    videos, parked = parsed
    # Rows commit one by one: the job stops on any rejection and may re-send, which re-applies the same values.
    done_videos, bad_videos = _store_rows(videos, _store_video)
    done_parked, bad_parked = _store_rows(parked, _store_parked)
    return JsonResponse({"accepted": done_videos + done_parked, "rejected": bad_videos + bad_parked})
