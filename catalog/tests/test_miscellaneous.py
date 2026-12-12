"""The built-in Miscellaneous Category, seen through HTTP and the admin."""
from datetime import date

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import ProtectedError
from django.test import TestCase

from catalog.models import Category, Video

MISC = "Miscellaneous"


class MiscellaneousTests(TestCase):
    def test_fresh_database_has_miscellaneous_category(self):
        self.assertTrue(Category.objects.filter(name=MISC).exists())

    def test_viewer_opens_miscellaneous_and_sees_empty_listing(self):
        misc = Category.objects.get(name=MISC)
        self.assertContains(self.client.get("/"), MISC)
        resp = self.client.get(f"/category/{misc.pk}/")
        self.assertContains(resp, "No videos in this category.")

    def test_deleting_miscellaneous_is_refused(self):
        with self.assertRaises(ProtectedError), transaction.atomic():
            Category.objects.get(name=MISC).delete()
        with self.assertRaises(ProtectedError), transaction.atomic():
            Category.objects.filter(name=MISC).delete()
        self.assertTrue(Category.objects.filter(name=MISC).exists())

    def test_other_category_can_still_be_deleted(self):
        Category.objects.create(name="Music").delete()
        self.assertFalse(Category.objects.filter(name="Music").exists())


class MiscellaneousAdminTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")
        self.misc = Category.objects.get(name=MISC)

    def test_owner_files_video_out_of_miscellaneous(self):
        music = Category.objects.create(name="Music")
        video = Video.objects.create(category=self.misc, youtube_id="abc", title="t", uploaded_at=date(2020, 1, 1))
        self.client.post(
            f"/admin/catalog/video/{video.pk}/change/",
            {"youtube_id": "abc", "title": "t", "description": "", "duration_seconds": 1,
             "views": 0, "likes": 0, "uploaded_at": "2020-01-01", "category": music.pk},
        )
        video.refresh_from_db()
        self.assertEqual(video.category, music)

    def test_admin_delete_of_miscellaneous_does_not_remove_it(self):
        self.client.post(f"/admin/catalog/category/{self.misc.pk}/delete/", {"post": "yes"})
        self.assertTrue(Category.objects.filter(name=MISC).exists())

    def test_owner_cannot_rename_miscellaneous_but_can_rename_others(self):
        music = Category.objects.create(name="Music")
        self.client.post(f"/admin/catalog/category/{self.misc.pk}/change/", {"name": "Other"})
        self.client.post(f"/admin/catalog/category/{music.pk}/change/", {"name": "Songs"})
        self.misc.refresh_from_db(), music.refresh_from_db()
        self.assertEqual((self.misc.name, music.name), (MISC, "Songs"))
