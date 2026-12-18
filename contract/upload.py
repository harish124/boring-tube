"""The Upload contract: what the Feeder may send the App, and how both build and read rows. No Django, no feeder, no catalog."""
from enum import Enum

# Built-in Category the Feeder falls back to; the App creates it and never deletes it.
MISCELLANEOUS = "Miscellaneous"
# Longest Category name the App stores; the Feeder trims what Claude names to fit.
MAX_CATEGORY_NAME_LENGTH = 100
# Per list, so one call stays a short database transaction.
MAX_ROWS_PER_UPLOAD = 50
# Three skips: one can be a fluke of the model, three means this title will not get a label.
MAX_LABEL_SKIPS = 3
# `hidden` is the owner's alone and is never taken from a row.
VIDEO_FIELDS = ("title", "description", "duration_seconds", "views", "likes", "uploaded_at", "hn_points")
# A refresh may also flag a Video YouTube no longer serves; a new Video always starts available.
UPDATE_FIELDS = VIDEO_FIELDS + ("unavailable",)
PARKED_FIELDS = ("reason", "attempts")
_DETAIL_FIELDS = ("title", "description", "duration_seconds", "views", "likes")


# Django-free twin of ParkedVideo.Reason, which is now built from this one.
class FeederParkReason(str, Enum):
    TOO_SHORT = "TOO_SHORT"
    UNAVAILABLE = "UNAVAILABLE"
    LABELLING_FAILED = "LABELLING_FAILED"


def _details_row(details) -> dict:
    """The row fields every Video row shares, read from any object with those attributes (a Feeder VideoDetails)."""
    return {**{name: getattr(details, name) for name in _DETAIL_FIELDS}, "uploaded_at": details.uploaded_at.isoformat()}


def new_video_row(youtube_id: str, category: str, details, hn_points: int | None) -> dict:
    row = {"youtube_id": youtube_id, "category": category, **_details_row(details)}
    # Left out when unknown, so an upload that lands on a stored row never wipes its points.
    return row if hn_points is None else {**row, "hn_points": hn_points}


def refresh_row(youtube_id: str, details) -> dict:
    """Update a stored Video from new details; no category (the owner's refiling stays) and no points."""
    return {"youtube_id": youtube_id, **_details_row(details), "unavailable": False}


def unavailable_row(youtube_id: str) -> dict:
    return {"youtube_id": youtube_id, "unavailable": True}


def parked_row(youtube_id: str, reason: FeederParkReason, attempts: int) -> dict:
    return {"youtube_id": youtube_id, "reason": FeederParkReason(reason).value, "attempts": attempts}


def _present(row: dict, names: tuple[str, ...]) -> dict:
    return {name: row[name] for name in names if name in row}


def video_values(row: dict) -> dict:
    """The allowed fields a new Video row sets; everything else in the row is ignored."""
    return _present(row, VIDEO_FIELDS)


def update_values(row: dict) -> dict:
    """The allowed fields an update row changes on a stored Video."""
    return _present(row, UPDATE_FIELDS)


def parked_values(row: dict) -> dict:
    return _present(row, PARKED_FIELDS)
