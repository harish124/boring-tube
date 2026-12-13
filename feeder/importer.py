"""Import Hacker News stories that link to YouTube: check, label and upload them to the App in batches."""
import logging
from enum import Enum

from feeder import claude_cli, hn_state, labelling, youtube
from feeder.app_client import AppClient

# A video never skipped before has no entry in the skip counts.
NO_COUNT = 0
log = logging.getLogger("feeder.importer")
# Under a minute is a Short or a clip, not something worth browsing a Listing for.
MIN_DURATION_SECONDS = youtube.SECONDS_PER_MINUTE
# Three skips: one can be a fluke of the model, three means this title will not get a label.
MAX_LABEL_SKIPS = 3


class ErrorCode(str, Enum):
    """Mirrors the App's ParkedVideo.ErrorCode: the Feeder has no Django, so it cannot import it."""
    TOO_SHORT = "TOO_SHORT"
    UNAVAILABLE = "UNAVAILABLE"
    LABEL_SKIPPED = "LABEL_SKIPPED"


class ImportBatchFailed(Exception):
    """YouTube or the Claude CLI failed for one batch; its ids retry next run."""


def skip_reason(details: youtube.VideoDetails | None) -> ErrorCode | None:
    """Why a checked video must not be imported, or None if it qualifies."""
    if details is None:
        return ErrorCode.UNAVAILABLE
    if details.duration_seconds < MIN_DURATION_SECONDS:
        return ErrorCode.TOO_SHORT
    if not details.embeddable:
        log.debug("video %s cannot be embedded, parking as unavailable", details.title)
        return ErrorCode.UNAVAILABLE
    log.debug("video qualifies: %s", details.title)
    return None


def select_top_posts(stories: list[tuple[str, int, str]]) -> dict[str, tuple[int, str]]:
    """(points, title) of the highest-scoring post per video id across every post of it."""
    top_post_by_id: dict[str, tuple[int, str]] = {}
    for url, points, title in stories:
        video_id = youtube.extract_video_id(url)
        if video_id and points >= top_post_by_id.get(video_id, (0, ""))[0]:
            top_post_by_id[video_id] = (points, title)
    return top_post_by_id


def fresh_ids(posts: dict[str, tuple[int, str]], known_ids: set[str]) -> list[str]:
    """Ids from the stories that the App does not hold, in first-seen order."""
    return [video_id for video_id in posts if video_id not in known_ids]


def build_video_row(video_id: str, details: youtube.VideoDetails, category: str, points: int | None) -> dict:
    row = {"youtube_id": video_id, "category": category, "title": details.title,
           "description": details.description, "duration_seconds": details.duration_seconds,
           "views": details.views, "likes": details.likes, "uploaded_at": details.uploaded_at.isoformat()}
    # Left out when unknown, so an upload that lands on a stored row never wipes its points.
    return row if points is None else {**row, "hn_points": points}


def check_batch(batch: list[str], found: dict) -> tuple[list[str], list[dict]]:
    """(ids that passed, parked rows for the ids YouTube rejects)."""
    passed, parked = [], []
    for video_id in batch:
        reason = skip_reason(found.get(video_id))
        if reason:
            parked.append({"youtube_id": video_id, "error_code": reason, "attempts": 1})
        else:
            passed.append(video_id)
    return passed, parked


def count_skips(video_ids: list[str], counts: dict[str, int]) -> list[dict]:
    """Add one skip per id; ids that reach MAX_LABEL_SKIPS come back as parked rows to upload."""
    parked = []
    for video_id in video_ids:
        counts[video_id] = counts.get(video_id, NO_COUNT) + 1
        if counts[video_id] >= MAX_LABEL_SKIPS:
            parked.append({"youtube_id": video_id, "error_code": ErrorCode.LABEL_SKIPPED, "attempts": counts[video_id]})
    return parked


def label_and_build(passed: list[str], found: dict, posts: dict, categories: list[str],
                    counts: dict[str, int]) -> tuple[list[dict], list[dict], bool]:
    """(video rows for the ids Claude labelled, parked rows for ids skipped for the last time, any label call failed)."""
    items = [labelling.LabelInput(video_id, posts[video_id][1], found[video_id].title) for video_id in passed]
    labels, failed = labelling.label_all(items, categories)
    # A failed call is not an answer: only ids from answered batches can be skips.
    parked = count_skips([video_id for video_id in passed if video_id not in labels and video_id not in failed], counts)
    rows = [build_video_row(video_id, found[video_id], labels[video_id], posts[video_id][0])
            for video_id in passed if video_id in labels]
    return rows, parked, bool(failed)


def import_batch(batch: list[str], posts: dict, categories: list[str], counts: dict[str, int]) -> tuple[list[dict], list[dict], bool]:
    """(video rows, parked rows, any label call failed) for one batch of ids; raises ImportBatchFailed."""
    try:
        log.debug("trying: found = youtube.fetch_details(batch)")
        found = youtube.fetch_details(batch)
        passed, parked = check_batch(batch, found)
        rows, skipped, label_failed = label_and_build(passed, found, posts, categories, counts)
    except claude_cli.UsageLimitError as exc:
        log.error("claude usage limit reached at batch starting %s: %s", batch[0], exc)
        raise
    except (youtube.YouTubeError, claude_cli.CliError) as exc:
        log.error("import batch failed (%d videos, first id %s): %s", len(batch), batch[0], exc)
        raise ImportBatchFailed(str(exc)) from exc
    return rows, parked + skipped, label_failed


def import_all(client: AppClient, ids: list[str], posts: dict, categories: list[str]) -> list[int]:
    """Check, label and upload ids batch by batch; returns the numbers of batches that failed."""
    counts, failed = hn_state.read_skip_counts(), []
    step = youtube.MAX_IDS_PER_CALL
    for number, offset in enumerate(range(0, len(ids), step), start=1):
        try:
            log.debug("trying: rows, parked, label_failed = import_batch(ids[offs")
            rows, parked, label_failed = import_batch(ids[offset:offset + step], posts, categories, counts)
        except ImportBatchFailed as exc:
            log.error("import batch %d failed, retries next run: %s", number, exc)
            failed.append(number)
            continue
        client.upload(rows, parked)  # an AppError stops the run before counts or checkpoint move
        hn_state.write_skip_counts(counts)
        if label_failed:  # the good rows are uploaded; only the failed ids wait for the next run
            log.error("import batch %d had failed label calls, those ids retry next run", number)
            failed.append(number)
    return failed
