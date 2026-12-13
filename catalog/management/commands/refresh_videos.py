"""Re-fetch every Video's details from YouTube (videos.list, 50 ids per call) and mark the dead ones unavailable."""
import logging

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog import youtube
from catalog.models import Video

log = logging.getLogger("catalog.refresh")
UPDATED_FIELDS = ["title", "description", "duration_seconds", "views", "likes", "uploaded_at", "unavailable"]


class Command(BaseCommand):
    help = "Refresh stored details of every Video; mark deleted, private or non-embeddable ones unavailable."

    def handle(self, *args, **options):
        videos = list(Video.objects.all())
        step = youtube.MAX_IDS_PER_CALL
        failed = []
        for batch_number, offset in enumerate(range(0, len(videos), step), start=1):
            batch = videos[offset:offset + step]
            try:
                log.debug("trying: found = youtube.fetch_details([video.youtube_id fo")
                found = youtube.fetch_details([video.youtube_id for video in batch])
            except youtube.YouTubeError as exc:
                log.error("refresh batch %d failed (%d videos, first id %s): %s", batch_number, len(batch), batch[0].youtube_id, exc)
                failed.append(batch_number)
                continue
            for video in batch:
                details = found.get(video.youtube_id)
                if details is None or not details.embeddable:
                    video.unavailable = True
                else:
                    video.title, video.description = details.title, details.description
                    video.duration_seconds, video.views, video.likes = details.duration_seconds, details.views, details.likes
                    video.uploaded_at, video.unavailable = details.uploaded_at, False
            with transaction.atomic():
                Video.objects.bulk_update(batch, UPDATED_FIELDS)
        self.stdout.write(f"Refreshed {len(videos)} videos.")
        if failed:
            raise CommandError(f"{len(failed)} batch(es) failed: {failed}")
