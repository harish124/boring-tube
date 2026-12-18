"""The Feeder end to end: Hacker News, YouTube, the App and the Claude CLI are stubbed at the edge."""
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

from feeder import run, run_history, saved_stories
from feeder.tests.fake_claude import FakeClaude

APP = "https://boring.example.com"
CATEGORIES = ["Miscellaneous", "Music"]
NOW = 2_000_000_000
STORY_TIME = 1_700_000_000
BATCH_LIMIT = 50
MANY_VIDEOS = 120
TOKEN = "tok"


def vid(number):
    return f"v{number:010d}"


def watch(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


def story(video_id, points=100, title="HN title", created=STORY_TIME):
    return {"url": watch(video_id), "points": points, "title": title, "created_at_i": created}


def item(video_id, duration="PT1H2M3S", embeddable=True):
    return {"id": video_id,
            "snippet": {"title": f"T {video_id}", "description": "D", "publishedAt": "2020-01-02T03:04:05Z"},
            "contentDetails": {"duration": duration}, "statistics": {"viewCount": "1000", "likeCount": "10"},
            "status": {"privacyStatus": "public", "embeddable": embeddable}}


def reply(body):
    return io.BytesIO(json.dumps(body).encode())


class FakeApp:
    """The App's endpoints: records every upload body and accepts or rejects it."""

    def __init__(self, known=(), upload_status=200, reject=False):
        self.known, self.upload_status, self.reject, self.uploads = list(known), upload_status, reject, []

    def __call__(self, request, timeout=None):
        if request.get_method() == "POST":
            return self.upload(request)
        if "/api/categories/" in request.full_url:
            return reply({"categories": CATEGORIES})
        return reply({"ids": sorted(self.known), "next": None})

    def upload(self, request):
        if self.upload_status != 200:
            raise HTTPError(request.full_url, self.upload_status, "error", {}, None)
        body = json.loads(request.data)
        self.uploads.append(body)
        rows = body["videos"] + body["parked"]
        if self.reject:
            return reply({"accepted": [], "rejected": [{"youtube_id": row["youtube_id"], "reason": "no"} for row in rows]})
        return reply({"accepted": [row["youtube_id"] for row in rows], "rejected": []})

    def videos(self):
        return [row for body in self.uploads for row in body["videos"]]

    def parked(self):
        return [row for body in self.uploads for row in body["parked"]]


class FakeAlgolia:
    """Serves stories on one page, honouring the created_at_i lower bound."""

    def __init__(self, stories):
        self.stories, self.urls = stories, []

    def __call__(self, url, *args, **kwargs):
        self.urls.append(url)
        filters = parse_qs(urlparse(url).query)["numericFilters"][0]
        since = int(re.search(r"created_at_i>=(\d+)", filters).group(1))
        hits = [hit for hit in self.stories if hit["created_at_i"] >= since]
        return reply({"hits": hits, "nbHits": len(hits), "nbPages": 1})


class FakeYouTube:
    def __init__(self, items):
        self.items, self.urls = items, []

    def __call__(self, url, *args, **kwargs):
        self.urls.append(url)
        ids = parse_qs(urlparse(url).query)["id"][0].split(",")
        return reply({"items": [one for one in self.items if one["id"] in ids]})


class ImportJobTests(unittest.TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.state_file = os.path.join(state_dir.name, "hn_last_run")
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "key", "HN_IMPORT_STATE_FILE": self.state_file})
        env.start()
        self.addCleanup(env.stop)
        self.claude = FakeClaude()

    def go(self, stories, items, app=None, *flags, claude=None):
        self.app, self.algolia, self.youtube = app or FakeApp(), FakeAlgolia(stories), FakeYouTube(items)
        environ = {run.APP_URL_ENV: APP, run.TOKEN_ENV: TOKEN}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("feeder.app_client.urlopen", self.app), \
                mock.patch("feeder.hacker_news.urlopen", self.algolia), \
                mock.patch("feeder.youtube.urlopen", self.youtube), \
                mock.patch("feeder.claude_cli.subprocess.run", claude or self.claude), \
                mock.patch("time.time", return_value=NOW), redirect_stdout(out), redirect_stderr(err):
            code = run.main(environ, list(flags))
        return code, out.getvalue(), err.getvalue()

    def last_run(self):
        if not os.path.exists(self.state_file):
            return None
        with open(self.state_file) as handle:
            return int(handle.read())

    def test_prints_found_and_new_counts_when_the_app_already_holds_one_video(self):
        _, out, _ = self.go([story("aaaaaaaaaaa"), story("bbbbbbbbbbb")], [item("aaaaaaaaaaa"), item("bbbbbbbbbbb")],
                            FakeApp(known=["bbbbbbbbbbb"]), claude=FakeClaude({"aaaaaaaaaaa": "Music"}))
        self.assertIn("Found 2 videos, 1 new.", out)

    def test_uploads_labelled_video_with_stored_fields_and_moves_last_run(self):
        code, _, _ = self.go([story("aaaaaaaaaaa", points=80)], [item("aaaaaaaaaaa")],
                             claude=FakeClaude({"aaaaaaaaaaa": "Music"}))
        self.assertEqual(code, 0)
        self.assertEqual(self.app.videos(), [{
            "youtube_id": "aaaaaaaaaaa", "category": "Music", "title": "T aaaaaaaaaaa", "description": "D",
            "duration_seconds": 3723, "views": 1000, "likes": 10, "uploaded_at": "2020-01-02", "hn_points": 80}])
        self.assertEqual(self.last_run(), NOW)

    def test_stories_are_saved_so_a_failed_run_can_be_redone_without_asking_hacker_news_again(self):
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}):
            code, _, _ = self.go([story("aaaaaaaaaaa", points=80)], [item("aaaaaaaaaaa")])
        self.assertEqual(code, 1)
        code, _, _ = self.go([], [item("aaaaaaaaaaa")], None, "--saved", claude=FakeClaude({"aaaaaaaaaaa": "Music"}))
        self.assertEqual(code, 0)
        self.assertEqual(self.algolia.urls, [])
        self.assertEqual([row["youtube_id"] for row in self.app.videos()], ["aaaaaaaaaaa"])
        self.assertIsNone(self.last_run())

    def test_ids_the_app_already_knows_are_not_sent_to_youtube_or_claude(self):
        self.go([story("aaaaaaaaaaa"), story("bbbbbbbbbbb")], [item("aaaaaaaaaaa"), item("bbbbbbbbbbb")],
                FakeApp(known=["aaaaaaaaaaa"]))
        self.assertEqual([row["youtube_id"] for row in self.app.videos()], ["bbbbbbbbbbb"])
        self.assertNotIn("aaaaaaaaaaa", self.youtube.urls[0])

    def test_youtube_rejections_are_uploaded_as_parked_with_one_attempt(self):
        self.go([story("aaaaaaaaaaa"), story("bbbbbbbbbbb"), story("ccccccccccc")],
                [item("aaaaaaaaaaa", duration="PT30S"), item("bbbbbbbbbbb", embeddable=False)])
        self.assertEqual(sorted((row["youtube_id"], row["reason"], row["attempts"]) for row in self.app.parked()),
                         [("aaaaaaaaaaa", "TOO_SHORT", 1), ("bbbbbbbbbbb", "UNAVAILABLE", 1),
                          ("ccccccccccc", "UNAVAILABLE", 1)])
        self.assertEqual(self.app.videos(), [])

    def test_label_skipped_id_is_parked_on_the_third_run_with_three_attempts(self):
        skipper = FakeClaude(drop=["aaaaaaaaaaa"])
        for _ in range(2):
            self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], claude=skipper)
            self.assertEqual(self.app.parked(), [])
        self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], claude=skipper)
        self.assertEqual(self.app.parked(), [{"youtube_id": "aaaaaaaaaaa", "reason": "LABELLING_FAILED", "attempts": 3}])

    def test_label_skipped_id_is_parked_a_run_early_when_a_crash_follows_the_counts_save(self):
        one, skipper = "aaaaaaaaaaa", FakeClaude(drop=["aaaaaaaaaaa"])
        with mock.patch.object(run_history.FeederRunHistory, "commit", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.go([story(one)], [item(one)], claude=skipper)
        self.assertEqual(run_history.FeederRunHistory().skip_counts(), {one: 1})
        self.assertIsNone(self.last_run())
        self.go([story(one)], [item(one)], claude=skipper)
        self.assertEqual(self.app.parked(), [])
        self.go([story(one)], [item(one)], claude=skipper)
        self.assertEqual(self.app.parked(), [{"youtube_id": one, "reason": "LABELLING_FAILED", "attempts": 3}])

    def test_failed_label_call_still_uploads_parked_and_labelled_rows_and_ends_non_zero(self):
        base = FakeClaude()

        def claude(command, **kwargs):
            if "dddddddddd1" in kwargs["input"]:
                return subprocess.CompletedProcess(command, 1, "", "boom")
            return base(command, **kwargs)

        ids = ["aaaaaaaaaa1", "bbbbbbbbbb1", "cccccccccc1", "dddddddddd1"]
        with mock.patch("feeder.labelling.LABEL_BATCH_SIZE", 2), mock.patch("feeder.labelling.sleep"):
            code, _, _ = self.go([story(one) for one in ids],
                                 [item(ids[0], duration="PT30S")] + [item(one) for one in ids[1:]], claude=claude)
        self.assertNotEqual(code, 0)
        self.assertEqual([row["youtube_id"] for row in self.app.parked()], [ids[0]])
        self.assertEqual([row["youtube_id"] for row in self.app.videos()], [ids[1]])
        self.assertIsNone(self.last_run())
        self.assertEqual(run_history.FeederRunHistory().skip_counts(), {})

    def test_usage_limit_stops_the_run_at_once_without_retries_or_more_batches(self):
        calls = []

        def claude(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 1, "", "usage limit reached, resets at 5pm")

        ids = ["aaaaaaaaaa1", "bbbbbbbbbb1", "cccccccccc1", "dddddddddd1"]
        with mock.patch("feeder.labelling.LABEL_BATCH_SIZE", 2), mock.patch("feeder.labelling.sleep") as slept:
            code, _, err = self.go([story(one) for one in ids], [item(one) for one in ids], claude=claude)
        self.assertNotEqual(code, 0)
        self.assertIn("usage limit", err)
        self.assertEqual(len(calls), 1)
        slept.assert_not_called()
        self.assertIsNone(self.last_run())

    def test_failed_upload_stops_with_non_zero_exit_and_keeps_last_run(self):
        code, _, err = self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], FakeApp(upload_status=500))
        self.assertNotEqual(code, 0)
        self.assertIn("500", err)
        self.assertIsNone(self.last_run())

    def test_unauthorized_upload_stops_with_non_zero_exit_and_keeps_last_run(self):
        code, _, err = self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], FakeApp(upload_status=401))
        self.assertNotEqual(code, 0)
        self.assertIn("401", err)
        self.assertIsNone(self.last_run())

    def test_rejected_rows_stop_the_run_and_keep_last_run(self):
        code, _, _ = self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], FakeApp(reject=True))
        self.assertNotEqual(code, 0)
        self.assertIsNone(self.last_run())

    def test_rerun_after_a_crash_following_labelling_does_not_ask_claude_again(self):
        one = "aaaaaaaaaaa"
        first, second = FakeClaude({one: "Music"}), FakeClaude({one: "Music"})
        with mock.patch.object(run_history.FeederRunHistory, "save_skip_counts", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.go([story(one)], [item(one)], None, claude=first)
        self.assertEqual(self.app.videos(), [])
        code, _, _ = self.go([story(one)], [item(one)], None, claude=second)
        self.assertEqual(code, 0)
        self.assertEqual((len(first.calls), len(second.calls)), (1, 0))
        self.assertEqual([(row["youtube_id"], row["category"]) for row in self.app.videos()], [(one, "Music")])
        self.assertEqual(self.last_run(), NOW)

    def test_claude_names_the_category_and_the_name_is_sent_to_the_app_tidied(self):
        one = "aaaaaaaaaaa"
        self.go([story(one)], [item(one)], claude=FakeClaude({one: "  Space   Exploration "}))
        self.assertEqual([row["category"] for row in self.app.videos()], ["Space Exploration"])

    def test_each_label_call_is_shown_the_names_already_in_use(self):
        ids = ["aaaaaaaaaa1", "bbbbbbbbbb1", "cccccccccc1"]
        claude = FakeClaude({ids[0]: "Music", ids[1]: "Music", ids[2]: "Science"})
        with mock.patch("feeder.labelling.LABEL_BATCH_SIZE", 1):
            self.go([story(one) for one in ids], [item(one) for one in ids], claude=claude)
        shown = [prompt.splitlines()[1] for prompt in claude.prompts]
        self.assertTrue(shown[0].endswith("[]"))
        self.assertTrue(shown[1].endswith('["Music"]'))
        self.assertTrue(shown[2].endswith('["Music"]'))

    def test_label_mode_labels_the_saved_stories_with_no_youtube_key_and_no_video_upload(self):
        ids = ["aaaaaaaaaaa", "bbbbbbbbbbb"]
        saved_stories.save(Path(self.state_file).with_name("hn_stories.json"), [(watch(one), 100, "HN title") for one in ids])
        claude = FakeClaude({ids[0]: "Music"})
        with mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": ""}):
            code, out, _ = self.go([], [], None, "--label", claude=claude)
        self.assertEqual(code, 0)
        self.assertIn("2 new videos, 2 labelled", out)
        self.assertEqual(self.youtube.urls, [])
        self.assertEqual(self.app.videos(), [])
        self.assertEqual(len(claude.calls), 1)
        saved = json.loads((Path(self.state_file).parent / "hn_labels.json").read_text())
        self.assertEqual(saved, {ids[0]: "Music", ids[1]: "Miscellaneous"})

    def test_uploads_are_split_into_batches_of_at_most_fifty_rows(self):
        ids = [vid(number) for number in range(MANY_VIDEOS)]
        self.go([story(one) for one in ids], [item(one) for one in ids])
        self.assertEqual(len(self.app.videos()), MANY_VIDEOS)
        self.assertTrue(all(len(body["videos"]) <= BATCH_LIMIT for body in self.app.uploads))

    def test_incremental_reads_since_the_last_run_and_full_leaves_it_alone(self):
        run_history.FeederRunHistory().commit(STORY_TIME + run_history.OVERLAP_SECONDS + 10, full=False)
        self.go([story("aaaaaaaaaaa"), story("bbbbbbbbbbb", created=STORY_TIME + 20)],
                [item("aaaaaaaaaaa"), item("bbbbbbbbbbb")], None, "--incremental")
        self.assertEqual([row["youtube_id"] for row in self.app.videos()], ["bbbbbbbbbbb"])
        self.assertEqual(self.last_run(), NOW)
        os.remove(self.state_file)
        self.go([story("aaaaaaaaaaa")], [item("aaaaaaaaaaa")], None, "--full")
        self.assertIsNone(self.last_run())


if __name__ == "__main__":
    unittest.main()
