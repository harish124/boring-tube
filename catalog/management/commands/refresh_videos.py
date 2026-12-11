"""Re-fetch every Video's details from YouTube (videos.list, 50 ids per call) and mark the dead ones unavailable."""
from django.core.management.base import BaseCommand

from catalog import youtube
from catalog.models import Video


class Command(BaseCommand):
    help = "Refresh stored details of every Video; mark deleted, private or non-embeddable ones."

    def handle(self, *args, **options):
        videos = list(Video.objects.all())
        step = youtube.MAX_IDS_PER_CALL
        for i in range(0, len(videos), step):
            batch = videos[i:i + step]
            found = youtube.fetch_details([v.youtube_id for v in batch])
            for v in batch:
                d = found.get(v.youtube_id)
                if d is None or not d.embeddable:
                    v.unavailable = True
                else:
                    v.title, v.description = d.title, d.description
                    v.duration_seconds, v.views, v.likes = d.duration_seconds, d.views, d.likes
                    v.uploaded_at, v.unavailable = d.uploaded_at, False
                v.save()
        self.stdout.write(f"Refreshed {len(videos)} videos.")
