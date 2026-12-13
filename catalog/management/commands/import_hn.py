"""Import Hacker News stories that link to YouTube into Miscellaneous (videos.list only, never search.list)."""
import logging
import time
from collections import Counter

from django.core.management.base import BaseCommand, CommandError

from catalog import hacker_news, hn_state, youtube
from catalog.models import MISCELLANEOUS, Category, ParkedVideo, Video

log = logging.getLogger("catalog.import_hn")
# Under a minute is a Short or a clip, not something worth browsing a Listing for.
MIN_DURATION_SECONDS = youtube.SECONDS_PER_MINUTE
SKIP_REASONS = ("duplicate", "already_in_catalog", "unavailable", "too_short", "not_embeddable")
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


def highest_points(stories: list[tuple[str, int]]) -> dict[str, int]:
    """Best points per video id across every post of it."""
    best: dict[str, int] = {}
    for url, points in stories:
        video_id = youtube.extract_video_id(url)
        if video_id:
            best[video_id] = max(points, best.get(video_id, 0))
    return best


def new_ids(urls: list[str]) -> tuple[int, list[str], Counter]:
    """(found, ids worth checking, skip counts) after dropping duplicates and ids already in the Catalog."""
    found_ids = [video_id for video_id in map(youtube.extract_video_id, urls) if video_id]
    unique = list(dict.fromkeys(found_ids))
    known = set(Video.objects.values_list("youtube_id", flat=True))
    parked = set(ParkedVideo.objects.values_list("youtube_id", flat=True))
    fresh = [video_id for video_id in unique if video_id not in known and video_id not in parked]
    skipped = Counter(duplicate=len(found_ids) - len(unique), already_in_catalog=len(unique) - len(fresh))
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

    def fetch(self, options) -> tuple[list[tuple[str, int]], list[int]]:
        if options["full"]:
            return hacker_news.fetch_all_stories()
        return hacker_news.fetch_stories(self.since(options["incremental"]))

    def handle(self, *args, **options):
        started = int(time.time())
        category = Category.objects.filter(name=MISCELLANEOUS).first()
        if category is None:
            raise CommandError(f"The built-in {MISCELLANEOUS} Category is missing; restore it before importing.")
        try:
            stories, failed_pages = self.fetch(options)
        except hacker_news.HackerNewsError as exc:
            raise CommandError(str(exc)) from exc
        found, fresh, skipped = new_ids([url for url, _ in stories])
        points = highest_points(stories)
        imported, failed = self.import_batches(fresh, category, skipped, points)
        counts = ", ".join(f"{reason} {skipped[reason]}" for reason in SKIP_REASONS)
        self.stdout.write(f"Found {found}, imported {imported}. Skipped: {counts}.")
        if failed or failed_pages:
            raise CommandError(f"failed hacker news pages {failed_pages}, videos.list batches {failed}")
        if not options["full"]:  # a full run is not an incremental checkpoint
            hn_state.write_last_run(started)

    def import_batches(self, ids: list[str], category: Category, skipped: Counter, points: dict[str, int]) -> tuple[int, list[int]]:
        step = youtube.MAX_IDS_PER_CALL
        imported, failed = 0, []
        for number, offset in enumerate(range(0, len(ids), step), start=1):
            batch = ids[offset:offset + step]
            try:
                found = youtube.fetch_details(batch)
            except youtube.YouTubeError as exc:
                log.error("import batch %d failed (%d videos, first id %s): %s", number, len(batch), batch[0], exc)
                failed.append(number)
                continue
            keep = []
            for video_id in batch:
                reason = skip_reason(found.get(video_id))
                if reason:
                    skipped[reason] += 1
                    ParkedVideo.objects.get_or_create(youtube_id=video_id, defaults={"error_code": PARK_CODE[reason]})
                else:
                    keep.append(build_video(video_id, found[video_id], category, points[video_id]))
            before = Video.objects.count()
            Video.objects.bulk_create(keep, ignore_conflicts=True)
            imported += Video.objects.count() - before
        return imported, failed
