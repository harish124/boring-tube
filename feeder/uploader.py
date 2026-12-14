"""Upload the new videos from Hacker News stories to the App: check them on YouTube, label them and send them in batches."""
import logging
from dataclasses import dataclass
from contract import upload
from contract.upload import FeederParkReason
from feeder import claude_cli, labelling, youtube
from feeder.run_history import FeederRunHistory
from feeder.app_client import AppClient

# A video never skipped before has no entry in the skip counts.
NO_COUNT = 0
log = logging.getLogger("feeder.uploader")
# Under a minute is a Short or a clip, not something worth browsing a Listing for.
MIN_DURATION_SECONDS = youtube.SECONDS_PER_MINUTE


class _BatchFailed(Exception):
    """YouTube or the Claude CLI failed for one batch; its ids retry next run."""


def _skip_reason(details: youtube.VideoDetails | None) -> FeederParkReason | None:
    """Why a checked video must not be imported, or None if it qualifies."""
    if details is None:
        return FeederParkReason.UNAVAILABLE
    if details.duration_seconds < MIN_DURATION_SECONDS:
        return FeederParkReason.TOO_SHORT
    if not details.embeddable:
        log.debug("video %s cannot be embedded, parking as unavailable", details.title)
        return FeederParkReason.UNAVAILABLE
    log.debug("video qualifies: %s", details.title)
    return None


def _select_top_posts(stories: list[tuple[str, int, str]]) -> dict[str, tuple[int, str]]:
    """(points, title) of the highest-scoring post per video id across every post of it."""
    top_post_by_id: dict[str, tuple[int, str]] = {}
    for url, points, title in stories:
        video_id = youtube.extract_video_id(url)
        if video_id and points >= top_post_by_id.get(video_id, (0, ""))[0]:
            top_post_by_id[video_id] = (points, title)
    return top_post_by_id


def _fresh_ids(posts: dict[str, tuple[int, str]], known_ids: set[str]) -> list[str]:
    """Ids from the stories that the App does not hold, in first-seen order."""
    return [video_id for video_id in posts if video_id not in known_ids]


def _check_batch(batch: list[str], found: dict) -> tuple[list[str], list[dict]]:
    """(ids that passed, parked rows for the ids YouTube rejects)."""
    passed, parked = [], []
    for video_id in batch:
        reason = _skip_reason(found.get(video_id))
        if reason:
            parked.append(upload.parked_row(video_id, reason, 1))
        else:
            passed.append(video_id)
    return passed, parked


def _count_skips(video_ids: list[str], counts: dict[str, int]) -> list[dict]:
    """Add one skip per id; ids that reach upload.MAX_LABEL_SKIPS come back as parked rows to upload."""
    parked = []
    for video_id in video_ids:
        counts[video_id] = counts.get(video_id, NO_COUNT) + 1
        if counts[video_id] >= upload.MAX_LABEL_SKIPS:
            parked.append(upload.parked_row(video_id, FeederParkReason.LABELLING_FAILED, counts[video_id]))
    return parked


def _label_and_build(passed: list[str], found: dict, posts: dict, categories: list[str],
                    counts: dict[str, int]) -> tuple[list[dict], list[dict], bool]:
    """(video rows for the ids Claude labelled, parked rows for ids skipped for the last time, any label call failed)."""
    items = [labelling.LabelInput(video_id, posts[video_id][1], found[video_id].title) for video_id in passed]
    labels, failed = labelling.label_all(items, categories)
    # A failed call is not an answer: only ids from answered batches can be skips.
    parked = _count_skips([video_id for video_id in passed if video_id not in labels and video_id not in failed], counts)
    rows = [upload.new_video_row(video_id, labels[video_id], found[video_id], posts[video_id][0])
            for video_id in passed if video_id in labels]
    return rows, parked, bool(failed)


def _upload_batch(batch: list[str], posts: dict, categories: list[str], counts: dict[str, int]) -> tuple[list[dict], list[dict], bool]:
    """(video rows, parked rows, any label call failed) for one batch of ids; raises _BatchFailed."""
    try:
        log.debug("trying: found = youtube.fetch_details(batch)")
        found = youtube.fetch_details(batch)
        passed, parked = _check_batch(batch, found)
        rows, skipped, label_failed = _label_and_build(passed, found, posts, categories, counts)
    except claude_cli.UsageLimitError as exc:
        log.error("claude usage limit reached at batch starting %s: %s", batch[0], exc)
        raise
    except (youtube.YouTubeError, claude_cli.CliError) as exc:
        log.error("import batch failed (%d videos, first id %s): %s", len(batch), batch[0], exc)
        raise _BatchFailed(str(exc)) from exc
    return rows, parked + skipped, label_failed


@dataclass(frozen=True)
class UploadReport:
    """What one upload did; failed_batches are batch numbers whose ids retry next run."""
    found: int
    new: int
    uploaded: int
    parked: int
    failed_batches: list[int]


def upload_new_videos(client: AppClient, history: FeederRunHistory, stories: list[tuple[str, int, str]], categories: list[str],
                      known_ids: set[str]) -> UploadReport:
    """Check, label and upload the videos in stories that the App does not hold, batch by batch."""
    posts = _select_top_posts(stories)
    ids = _fresh_ids(posts, known_ids)
    counts, failed, uploaded, parked_total = history.skip_counts(), [], 0, 0
    step = youtube.MAX_IDS_PER_CALL
    for number, offset in enumerate(range(0, len(ids), step), start=1):
        try:
            log.debug("trying: rows, parked, label_failed = _upload_batch(ids[offs")
            rows, parked, label_failed = _upload_batch(ids[offset:offset + step], posts, categories, counts)
        except _BatchFailed as exc:
            log.error("import batch %d failed, retries next run: %s", number, exc)
            failed.append(number)
            continue
        client.upload(rows, parked)  # an AppError stops the run before counts or the last-run time move
        uploaded, parked_total = uploaded + len(rows), parked_total + len(parked)
        history.save_skip_counts(counts)
        if label_failed:  # the good rows are uploaded; only the failed ids wait for the next run
            log.error("import batch %d had failed label calls, those ids retry next run", number)
            failed.append(number)
    return UploadReport(len(posts), len(ids), uploaded, parked_total, failed)
