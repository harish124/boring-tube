"""The Catalog's row rules, called directly with no HTTP client: insert or update, parked overwrite, rejects."""
from django.test import TestCase

from catalog.models import Category, ParkedVideo, Video
from catalog.rows import apply_rows
from catalog.tests.test_upload_api import FIRST_ID, PARKED_ID, parked_row, video_row


class ApplyRowsTests(TestCase):
    def setUp(self):
        Category.objects.create(name="Science")

    def test_new_video_row_is_stored_and_accepted(self):
        accepted, rejected = apply_rows([video_row()], [])
        self.assertEqual((accepted, rejected), ([FIRST_ID], []))
        self.assertEqual(Video.objects.get(youtube_id=FIRST_ID).title, "A talk")

    def test_second_row_for_a_stored_id_updates_only_the_fields_it_carries(self):
        apply_rows([video_row()], [])
        Video.objects.filter(youtube_id=FIRST_ID).update(hidden=True)
        apply_rows([{"youtube_id": FIRST_ID, "views": 5000}], [])
        video = Video.objects.get(youtube_id=FIRST_ID)
        self.assertEqual((video.views, video.title, video.hidden), (5000, "A talk", True))

    def test_new_category_name_creates_the_category_and_later_rows_share_it(self):
        accepted, rejected = apply_rows([video_row(category="Cooking"), video_row("vid00000002", category=" cooking ")], [])
        self.assertEqual((accepted, rejected), ([FIRST_ID, "vid00000002"], []))
        self.assertEqual(Category.objects.filter(name__iexact="cooking").count(), 1)

    def test_blank_or_over_long_category_name_is_rejected_and_creates_nothing(self):
        before = Category.objects.count()
        accepted, rejected = apply_rows([video_row("bad00000001", category=" "), video_row("bad00000002", category="x" * 101), video_row()], [])
        self.assertEqual(accepted, [FIRST_ID])
        self.assertEqual([row["youtube_id"] for row in rejected], ["bad00000001", "bad00000002"])
        self.assertEqual(Category.objects.count(), before)

    def test_labelling_failed_row_is_replaced_by_a_final_reason(self):
        ParkedVideo.objects.create(youtube_id=PARKED_ID, reason="LABELLING_FAILED", attempts=2)
        apply_rows([], [parked_row(reason="TOO_SHORT")])
        self.assertEqual(ParkedVideo.objects.get(youtube_id=PARKED_ID).reason, "TOO_SHORT")

    def test_final_parked_row_is_kept_when_the_same_id_is_parked_again(self):
        ParkedVideo.objects.create(youtube_id=PARKED_ID, reason="UNAVAILABLE", attempts=1)
        apply_rows([], [parked_row(reason="TOO_SHORT")])
        self.assertEqual(ParkedVideo.objects.get(youtube_id=PARKED_ID).reason, "UNAVAILABLE")

    def test_parked_row_with_unknown_reason_is_rejected(self):
        accepted, rejected = apply_rows([], [parked_row(reason="NOPE")])
        self.assertEqual((accepted, [row["youtube_id"] for row in rejected]), ([], [PARKED_ID]))
