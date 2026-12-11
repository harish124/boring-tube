"""Owner adds a Video by pasting a link and choosing a Category. videos.list is stubbed at urlopen."""
import os
from datetime import date
from unittest import mock
from urllib.error import URLError

from django.contrib.auth import get_user_model
from django.test import TestCase

from catalog.models import Category, Video
from catalog.tests.test_youtube import FakeYouTube, item

ADD_URL = "/admin/catalog/video/add/"
LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


class AddVideoByLinkTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("owner", password="pw")
        self.client.login(username="owner", password="pw")
        self.cat = Category.objects.create(name="Music")
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "secret-key-123"})
        env.start()
        self.addCleanup(env.stop)

    def add(self, items, link=LINK):
        fake = FakeYouTube(items)
        with mock.patch("catalog.youtube.urlopen", fake):
            resp = self.client.post(ADD_URL, {"youtube_url": link, "category": self.cat.pk})
        return resp, fake

    def test_valid_public_link_creates_a_fully_filled_video(self):
        resp, fake = self.add([item("dQw4w9WgXcQ")])
        v = Video.objects.get(youtube_id="dQw4w9WgXcQ")
        self.assertEqual(
            (v.category, v.title, v.description, v.duration_seconds, v.views, v.likes, v.uploaded_at, v.hidden),
            (self.cat, "T dQw4w9WgXcQ", "D", 3723, 1000, 10, date(2020, 1, 2), False),
        )
        self.assertEqual(len(fake.urls), 1)
        self.assertNotIn("search", fake.urls[0])
        self.assertNotContains(self.client.get(ADD_URL), "secret-key-123")

    def test_link_that_is_not_a_youtube_video_is_rejected(self):
        resp, fake = self.add([], link="https://example.com/x")
        self.assertContains(resp, "not a valid YouTube video link")
        self.assertEqual((Video.objects.count(), fake.urls), (0, []))

    def test_missing_or_non_public_video_is_rejected(self):
        priv = item("dQw4w9WgXcQ", status={"privacyStatus": "private", "embeddable": True})
        for items in ([], [priv]):
            resp, _ = self.add(items)
            self.assertContains(resp, "public YouTube video")
            self.assertFalse(Video.objects.exists())

    def test_non_embeddable_video_is_refused(self):
        resp, _ = self.add([item("dQw4w9WgXcQ", status={"privacyStatus": "public", "embeddable": False})])
        self.assertContains(resp, "cannot be embedded")
        self.assertFalse(Video.objects.exists())

    def test_youtube_failure_shows_a_form_error_not_a_500(self):
        with mock.patch("catalog.youtube.urlopen", mock.Mock(side_effect=URLError("down"))):
            resp = self.client.post(ADD_URL, {"youtube_url": LINK, "category": self.cat.pk})
        self.assertContains(resp, "Could not reach YouTube")
        self.assertFalse(Video.objects.exists())

    def test_missing_api_key_shows_a_form_error_not_a_500(self):
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}):
            resp = self.client.post(ADD_URL, {"youtube_url": LINK, "category": self.cat.pk})
        self.assertContains(resp, "YOUTUBE_API_KEY")
        self.assertFalse(Video.objects.exists())

    def test_adding_the_same_video_twice_is_refused_without_a_call(self):
        self.add([item("dQw4w9WgXcQ")])
        resp, fake = self.add([item("dQw4w9WgXcQ")], link="https://youtu.be/dQw4w9WgXcQ")
        self.assertContains(resp, "already in the Catalog")
        self.assertEqual((Video.objects.count(), fake.urls), (1, []))
