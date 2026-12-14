"""POST /api/videos/: the Feeder uploads finished Videos and parked ids.

Request JSON:
  {"videos": [{"youtube_id", "category" (a Category name), "title", "description",
               "duration_seconds", "views", "likes", "uploaded_at" (YYYY-MM-DD), "hn_points" (or null)}],
   "parked": [{"youtube_id", "error_code", "attempts"}]}
Reply JSON (200):
  {"accepted": ["<youtube_id>", ...], "rejected": [{"youtube_id": "...", "reason": "..."}]}
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import DataError, IntegrityError
from django.test import TestCase

from catalog.models import Category, ParkedVideo, Video
from catalog.tests.test_import_token import create_token_in_admin

UPLOAD_URL = "/api/videos/"
MAX_PER_CALL = 50
HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_METHOD_NOT_ALLOWED = 405
FIRST_ID = "vid00000001"
PARKED_ID = "pk000000001"


def video_row(youtube_id=FIRST_ID, category="Science", **overrides):
    row = {
        "youtube_id": youtube_id, "category": category, "title": "A talk", "description": "About things",
        "duration_seconds": 600, "views": 1000, "likes": 50, "uploaded_at": "2024-05-01", "hn_points": 120,
    }
    return {**row, **overrides}


def parked_row(youtube_id=PARKED_ID, error_code="TOO_SHORT", attempts=1):
    return {"youtube_id": youtube_id, "error_code": error_code, "attempts": attempts}


class UploadApiTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")
        Category.objects.create(name="Science")
        self.token = create_token_in_admin(self.client)
        self.client.logout()

    def post(self, body, token="default"):
        token = self.token if token == "default" else token
        extra = {"headers": {"Authorization": f"Bearer {token}"}} if token else {}
        return self.client.post(UPLOAD_URL, json.dumps(body), content_type="application/json", **extra)

    def test_valid_video_is_stored_with_all_fields_and_accepted(self):
        resp = self.post({"videos": [video_row()]})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"accepted": [FIRST_ID], "rejected": []})
        stored = Video.objects.get()
        self.assertEqual((stored.category.name, stored.title, stored.views, stored.hn_points), ("Science", "A talk", 1000, 120))

    def test_duplicate_upload_stores_nothing_twice_and_is_accepted(self):
        self.post({"videos": [video_row()]})
        resp = self.post({"videos": [video_row()]})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["accepted"], [FIRST_ID])
        self.assertEqual(Video.objects.count(), 1)

    def test_known_id_is_updated_with_the_uploaded_fields(self):
        self.post({"videos": [video_row()]})
        resp = self.post({"videos": [video_row(views=5000, likes=99, title="Renamed", unavailable=True)]})
        self.assertEqual(resp.json(), {"accepted": [FIRST_ID], "rejected": []})
        stored = Video.objects.get()
        self.assertEqual((stored.views, stored.likes, stored.title, stored.unavailable), (5000, 99, "Renamed", True))

    def test_update_row_may_leave_out_fields_and_keeps_the_rest(self):
        self.post({"videos": [video_row()]})
        self.post({"videos": [{"youtube_id": FIRST_ID, "views": 7}]})
        stored = Video.objects.get()
        self.assertEqual((stored.views, stored.title, stored.category.name), (7, "A talk", "Science"))

    def test_update_never_changes_hidden(self):
        self.post({"videos": [video_row()]})
        Video.objects.update(hidden=True)
        self.post({"videos": [video_row(views=1, hidden=False)]})
        self.assertTrue(Video.objects.get().hidden)

    def test_new_video_cannot_start_unavailable(self):
        self.post({"videos": [video_row(unavailable=True)]})
        self.assertFalse(Video.objects.get().unavailable)

    def test_update_on_an_already_invalid_stored_row_only_checks_sent_fields(self):
        self.post({"videos": [video_row()]})
        Video.objects.update(title="x" * 400)
        self.assertEqual(self.post({"videos": [{"youtube_id": FIRST_ID, "views": 7}]}).json()["accepted"], [FIRST_ID])

    def test_update_with_unknown_category_is_rejected_and_row_unchanged(self):
        self.post({"videos": [video_row()]})
        body = self.post({"videos": [video_row(category="Cooking", views=1)]}).json()
        self.assertEqual(body["accepted"], [])
        self.assertEqual(Video.objects.get().views, 1000)
        self.assertFalse(Category.objects.filter(name="Cooking").exists())

    def test_update_with_invalid_value_is_rejected_and_row_unchanged(self):
        self.post({"videos": [video_row()]})
        body = self.post({"videos": [video_row(views=-1)]}).json()
        self.assertEqual(body["accepted"], [])
        self.assertEqual(Video.objects.get().views, 1000)

    def test_update_with_bad_token_gets_401_and_row_unchanged(self):
        self.post({"videos": [video_row()]})
        resp = self.post({"videos": [video_row(views=5000)]}, token="wrong")
        self.assertEqual(resp.status_code, HTTP_UNAUTHORIZED)
        self.assertEqual(Video.objects.get().views, 1000)

    def test_unknown_category_is_rejected_and_no_category_created(self):
        resp = self.post({"videos": [video_row(category="Cooking"), video_row("vid00000002")]})
        body = resp.json()
        self.assertEqual(body["accepted"], ["vid00000002"])
        self.assertEqual([r["youtube_id"] for r in body["rejected"]], [FIRST_ID])
        self.assertFalse(Category.objects.filter(name="Cooking").exists())
        self.assertEqual(Video.objects.count(), 1)

    def test_row_missing_a_field_is_rejected(self):
        bad = video_row()
        del bad["title"]
        body = self.post({"videos": [bad]}).json()
        self.assertEqual(body["accepted"], [])
        self.assertEqual(body["rejected"][0]["youtube_id"], FIRST_ID)

    def test_more_than_fifty_videos_is_refused(self):
        rows = [video_row(f"vid{n:08d}") for n in range(MAX_PER_CALL + 1)]
        self.assertEqual(self.post({"videos": rows}).status_code, HTTP_BAD_REQUEST)
        self.assertEqual(Video.objects.count(), 0)

    def test_exactly_fifty_videos_is_allowed(self):
        rows = [video_row(f"vid{n:08d}") for n in range(MAX_PER_CALL)]
        self.assertEqual(len(self.post({"videos": rows}).json()["accepted"]), MAX_PER_CALL)

    def test_more_than_fifty_parked_ids_is_refused(self):
        rows = [parked_row(f"pk{n:08d}") for n in range(MAX_PER_CALL + 1)]
        self.assertEqual(self.post({"parked": rows}).status_code, HTTP_BAD_REQUEST)

    def test_parked_ids_are_stored_with_error_code_and_attempts(self):
        resp = self.post({"parked": [parked_row(error_code="LABELLING_FAILED", attempts=3)]})
        self.assertEqual(resp.json(), {"accepted": [PARKED_ID], "rejected": []})
        row = ParkedVideo.objects.get()
        self.assertEqual((row.error_code, row.attempts), ("LABELLING_FAILED", 3))

    def test_duplicate_parked_id_is_accepted_and_stored_once(self):
        self.post({"parked": [parked_row()]})
        self.assertEqual(self.post({"parked": [parked_row()]}).json()["accepted"], [PARKED_ID])
        self.assertEqual(ParkedVideo.objects.count(), 1)

    def test_parked_id_with_unknown_error_code_is_rejected(self):
        body = self.post({"parked": [parked_row(error_code="NOPE")]}).json()
        self.assertEqual(body["accepted"], [])
        self.assertEqual(body["rejected"][0]["youtube_id"], PARKED_ID)
        self.assertEqual(ParkedVideo.objects.count(), 0)

    def test_invalid_json_gets_400(self):
        resp = self.client.post(UPLOAD_URL, "{", content_type="application/json",
                                headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual(resp.status_code, HTTP_BAD_REQUEST)

    def test_missing_token_gets_401_and_stores_nothing(self):
        self.assertEqual(self.post({"videos": [video_row()]}, token=None).status_code, HTTP_UNAUTHORIZED)
        self.assertEqual(Video.objects.count(), 0)

    def test_wrong_token_gets_401(self):
        self.assertEqual(self.post({"videos": [video_row()]}, token="wrong").status_code, HTTP_UNAUTHORIZED)

    def test_partly_rejected_request_keeps_good_rows_and_resend_is_safe(self):
        body = {"videos": [video_row(), video_row("vid00000002", category="Cooking")], "parked": [parked_row()]}
        first = self.post(body).json()
        self.assertEqual(first["accepted"], [FIRST_ID, PARKED_ID])
        self.assertEqual(len(first["rejected"]), 1)
        self.assertEqual((Video.objects.count(), ParkedVideo.objects.count()), (1, 1))
        again = self.post(body).json()
        self.assertEqual(again["accepted"], first["accepted"])
        self.assertEqual((Video.objects.count(), ParkedVideo.objects.count()), (1, 1))

    def test_race_on_unique_youtube_id_counts_as_duplicate(self):
        with mock.patch.object(Video, "save", side_effect=IntegrityError):
            resp = self.post({"videos": [video_row()]})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"accepted": [FIRST_ID], "rejected": []})

    def test_data_error_rejects_only_that_row(self):
        real_save = Video.save

        def save(video, *args, **kwargs):
            if video.youtube_id == FIRST_ID:
                raise DataError("too long")
            return real_save(video, *args, **kwargs)

        with mock.patch.object(Video, "save", save):
            body = self.post({"videos": [video_row(), video_row("vid00000002")]}).json()
        self.assertEqual(body["accepted"], ["vid00000002"])
        self.assertEqual([r["youtube_id"] for r in body["rejected"]], [FIRST_ID])

    def test_permanent_code_replaces_stale_label_skipped_row(self):
        self.post({"parked": [parked_row(error_code="LABELLING_FAILED", attempts=3)]})
        self.post({"parked": [parked_row(error_code="UNAVAILABLE", attempts=1)]})
        row = ParkedVideo.objects.get()
        self.assertEqual((row.error_code, row.attempts), ("UNAVAILABLE", 1))

    def test_existing_permanent_row_is_not_replaced(self):
        self.post({"parked": [parked_row(error_code="TOO_SHORT")]})
        self.post({"parked": [parked_row(error_code="LABELLING_FAILED", attempts=3)]})
        self.assertEqual(ParkedVideo.objects.get().error_code, "TOO_SHORT")

    def test_get_is_not_allowed(self):
        resp = self.client.get(UPLOAD_URL, headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual(resp.status_code, HTTP_METHOD_NOT_ALLOWED)
