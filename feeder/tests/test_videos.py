"""Add a video by link and refresh every stored video; the App and YouTube are stubbed at urlopen."""
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from urllib.parse import parse_qs, urlparse

from feeder import run
from feeder.tests.test_import import APP, CATEGORIES, TOKEN, item, reply, vid, watch


class FakeApp:
    """Serves categories and ids, records every upload body."""

    def __init__(self, stored=()):
        self.stored, self.uploads, self.urls = list(stored), [], []

    def __call__(self, request, timeout=None):
        self.urls.append(request.full_url)
        if request.get_method() == "POST":
            self.uploads.append(json.loads(request.data))
            return reply({"accepted": [], "rejected": []})
        if "/api/categories/" in request.full_url:
            return reply({"categories": CATEGORIES})
        return reply({"ids": sorted(self.stored), "next": None})


def fake_youtube(items):
    """Answers videos.list with the items whose id was asked for."""
    def urlopen(url, timeout=None):
        asked = parse_qs(urlparse(url).query)["id"][0].split(",")
        return reply({"items": [entry for entry in items if entry["id"] in asked]})
    return urlopen


def run_feeder(argv, app, items=()):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "key"}), \
            mock.patch("feeder.app_client.urlopen", app), \
            mock.patch("feeder.youtube.urlopen", fake_youtube(list(items))), \
            redirect_stdout(out), redirect_stderr(err):
        code = run.main({run.APP_URL_ENV: APP, run.TOKEN_ENV: TOKEN}, argv)
    return code, out.getvalue(), err.getvalue()


class AddByLinkTests(unittest.TestCase):
    def test_uploads_one_row_with_the_category(self):
        app = FakeApp()
        code, _, _ = run_feeder(["--add", watch(vid(1)), "--category", "Music"], app, [item(vid(1))])
        self.assertEqual(code, 0)
        (upload,) = app.uploads
        (row,) = upload["videos"]
        self.assertEqual((row["youtube_id"], row["category"], row["views"]), (vid(1), "Music", 1000))
        self.assertEqual(upload["parked"], [])

    def test_not_a_youtube_link_uploads_nothing(self):
        app = FakeApp()
        code, _, err = run_feeder(["--add", "https://example.com/x", "--category", "Music"], app)
        self.assertNotEqual(code, 0)
        self.assertIn("not a valid YouTube", err)
        self.assertEqual(app.uploads, [])

    def test_unknown_category_uploads_nothing(self):
        app = FakeApp()
        code, _, err = run_feeder(["--add", watch(vid(1)), "--category", "Cooking"], app, [item(vid(1))])
        self.assertNotEqual(code, 0)
        self.assertIn("Cooking", err)
        self.assertEqual(app.uploads, [])

    def test_video_already_stored_uploads_nothing(self):
        app = FakeApp(stored=[vid(1)])
        code, _, err = run_feeder(["--add", watch(vid(1)), "--category", "Music"], app, [item(vid(1))])
        self.assertNotEqual(code, 0)
        self.assertIn("already", err)
        self.assertEqual(app.uploads, [])
        self.assertTrue(any("videos_only=1" in url for url in app.urls))

    def test_private_or_missing_video_uploads_nothing(self):
        app = FakeApp()
        code, _, err = run_feeder(["--add", watch(vid(1)), "--category", "Music"], app, [])
        self.assertNotEqual(code, 0)
        self.assertIn("not a public", err)
        self.assertEqual(app.uploads, [])

    def test_video_that_cannot_be_embedded_uploads_nothing(self):
        app = FakeApp()
        code, _, err = run_feeder(["--add", watch(vid(1)), "--category", "Music"], app, [item(vid(1), embeddable=False)])
        self.assertNotEqual(code, 0)
        self.assertIn("embedded", err)
        self.assertEqual(app.uploads, [])

    def test_add_without_category_is_a_usage_error(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            run.parse_args(["--add", watch(vid(1))])


    def test_new_row_leaves_out_hn_points(self):
        app = FakeApp()
        run_feeder(["--add", watch(vid(1)), "--category", "Music"], app, [item(vid(1))])
        self.assertNotIn("hn_points", app.uploads[0]["videos"][0])

    def test_category_without_add_is_a_usage_error(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            run.parse_args(["--refresh", "--category", "Music"])


class RefreshTests(unittest.TestCase):
    def test_uploads_changed_details_and_marks_a_dead_video_unavailable(self):
        app = FakeApp(stored=[vid(1), vid(2)])
        code, out, _ = run_feeder(["--refresh"], app, [item(vid(1))])
        self.assertEqual(code, 0)
        (upload,) = app.uploads
        rows = {row["youtube_id"]: row for row in upload["videos"]}
        self.assertEqual((rows[vid(1)]["views"], rows[vid(1)]["unavailable"]), (1000, False))
        self.assertEqual(rows[vid(2)], {"youtube_id": vid(2), "unavailable": True})
        self.assertNotIn("category", rows[vid(1)])
        self.assertIn("2 videos", out)

    def test_video_that_cannot_be_embedded_is_marked_unavailable(self):
        app = FakeApp(stored=[vid(1)])
        run_feeder(["--refresh"], app, [item(vid(1), embeddable=False)])
        self.assertEqual(app.uploads[0]["videos"], [{"youtube_id": vid(1), "unavailable": True}])

    def test_asks_the_app_for_videos_only_and_sends_batches_of_fifty(self):
        stored = [vid(n) for n in range(120)]
        app = FakeApp(stored=stored)
        code, _, _ = run_feeder(["--refresh"], app, [item(i) for i in stored])
        self.assertEqual(code, 0)
        self.assertEqual([len(upload["videos"]) for upload in app.uploads], [50, 50, 20])
        self.assertTrue(any("videos_only=1" in url for url in app.urls))

    def test_youtube_failure_skips_that_batch_and_exits_non_zero(self):
        app = FakeApp(stored=[vid(1)])
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "key"}), \
                mock.patch("feeder.app_client.urlopen", app), \
                mock.patch("feeder.youtube.urlopen", side_effect=OSError("down")), \
                redirect_stdout(out), redirect_stderr(err):
            code = run.main({run.APP_URL_ENV: APP, run.TOKEN_ENV: TOKEN}, ["--refresh"])
        self.assertNotEqual(code, 0)
        self.assertEqual(app.uploads, [])

    def test_missing_youtube_key_stops_at_once(self):
        app = FakeApp(stored=[vid(n) for n in range(120)])
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("feeder.app_client.urlopen", app), \
                redirect_stdout(out), redirect_stderr(err):
            code = run.main({run.APP_URL_ENV: APP, run.TOKEN_ENV: TOKEN}, ["--refresh"])
        self.assertNotEqual(code, 0)
        self.assertIn("YOUTUBE_API_KEY", err.getvalue())

    def test_modes_cannot_be_combined(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            run.parse_args(["--refresh", "--full"])


if __name__ == "__main__":
    unittest.main()
