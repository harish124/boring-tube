"""The Feeder's real rows through the App's real upload view, and the shared skip limit through known-ids."""
import json
from dataclasses import replace
from datetime import date

from django.test import TestCase

from catalog.models import Category, ImportToken, ParkedVideo, Video
from contract import upload
from feeder import youtube

UPLOAD_URL = "/api/videos/"
KNOWN_IDS_URL = "/api/known-ids/"
VIDEO_ID = "vid00000001"
PARKED_ID = "pk000000001"


def details():
    return youtube.VideoDetails(title="A talk", description="About", duration_seconds=600, views=1000, likes=50,
                                uploaded_at=date(2024, 5, 1), embeddable=True)


class UploadContractTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Science")
        self.auth = {"headers": {"Authorization": f"Bearer {ImportToken.issue()}"}}

    def post(self, videos=(), parked=()):
        body = json.dumps({"videos": list(videos), "parked": list(parked)})
        return self.client.post(UPLOAD_URL, body, content_type="application/json", **self.auth).json()

    def test_new_video_row_is_stored_with_every_field(self):
        answer = self.post([upload.new_video_row(VIDEO_ID, "Science", details(), 120)])
        self.assertEqual(answer, {"accepted": [VIDEO_ID], "rejected": []})
        stored = Video.objects.get()
        self.assertEqual((stored.title, stored.views, stored.hn_points, stored.hidden), ("A talk", 1000, 120, False))

    def test_refresh_row_updates_the_stored_video_and_keeps_category_and_points(self):
        self.post([upload.new_video_row(VIDEO_ID, "Science", details(), 120)])
        other = Category.objects.create(name="Music")
        Video.objects.update(category=other)
        newer = replace(details(), views=5000)
        self.assertEqual(self.post([upload.refresh_row(VIDEO_ID, newer)])["rejected"], [])
        stored = Video.objects.get()
        self.assertEqual((stored.views, stored.category, stored.hn_points, stored.unavailable), (5000, other, 120, False))

    def test_unavailable_row_flags_the_stored_video(self):
        self.post([upload.new_video_row(VIDEO_ID, "Science", details(), None)])
        self.assertEqual(self.post([upload.unavailable_row(VIDEO_ID)])["rejected"], [])
        self.assertTrue(Video.objects.get().unavailable)

    def test_parked_row_is_stored(self):
        self.assertEqual(self.post(parked=[upload.parked_row(PARKED_ID, upload.FeederParkReason.TOO_SHORT, 1)])["rejected"], [])
        self.assertEqual(ParkedVideo.objects.get().reason, "TOO_SHORT")

    def test_label_skipped_id_hides_from_known_ids_only_at_the_contract_limit(self):
        def known():
            return self.client.get(KNOWN_IDS_URL, **self.auth).json()["ids"]

        below = upload.parked_row(PARKED_ID, upload.FeederParkReason.LABELLING_FAILED, upload.MAX_LABEL_SKIPS - 1)
        self.post(parked=[below])
        self.assertEqual(known(), [])
        ParkedVideo.objects.update(attempts=upload.MAX_LABEL_SKIPS)
        self.assertEqual(known(), [PARKED_ID])

    def test_upload_over_the_row_cap_is_refused(self):
        rows = [upload.parked_row(f"pk{n:09d}", upload.FeederParkReason.TOO_SHORT, 1) for n in range(upload.MAX_ROWS_PER_UPLOAD + 1)]
        body = json.dumps({"parked": rows})
        self.assertEqual(self.client.post(UPLOAD_URL, body, content_type="application/json", **self.auth).status_code, 400)
