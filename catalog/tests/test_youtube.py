"""YouTube client behaviour. videos.list is stubbed at the HTTP edge (urlopen); the real API is never called."""
import io
import json
import os
from datetime import date
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from catalog import youtube


def item(vid, **over):
    base = {
        "id": vid,
        "snippet": {"title": f"T {vid}", "description": "D", "publishedAt": "2020-01-02T03:04:05Z"},
        "contentDetails": {"duration": "PT1H2M3S"},
        "statistics": {"viewCount": "1000", "likeCount": "10"},
        "status": {"privacyStatus": "public", "embeddable": True},
    }
    base.update(over)
    return base


class FakeYouTube:
    """Stands in for urlopen: records requested URLs, answers with the given items."""

    def __init__(self, items):
        self.items, self.urls = items, []

    def __call__(self, url, *a, **kw):
        self.urls.append(url)
        ids = parse_qs(urlparse(url).query)["id"][0].split(",")
        body = {"items": [i for i in self.items if i["id"] in ids]}
        return io.BytesIO(json.dumps(body).encode())


class FetchDetailsTests(SimpleTestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)

    def fetch(self, items, ids):
        fake = FakeYouTube(items)
        with mock.patch("catalog.youtube.urlopen", fake):
            return youtube.fetch_details(ids), fake

    def test_returns_details_for_each_found_id(self):
        got, _ = self.fetch([item("aaa")], ["aaa"])
        d = got["aaa"]
        self.assertEqual(
            (d.title, d.description, d.duration_seconds, d.views, d.likes, d.uploaded_at, d.embeddable),
            ("T aaa", "D", 3723, 1000, 10, date(2020, 1, 2), True),
        )

    def test_missing_and_private_ids_are_absent(self):
        priv = item("ppp", status={"privacyStatus": "private", "embeddable": True})
        got, _ = self.fetch([item("aaa"), priv], ["aaa", "ppp", "gone"])
        self.assertEqual(list(got), ["aaa"])

    def test_hidden_likes_count_as_zero(self):
        got, _ = self.fetch([item("aaa", statistics={"viewCount": "5"})], ["aaa"])
        self.assertEqual(got["aaa"].likes, 0)

    def test_one_videos_list_call_for_50_ids_and_never_search(self):
        ids = [f"id{n:02d}" for n in range(50)]
        got, fake = self.fetch([item(i) for i in ids], ids)
        self.assertEqual(len(got), 50)
        self.assertEqual(len(fake.urls), 1)
        self.assertTrue(urlparse(fake.urls[0]).path.endswith("/videos"))
        self.assertNotIn("search", fake.urls[0])

    def test_more_than_50_ids_is_refused_without_a_call(self):
        fake = FakeYouTube([])
        with mock.patch("catalog.youtube.urlopen", fake), self.assertRaises(ValueError):
            youtube.fetch_details([f"i{n}" for n in range(51)])
        self.assertEqual(fake.urls, [])

    def test_no_ids_makes_no_call(self):
        got, fake = self.fetch([], [])
        self.assertEqual((got, fake.urls), ({}, []))

    def test_key_comes_from_environment(self):
        _, fake = self.fetch([item("aaa")], ["aaa"])
        self.assertEqual(parse_qs(urlparse(fake.urls[0]).query)["key"], ["test-key"])

    def test_missing_key_is_a_configuration_error(self):
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(ImproperlyConfigured):
            youtube.fetch_details(["aaa"])


class ExtractVideoIdTests(SimpleTestCase):
    def test_accepts_common_link_shapes(self):
        for url in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ?t=5",
            "https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=x",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
            "youtube.com/watch?v=dQw4w9WgXcQ",
            "www.youtu.be/dQw4w9WgXcQ",
            "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
            "https://www.youtube.com/live/dQw4w9WgXcQ",
        ):
            self.assertEqual(youtube.extract_video_id(url), "dQw4w9WgXcQ", url)

    def test_rejects_other_links(self):
        for url in ("", "not a url", "https://example.com/watch?v=dQw4w9WgXcQ",
                    "https://www.youtube.com/playlist?list=abc", "https://www.youtube.com/watch?v=short"):
            self.assertIsNone(youtube.extract_video_id(url), url)


class FetchDetailsFailureTests(SimpleTestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)

    def fetch_with(self, urlopen):
        with mock.patch("catalog.youtube.urlopen", urlopen):
            return youtube.fetch_details(["aaa"])

    def test_http_and_network_errors_become_youtube_error(self):
        for exc in (HTTPError("u", 403, "quota", {}, None), URLError("down")):
            with self.assertRaises(youtube.YouTubeError):
                self.fetch_with(mock.Mock(side_effect=exc))

    def test_response_without_items_is_a_youtube_error(self):
        with self.assertRaises(youtube.YouTubeError):
            self.fetch_with(lambda *a, **k: io.BytesIO(b'{"error": {}}'))

    def test_item_without_statistics_or_status_does_not_crash(self):
        bare = item("aaa")
        del bare["statistics"], bare["status"]
        out = self.fetch_with(lambda *a, **k: io.BytesIO(json.dumps({"items": [bare]}).encode()))
        self.assertEqual(out, {})
