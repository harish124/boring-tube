"""Import Hacker News stories that link to YouTube into Miscellaneous (videos.list only, never search.list)."""
import logging
import time
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from catalog import claude_cli, hacker_news, hn_state, labelling, youtube
from catalog.models import MISCELLANEOUS, Category, ParkedVideo, Video

log = logging.getLogger("catalog.import_hn")
# Under a minute is a Short or a clip, not something worth browsing a Listing for.
MIN_DURATION_SECONDS = youtube.SECONDS_PER_MINUTE
# Three skips: one can be a fluke of the model, three means this title will not get a label.
MAX_LABEL_SKIPS = 3
SKIP_REASONS = ("duplicate", "already_in_catalog", "parked", "unavailable", "too_short", "not_embeddable")
# A non-embeddable video is parked as UNAVAILABLE: it can never play in the Catalog.
PARK_CODE = {
    "unavailable": ParkedVideo.ErrorCode.UNAVAILABLE,
    "not_embeddable": ParkedVideo.ErrorCode.UNAVAILABLE,
    "too_short": ParkedVideo.ErrorCode.TOO_SHORT,
}


def skip_reason(details: youtube.VideoDetails | None) -> str | None:
    """Why a checked video must not be imported, or None if it qualifies."""
    if details is None:
        return "unavailable"
    if details.duration_seconds < MIN_DURATION_SECONDS:
        return "too_short"
    if not details.embeddable:
        return "not_embeddable"
    return None


def build_video(video_id: str, details: youtube.VideoDetails, category: Category, points: int) -> Video:
    return Video(
        youtube_id=video_id, category=category, title=details.title, description=details.description,
        duration_seconds=details.duration_seconds, views=details.views, likes=details.likes,
        uploaded_at=details.uploaded_at, hn_points=points,
    )


def select_top_posts(stories: list[tuple[str, int, str]]) -> dict[str, tuple[int, str]]:
    """(points, title) of the highest-scoring post per video id across every post of it."""
    top_post_by_id: dict[str, tuple[int, str]] = {}
    for url, points, title in stories:
        video_id = youtube.extract_video_id(url)
        if video_id and points >= top_post_by_id.get(video_id, (0, ""))[0]:
            top_post_by_id[video_id] = (points, title)
    return top_post_by_id


def new_ids(urls: list[str]) -> tuple[int, list[str], Counter]:
    """(found, ids worth checking, skip counts) after dropping duplicates and ids already in the Catalog."""
    found_ids = [video_id for video_id in map(youtube.extract_video_id, urls) if video_id]
    unique = list(dict.fromkeys(found_ids))
    known = set(Video.objects.values_list("youtube_id", flat=True))
    parked = set(ParkedVideo.objects.exclude(error_code=ParkedVideo.ErrorCode.LABEL_SKIPPED, attempts__lt=MAX_LABEL_SKIPS)
                 .values_list("youtube_id", flat=True))
    fresh = [video_id for video_id in unique if video_id not in known and video_id not in parked]
    skipped = Counter(duplicate=len(found_ids) - len(unique), already_in_catalog=len(known.intersection(unique)))
    skipped["parked"] = len(unique) - len(fresh) - skipped["already_in_catalog"]
    return len(found_ids), fresh, skipped


class Command(BaseCommand):
    help = "Import Hacker News stories linking to YouTube into Miscellaneous."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--incremental", action="store_true", help="Only stories since the last successful run.")
        mode.add_argument("--full", action="store_true", help="Page through all Hacker News history in time slices.")

    @staticmethod
    def since(incremental: bool) -> int | None:
        last_run = hn_state.read_last_run() if incremental else None
        return None if last_run is None else last_run - hn_state.OVERLAP_SECONDS

    def fetch(self, options) -> tuple[list[tuple[str, int, str]], list[str]]:
        if options["full"]:
            return hacker_news.fetch_all_stories()
        return hacker_news.fetch_stories(self.since(options["incremental"]))

    def handle(self, *args, **options):
        started = int(time.time())
        if not Category.objects.filter(name=MISCELLANEOUS).exists():
            raise CommandError(f"The built-in {MISCELLANEOUS} Category is missing; restore it before importing.")
        try:
            stories, failed_pages = self.fetch(options)
        except hacker_news.HackerNewsError as exc:
            log.error("hacker news fetch failed: %s", exc)
            raise CommandError(str(exc)) from exc
        found, fresh, skipped = new_ids([story[0] for story in stories])
        posts = select_top_posts(stories)
        imported, failed = self.import_batches(fresh, skipped, posts)
        counts = ", ".join(f"{reason} {skipped[reason]}" for reason in SKIP_REASONS)
        self.stdout.write(f"Found {found}, imported {imported}. Skipped: {counts}.")
        if failed or failed_pages:
            raise CommandError(f"failed hacker news pages {failed_pages}, import batches {failed}")
        if not options["full"]:  # a full run is not an incremental checkpoint
            hn_state.write_last_run(started)

    @staticmethod
    def check_batch(batch: list[str], found: dict, skipped: Counter) -> list[str]:
        """Park the ids YouTube rejects and return the ids that passed."""
        passed = []
        for video_id in batch:
            reason = skip_reason(found.get(video_id))
            if reason:
                skipped[reason] += 1
                # update_or_create: a stale LABEL_SKIPPED row becomes the permanent rejection reason.
                ParkedVideo.objects.update_or_create(youtube_id=video_id, defaults={"error_code": PARK_CODE[reason]})
            else:
                passed.append(video_id)
        return passed

    @staticmethod
    def count_skips(video_ids: list[str]) -> None:
        """Each unlabelled id gains one attempt; at MAX_LABEL_SKIPS it stays parked and is no longer sent."""
        for video_id in video_ids:
            parked, created = ParkedVideo.objects.get_or_create(
                youtube_id=video_id, defaults={"error_code": ParkedVideo.ErrorCode.LABEL_SKIPPED})
            if not created:
                parked.attempts += 1
                parked.save(update_fields=["attempts"])

    @staticmethod
    def label_and_build(passed: list[str], found: dict, posts: dict[str, tuple[int, str]]) -> tuple[list[Video], bool]:
        """(Videos for the ids Claude labelled, whether a label batch failed); others wait for the next run."""
        categories = {category.name: category for category in Category.objects.all()}
        items = [labelling.LabelInput(video_id, posts[video_id][1], found[video_id].title) for video_id in passed]
        labels, failed = labelling.label_all(items, list(categories))
        # A failed call is not an answer: only ids from answered batches can be skips.
        Command.count_skips([video_id for video_id in passed if video_id not in labels and video_id not in failed])
        videos = [build_video(video_id, found[video_id], categories[labels[video_id]], posts[video_id][0])
                  for video_id in passed if video_id in labels]
        return videos, bool(failed)

    def import_batches(self, ids: list[str], skipped: Counter, posts: dict[str, tuple[int, str]]) -> tuple[int, list[int]]:
        step = youtube.MAX_IDS_PER_CALL
        imported, failed = 0, []
        for number, offset in enumerate(range(0, len(ids), step), start=1):
            batch = ids[offset:offset + step]
            try:
                found = youtube.fetch_details(batch)
                keep, label_failed = self.label_and_build(self.check_batch(batch, found, skipped), found, posts)
            except claude_cli.UsageLimitError as exc:
                log.error("claude usage limit reached at batch %d: %s", number, exc)
                raise CommandError(f"Claude usage limit reached; stopping the run: {exc}") from exc
            except (youtube.YouTubeError, claude_cli.CliError) as exc:
                log.error("import batch %d failed (%d videos, first id %s): %s", number, len(batch), batch[0], exc)
                failed.append(number)
                continue
            if label_failed:
                log.error("import batch %d had failed label calls; those videos retry next run", number)
                failed.append(number)
            before = Video.objects.count()
            Video.objects.bulk_create(keep, ignore_conflicts=True)
            imported += Video.objects.count() - before
        return imported, failed
