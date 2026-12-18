"""The Catalog's rules for applying the rows the Feeder uploads: insert or update, parked, and what is rejected."""
import logging

from django.core.exceptions import ValidationError
from django.db import DataError, IntegrityError, transaction

from catalog.models import Category, ParkedVideo, Video
from contract import upload

logger = logging.getLogger(__name__)


def _category_named(name):
    """The Category called `name` (case aside), created when this is the first Video labelled with it. Raises ValidationError."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > upload.MAX_CATEGORY_NAME_LENGTH:
        raise ValidationError(f"bad category name: {name!r}")
    return Category.objects.filter(name__iexact=name).first() or Category.objects.create(name=name)


def _update_video(video, row):
    """Apply the fields present in row to a stored Video, writing only those columns. Raises ValidationError."""
    changes = upload.update_values(row)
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
                  **upload.video_values(row))
    video.full_clean(validate_unique=False)
    try:
        logger.debug("trying: video.save()")
        video.save()
    except IntegrityError:  # another request stored this youtube_id first: a duplicate
        logger.info("upload race on %s, kept the first row", video.youtube_id)


def _store_parked(row):
    """Save one ParkedVideo row; an already parked id is kept as is. Raises ValidationError."""
    parked = ParkedVideo(youtube_id=row.get("youtube_id"), **upload.parked_values(row))
    parked.full_clean(validate_unique=False)
    row, created = ParkedVideo.objects.get_or_create(
        youtube_id=parked.youtube_id,
        defaults={"reason": parked.reason, "attempts": parked.attempts},
    )
    stale = row.reason == ParkedVideo.Reason.LABELLING_FAILED
    if not created and stale and parked.reason != ParkedVideo.Reason.LABELLING_FAILED:
        row.reason, row.attempts = parked.reason, parked.attempts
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


def apply_rows(videos, parked):
    """Store the Video rows then the parked rows; returns the accepted ids and the rejected {youtube_id, reason} list."""
    done_videos, bad_videos = _store_rows(videos, _store_video)
    done_parked, bad_parked = _store_rows(parked, _store_parked)
    return done_videos + done_parked, bad_videos + bad_parked
