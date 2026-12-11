"""Owner-in-admin behaviour, seen through HTTP against the test database."""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from catalog.models import Category, Video

VIDEO_FIELDS = {
    "youtube_id": "dQw4w9WgXcQ",
    "title": "A boring video",
    "description": "Nothing happens.",
    "duration_seconds": 212,
    "views": 1000,
    "likes": 10,
    "uploaded_at": "2020-01-02",
}


class OwnerAdminTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")

    def test_owner_can_log_in_to_admin(self):
        self.client.logout()
        resp = self.client.post(
            "/admin/login/?next=/admin/", {"username": "owner", "password": "pw"}, follow=True
        )
        self.assertContains(resp, "Site administration")

    def test_there_is_no_viewer_login(self):
        for path in ("/login/", "/accounts/login/", "/signup/", "/register/"):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_owner_creates_category_and_video(self):
        self.client.post("/admin/catalog/category/add/", {"name": "Music"})
        cat = Category.objects.get(name="Music")
        self.client.post("/admin/catalog/video/add/", {**VIDEO_FIELDS, "category": cat.pk})
        video = Video.objects.get(youtube_id="dQw4w9WgXcQ")
        self.assertEqual(video.category, cat)
        self.assertFalse(video.hidden)
        self.assertEqual(video.duration_seconds, 212)

    def test_owner_moves_and_removes_video(self):
        a, b = Category.objects.create(name="A"), Category.objects.create(name="B")
        v = Video.objects.create(category=a, youtube_id="abc", title="t", uploaded_at="2020-01-01")
        self.client.post(
            f"/admin/catalog/video/{v.pk}/change/",
            {**VIDEO_FIELDS, "youtube_id": "abc", "category": b.pk},
        )
        v.refresh_from_db()
        self.assertEqual(v.category, b)
        self.client.post(f"/admin/catalog/video/{v.pk}/delete/", {"post": "yes"})
        self.assertFalse(Video.objects.exists())

    def test_same_youtube_id_cannot_be_stored_twice(self):
        cat = Category.objects.create(name="A")
        Video.objects.create(category=cat, youtube_id="abc", title="t", uploaded_at="2020-01-01")
        resp = self.client.post(
            "/admin/catalog/video/add/", {**VIDEO_FIELDS, "youtube_id": "abc", "category": cat.pk}
        )
        self.assertContains(resp, "already exists")
        self.assertEqual(Video.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Video.objects.create(category=cat, youtube_id="abc", title="x", uploaded_at="2020-01-01")
