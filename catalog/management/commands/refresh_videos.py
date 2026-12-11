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
        for n, i in enumerate(range(0, len(videos), step), start=1):
            batch = videos[i:i + step]
            try:
                found = youtube.fetch_details([v.youtube_id for v in batch])
            except youtube.YouTubeError as exc:
                log.error("refresh batch %d failed (%d videos, first id %s): %s", n, len(batch), batch[0].youtube_id, exc)
                failed.append(n)
                continue
            for v in batch:
                d = found.get(v.youtube_id)
                if d is None or not d.embeddable:
                    v.unavailable = True
                else:
                    v.title, v.description = d.title, d.description
                    v.duration_seconds, v.views, v.likes = d.duration_seconds, d.views, d.likes
                    v.uploaded_at, v.unavailable = d.uploaded_at, False
            with transaction.atomic():
                Video.objects.bulk_update(batch, UPDATED_FIELDS)
        self.stdout.write(f"Refreshed {len(videos)} videos.")
        if failed:
            raise CommandError(f"{len(failed)} batch(es) failed: {failed}")
