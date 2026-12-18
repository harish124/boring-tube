"""Upload the new videos from Hacker News stories to the App: check them on YouTube, label them and send them in batches."""
import logging
from dataclasses import dataclass
from contract import upload
from contract.upload import FeederParkReason
from feeder import labelling, saved_labels, youtube
from feeder.batches import run_in_batches
from feeder.run_history import FeederRunHistory
from feeder.app_client import AppClient

# A video never skipped before has no entry in the skip counts.
NO_COUNT = 0
log = logging.getLogger("feeder.uploader")
# Under a minute is a Short or a clip, not something worth browsing a Listing for.
MIN_DURATION_SECONDS = youtube.SECONDS_PER_MINUTE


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


@dataclass(frozen=True)
class LabelReport:
    """What the label phase did: every saved label, parked rows for ids skipped for the last time, and ids whose call failed."""
    labels: dict[str, str]
    parked: list[dict]
    failed_ids: set[str]


def label_new_videos(history: FeederRunHistory, posts: dict, ids: list[str]) -> LabelReport:
    """Label the ids with no saved label, from their Hacker News titles; each batch of answers is saved at once."""
    path = history.saved_file(saved_labels.SAVED_FILE)
    labels = saved_labels.load(path)
    items = [labelling.LabelInput(video_id, posts[video_id][1]) for video_id in ids if video_id not in labels]
    answered, failed_ids = labelling.label_all(items, labels, lambda batch: saved_labels.save(path, batch))
    counts = history.skip_counts()
    # A failed call is not an answer: only ids from answered batches can be skips.
    skipped = [one.youtube_id for one in items if one.youtube_id not in answered and one.youtube_id not in failed_ids]
    parked = _count_skips(skipped, counts)
    history.save_skip_counts(counts)
    return LabelReport({**labels, **answered}, parked, failed_ids)


def _upload_batch(batch: list[str], posts: dict, labels: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """(video rows, parked rows) for one batch of labelled ids."""
    found = youtube.fetch_details(batch)
    passed, parked = _check_batch(batch, found)
    rows = [upload.new_video_row(video_id, labels[video_id], found[video_id], posts[video_id][0]) for video_id in passed]
    return rows, parked


@dataclass(frozen=True)
class UploadReport:
    """What one upload did; failed_batches are batch numbers whose ids retry next run."""
    found: int
    new: int
    uploaded: int
    parked: int
    failed_batches: list[int]
    label_failed: int


def upload_new_videos(client: AppClient, history: FeederRunHistory, stories: list[tuple[str, int, str]],
                      known_ids: set[str]) -> UploadReport:
    """Label the videos in stories that the App does not hold, then check and upload the labelled ones batch by batch."""
    posts = select_top_posts(stories)
    ids = fresh_ids(posts, known_ids)
    label_report = label_new_videos(history, posts, ids)
    if label_report.parked:
        client.upload([], label_report.parked)
    labelled = [video_id for video_id in ids if video_id in label_report.labels]
    uploaded, parked_total = 0, len(label_report.parked)

    def upload_one(batch: list[str]) -> bool:
        nonlocal uploaded, parked_total
        rows, parked = _upload_batch(batch, posts, label_report.labels)
        client.upload(rows, parked)  # an AppError stops the run before the last-run time moves
        uploaded, parked_total = uploaded + len(rows), parked_total + len(parked)
        return True

    failed = run_in_batches(labelled, youtube.MAX_IDS_PER_CALL, upload_one, (youtube.YouTubeError,))
    return UploadReport(len(posts), len(ids), uploaded, parked_total, [number for number, _ in failed],
                        len(label_report.failed_ids))
