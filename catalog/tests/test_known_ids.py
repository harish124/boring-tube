"""Paged known and parked ids endpoint, through the Django test client."""
from datetime import date

from django.test import TestCase

from catalog.models import Category, ImportToken, ParkedVideo, Video

KNOWN_IDS_URL = "/api/known-ids/"
PAGE_SIZE = 1000


class KnownIdsTests(TestCase):
    def setUp(self):
        self.category = Category.objects.get(name="Miscellaneous")
        self.auth = {"headers": {"Authorization": f"Bearer {ImportToken.issue()}"}}

    def add_videos(self, ids):
        Video.objects.bulk_create(
            Video(youtube_id=i, category=self.category, title=i, uploaded_at=date(2024, 1, 1)) for i in ids
        )

    def add_parked(self, ids):
        ParkedVideo.objects.bulk_create(
            ParkedVideo(youtube_id=i, error_code=ParkedVideo.ErrorCode.TOO_SHORT) for i in ids
        )

    def get(self, cursor=None, **extra):
        params = {**({"after": cursor} if cursor else {}), **extra}
        return self.client.get(KNOWN_IDS_URL, params, **self.auth)

    def test_videos_only_leaves_out_parked_ids(self):
        self.add_videos(["vid00000001"])
        self.add_parked(["pk000000001"])
        self.assertEqual(self.get(videos_only="1").json()["ids"], ["vid00000001"])
        self.assertEqual(self.get().json()["ids"], ["pk000000001", "vid00000001"])
        self.assertEqual(self.get(videos_only="0").json()["ids"], ["pk000000001", "vid00000001"])

    def follow_cursors(self):
        ids, cursor, sizes = [], None, []
        while True:
            body = self.get(cursor).json()
            ids += body["ids"]
            sizes.append(len(body["ids"]))
            cursor = body["next"]
            if cursor is None:
                return ids, sizes

    def test_small_catalog_returns_known_and_parked_with_no_next(self):
        self.add_videos(["vid_a"])
        self.add_parked(["park_b"])
        self.assertEqual(self.get().json(), {"ids": ["park_b", "vid_a"], "next": None})

    def test_page_holds_at_most_1000_and_cursors_return_each_id_once(self):
        self.add_videos([f"v{n:05d}" for n in range(PAGE_SIZE + 5)])
        self.add_parked([f"p{n:05d}" for n in range(PAGE_SIZE)])
        ids, sizes = self.follow_cursors()
        self.assertLessEqual(max(sizes), PAGE_SIZE)
        self.assertEqual(len(ids), 2 * PAGE_SIZE + 5)
        self.assertEqual(len(set(ids)), len(ids))

    def test_exactly_one_full_page_has_no_next(self):
        self.add_videos([f"v{n:05d}" for n in range(PAGE_SIZE)])
        self.assertIsNone(self.get().json()["next"])

    def test_id_both_known_and_parked_appears_once(self):
        self.add_videos(["same"])
        self.add_parked(["same"])
        self.assertEqual(self.get().json()["ids"], ["same"])

    def test_unparked_id_no_longer_appears(self):
        self.add_parked(["gone", "kept"])
        ParkedVideo.objects.filter(youtube_id="gone").delete()
        self.assertEqual(self.get().json()["ids"], ["kept"])

    def test_label_skipped_below_three_attempts_is_not_known_but_three_is(self):
        ParkedVideo.objects.create(youtube_id="skip1", error_code="LABELLING_FAILED", attempts=2)
        ParkedVideo.objects.create(youtube_id="skip3", error_code="LABELLING_FAILED", attempts=3)
        self.assertEqual(self.get().json()["ids"], ["skip3"])

    def test_missing_token_gets_401(self):
        self.assertEqual(self.client.get(KNOWN_IDS_URL).status_code, 401)

    def test_wrong_token_gets_401(self):
        resp = self.client.get(KNOWN_IDS_URL, headers={"Authorization": "Bearer nope"})
        self.assertEqual(resp.status_code, 401)
