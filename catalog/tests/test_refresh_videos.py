"""Refresh job. videos.list is stubbed at the HTTP edge (urlopen); the real API is never called."""
import os
from datetime import date
from unittest import mock
from urllib.error import URLError

from django.core.management import CommandError, call_command
from django.test import TestCase

from catalog.models import Category, Video
from catalog.tests.test_youtube import FakeYouTube, item


class RefreshVideosTests(TestCase):
    def setUp(self):
        self.cat = Category.objects.create(name="Music")
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)

    def make(self, youtube_id, **kw):
        return Video.objects.create(
            youtube_id=youtube_id, category=self.cat, title="old", uploaded_at=date(2019, 1, 1), **kw
        )

    def run_job(self, items):
        fake = FakeYouTube(items)
        with mock.patch("catalog.youtube.urlopen", fake):
            call_command("refresh_videos")
        return fake

    def test_updates_stored_details(self):
        self.make("aaa")
        self.run_job([item("aaa")])
        v = Video.objects.get(youtube_id="aaa")
        self.assertEqual(
            (v.title, v.description, v.duration_seconds, v.views, v.likes, v.uploaded_at, v.hidden),
            ("T aaa", "D", 3723, 1000, 10, date(2020, 1, 2), False),
        )

    def test_batches_at_50_and_never_searches(self):
        ids = [f"v{n:010d}" for n in range(120)]
        for i in ids:
            self.make(i)
        fake = self.run_job([item(i) for i in ids])
        sizes = [len(u.split("id=")[1].split("&")[0].split("%2C")) for u in fake.urls]
        self.assertEqual(sizes, [50, 50, 20])
        self.assertTrue(all("/youtube/v3/videos?" in u and "search" not in u for u in fake.urls))
        self.assertEqual(Video.objects.filter(title__startswith="T ").count(), 120)

    def test_missing_private_and_non_embeddable_are_hidden_and_kept(self):
        for i in ("gone", "priv", "noemb"):
            self.make(i)
        self.run_job([
            item("priv", status={"privacyStatus": "private", "embeddable": True}),
            item("noemb", status={"privacyStatus": "public", "embeddable": False}),
        ])
        self.assertEqual(Video.objects.filter(unavailable=True).count(), 3)
        self.assertEqual(Video.objects.filter(hidden=True).count(), 0)
        self.assertEqual(self.client.get(f"/category/{self.cat.pk}/").context["rows"], [])

    def test_unavailable_video_reappears_when_available_again(self):
        self.make("aaa", unavailable=True)
        self.run_job([item("aaa")])
        self.assertFalse(Video.objects.get(youtube_id="aaa").unavailable)

    def test_refresh_never_unhides_a_video_the_owner_hid(self):
        v = self.make("aaa", hidden=True)
        self.run_job([item("aaa")])
        v.refresh_from_db()
        self.assertEqual((v.hidden, v.title), (True, "T aaa"))
        self.assertEqual(self.client.get(f"/category/{self.cat.pk}/").context["rows"], [])
        self.assertEqual(self.client.get(f"/video/{v.pk}/").status_code, 404)

    def test_failed_batch_is_logged_later_batches_still_run_and_exit_is_non_zero(self):
        ids = [f"v{n:010d}" for n in range(60)]
        for i in ids:
            self.make(i)
        real = FakeYouTube([item(i) for i in ids])
        calls = []

        def flaky(url, *a, **kw):
            calls.append(url)
            if len(calls) == 1:
                raise URLError("down")
            return real(url, *a, **kw)

        with mock.patch("catalog.youtube.urlopen", flaky), self.assertLogs("catalog.refresh", "ERROR") as logs:
            with self.assertRaises(CommandError):
                call_command("refresh_videos")
        self.assertEqual(len(calls), 2)
        self.assertIn("batch 1", logs.output[0])
        self.assertEqual(Video.objects.filter(title__startswith="T ").count(), 10)

    def test_one_batch_writes_in_one_bulk_update(self):
        for i in ("a1", "a2", "a3", "a4", "a5"):
            self.make(i)
        with self.assertNumQueries(4):  # select, savepoint, one bulk_update, release
            self.run_job([item(i) for i in ("a1", "a2", "a3", "a4", "a5")])
