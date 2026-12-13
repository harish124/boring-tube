"""HN import. Algolia and videos.list are stubbed at the HTTP edge (urlopen); no network."""
import io
import json
import os
import re
import tempfile
import time
from datetime import date
from io import StringIO
from unittest import mock
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse

from django.core.management import CommandError, call_command
from django.test import TestCase

from catalog import hacker_news, hn_state
from catalog.models import MISCELLANEOUS, Category, ParkedVideo, Video
from catalog.tests.fake_claude import FakeClaude
from catalog.tests.test_youtube import FakeYouTube, item

MANY_VIDEOS = 120  # three videos.list batches: 50 + 50 + 20
FAILED_RUN_IMPORTED = 10  # the two later batches of a 60-video run when batch 1 fails
FAILED_RUN_TOTAL = 60
OVERLAP = hn_state.OVERLAP_SECONDS


def vid(number):
    return f"v{number:010d}"


def story(url, points=100, created=1160000000):
    return {"url": url, "points": points, "created_at_i": created}


def watch(video_id):
    return f"https://www.youtube.com/watch?v={video_id}"


class FakeAlgolia:
    """Stands in for urlopen on the HN API: serves pages of stories, honouring the points filter."""

    def __init__(self, pages):
        self.pages, self.urls = pages, []

    def __call__(self, url, *a, **kw):
        self.urls.append(url)
        query = parse_qs(urlparse(url).query)
        floor = int(re.search(r"points>=(\d+)", query["numericFilters"][0]).group(1))
        page = int(query.get("page", ["0"])[0])
        since = re.search(r"created_at_i>=(\d+)", query["numericFilters"][0])
        hits = [hit for hit in self.pages[page] if hit["points"] >= floor
                and (not since or hit["created_at_i"] >= int(since.group(1)))]
        return io.BytesIO(json.dumps({"hits": hits, "nbHits": len(hits), "nbPages": len(self.pages)}).encode())


class ImportHnTests(TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.state_file = os.path.join(state_dir.name, "hn_last_run")
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key", "HN_IMPORT_STATE_FILE": self.state_file})
        env.start()
        self.addCleanup(env.stop)
        claude = mock.patch("catalog.claude_cli.subprocess.run", FakeClaude())
        claude.start()
        self.addCleanup(claude.stop)

    def run_import(self, stories, items, youtube_edge=None, *flags):
        algolia = FakeAlgolia(stories if isinstance(stories[0], list) else [stories])
        edge = youtube_edge or FakeYouTube(items)
        out = StringIO()
        with mock.patch("catalog.hacker_news.urlopen", algolia), mock.patch("catalog.youtube.urlopen", edge):
            call_command("import_hn", *flags, stdout=out)
        self.algolia = algolia
        return out.getvalue(), edge

    def run_incremental(self, stories, items, now, youtube_edge=None):
        with mock.patch("time.time", return_value=now):
            return self.run_import(stories, items, youtube_edge, "--incremental")

    def remembered(self):
        with open(self.state_file) as handle:
            return int(handle.read())

    def misc_ids(self):
        return set(Video.objects.filter(category__name=MISCELLANEOUS).values_list("youtube_id", flat=True))

    def test_imports_qualifying_stories_into_miscellaneous_with_stored_fields(self):
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")])
        video = Video.objects.get()
        self.assertEqual(
            (video.category.name, video.title, video.description, video.duration_seconds, video.views, video.likes,
             video.uploaded_at, video.hidden, video.unavailable),
            (MISCELLANEOUS, "T aaaaaaaaaaa", "D", 3723, 1000, 10, date(2020, 1, 2), False, False),
        )

    def test_low_point_and_non_youtube_stories_are_dropped_and_both_link_styles_accepted(self):
        self.run_import(
            [story(watch("aaaaaaaaaaa")), story("https://youtu.be/bbbbbbbbbbb"),
             story(watch("ccccccccccc"), points=49), story("https://example.com/watch?v=ddddddddddd"),
             {"title": "Ask HN: see youtube.com/watch?v=eeeeeeeeeee", "points": 300, "created_at_i": OLDEST}],
            [item(i) for i in ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd", "eeeeeeeeeee")],
        )
        self.assertEqual(self.misc_ids(), {"aaaaaaaaaaa", "bbbbbbbbbbb"})

    def test_video_posted_many_times_is_imported_once(self):
        self.run_import(
            [story(watch("aaaaaaaaaaa")), story("https://youtu.be/aaaaaaaaaaa"), story(watch("aaaaaaaaaaa"), 80)],
            [item("aaaaaaaaaaa")],
        )
        self.assertEqual(Video.objects.filter(youtube_id="aaaaaaaaaaa").count(), 1)

    def test_video_already_in_catalog_is_left_untouched(self):
        music = Category.objects.create(name="Music")
        Video.objects.create(youtube_id="aaaaaaaaaaa", category=music, title="mine", uploaded_at=date(2019, 1, 1))
        edge = FakeYouTube([item("aaaaaaaaaaa")])
        self.run_import([story(watch("aaaaaaaaaaa"))], [], youtube_edge=edge)
        kept = Video.objects.get(youtube_id="aaaaaaaaaaa")
        self.assertEqual((kept.category, kept.title), (music, "mine"))
        self.assertEqual(edge.urls, [])

    def test_dead_short_and_non_embeddable_videos_are_skipped_and_counted_by_reason(self):
        stories = [story(watch(i)) for i in ("gonegonegon", "privprivpri", "shortshorts", "noembednoem", "goodgoodgoo")]
        summary, _ = self.run_import(stories, [
            item("privprivpri", status={"privacyStatus": "private", "embeddable": True}),
            item("shortshorts", contentDetails={"duration": "PT59S"}),
            item("noembednoem", status={"privacyStatus": "public", "embeddable": False}),
            item("goodgoodgoo", contentDetails={"duration": "PT1M"}),
        ])
        self.assertEqual(self.misc_ids(), {"goodgoodgoo"})
        self.assertEqual(
            summary,
            "Found 5, imported 1. Skipped: duplicate 0, already_in_catalog 0, parked 0, unavailable 2, too_short 1, "
            "not_embeddable 1.\n",
        )

    def parked_codes(self):
        return dict(ParkedVideo.objects.values_list("youtube_id", "error_code"))

    def test_youtube_rejections_are_parked_with_their_error_code(self):
        stories = [story(watch(i)) for i in ("gonegonegon", "shortshorts", "noembednoem")]
        self.run_import(stories, [
            item("shortshorts", contentDetails={"duration": "PT59S"}),
            item("noembednoem", status={"privacyStatus": "public", "embeddable": False}),
        ])
        self.assertEqual(self.parked_codes(), {
            "gonegonegon": ParkedVideo.ErrorCode.UNAVAILABLE,
            "shortshorts": ParkedVideo.ErrorCode.TOO_SHORT,
            "noembednoem": ParkedVideo.ErrorCode.UNAVAILABLE,
        })

    def test_parked_id_is_not_looked_up_on_youtube_again(self):
        stories = [story(watch("shortshorts"))]
        short = [item("shortshorts", contentDetails={"duration": "PT59S"})]
        self.run_import(stories, short)
        _, edge = self.run_import(stories, short)
        self.assertEqual(edge.urls, [])

    def test_deleting_the_parked_row_lets_the_next_run_retry_the_video(self):
        stories = [story(watch("goodgoodgoo"))]
        ParkedVideo.objects.create(youtube_id="goodgoodgoo", error_code=ParkedVideo.ErrorCode.UNAVAILABLE)
        self.run_import(stories, [item("goodgoodgoo")])
        self.assertEqual(self.misc_ids(), set())
        ParkedVideo.objects.all().delete()
        self.run_import(stories, [item("goodgoodgoo")])
        self.assertEqual(self.misc_ids(), {"goodgoodgoo"})

    def test_summary_counts_duplicates_and_catalog_hits(self):
        Video.objects.create(
            youtube_id="aaaaaaaaaaa", category=Category.objects.get(name=MISCELLANEOUS), title="x",
            uploaded_at=date(2019, 1, 1),
        )
        summary, _ = self.run_import(
            [story(watch("aaaaaaaaaaa")), story(watch("bbbbbbbbbbb")), story(watch("bbbbbbbbbbb"))],
            [item("bbbbbbbbbbb")],
        )
        self.assertIn("Found 3, imported 1. Skipped: duplicate 1, already_in_catalog 1,", summary)

    def test_videos_list_is_batched_at_50_and_search_is_never_called(self):
        ids = [vid(n) for n in range(MANY_VIDEOS)]
        _, edge = self.run_import([story(watch(i)) for i in ids], [item(i) for i in ids])
        sizes = [len(url.split("id=")[1].split("&")[0].split("%2C")) for url in edge.urls]
        self.assertEqual(sizes, [50, 50, 20])
        self.assertTrue(all("/youtube/v3/videos?" in url and "search" not in url for url in edge.urls))
        self.assertEqual(len(self.misc_ids()), MANY_VIDEOS)

    def test_stories_on_every_result_page_are_read(self):
        self.run_import(
            [[story(watch("aaaaaaaaaaa"))], [story(watch("bbbbbbbbbbb"))]],
            [item("aaaaaaaaaaa"), item("bbbbbbbbbbb")],
        )
        self.assertEqual(self.misc_ids(), {"aaaaaaaaaaa", "bbbbbbbbbbb"})

    def test_rerun_after_failed_batch_imports_the_rest_without_duplicates(self):
        ids = [vid(n) for n in range(FAILED_RUN_TOTAL)]
        real = FakeYouTube([item(i) for i in ids])
        calls = []

        def flaky(url, *a, **kw):
            calls.append(url)
            if len(calls) == 1:
                raise URLError("down")
            return real(url, *a, **kw)

        with self.assertLogs("catalog.import_hn", "ERROR") as logs, self.assertRaises(CommandError):
            self.run_import([story(watch(i)) for i in ids], [], youtube_edge=flaky)
        self.assertIn("batch 1", logs.output[0])
        self.assertEqual(len(self.misc_ids()), FAILED_RUN_IMPORTED)
        self.run_import([story(watch(i)) for i in ids], [item(i) for i in ids])
        self.assertEqual(Video.objects.count(), FAILED_RUN_TOTAL)

    def test_incremental_run_requests_only_stories_since_last_run_minus_overlap(self):
        last_run, now = 10 * OVERLAP, 11 * OVERLAP
        with open(self.state_file, "w") as handle:
            handle.write(str(last_run))
        self.run_incremental(
            [story(watch("aaaaaaaaaaa"), created=last_run - OVERLAP),
             story(watch("bbbbbbbbbbb"), created=last_run - OVERLAP + 1)],
            [item("bbbbbbbbbbb")], now,
        )
        self.assertEqual(self.misc_ids(), {"bbbbbbbbbbb"})
        self.assertEqual(self.remembered(), now)

    def test_first_incremental_run_without_remembered_time_asks_for_everything(self):
        self.run_incremental([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], 5 * OVERLAP)
        self.assertEqual(self.misc_ids(), {"aaaaaaaaaaa"})
        self.assertEqual(self.remembered(), 5 * OVERLAP)

    def test_failed_run_does_not_advance_remembered_time(self):
        with open(self.state_file, "w") as handle:
            handle.write("1000")
        down = mock.Mock(side_effect=URLError("down"))
        with self.assertLogs("catalog.import_hn", "ERROR"), self.assertRaises(CommandError):
            self.run_incremental([story(watch("aaaaaaaaaaa"), created=2000)], [], 9 * OVERLAP, youtube_edge=down)
        self.assertEqual(self.remembered(), 1000)

    def test_failed_algolia_page_exits_non_zero_and_does_not_advance_remembered_time(self):
        with open(self.state_file, "w") as handle:
            handle.write("1000")
        real = FakeAlgolia([[story(watch("aaaaaaaaaaa"), created=2000)], []])

        def flaky(url, *a, **kw):
            if "page=1" in url:
                raise URLError("down")
            return real(url, *a, **kw)

        edge = FakeYouTube([item("aaaaaaaaaaa")])
        with mock.patch("catalog.hacker_news.urlopen", flaky), mock.patch("catalog.youtube.urlopen", edge), \
                mock.patch("time.time", return_value=9 * OVERLAP), \
                self.assertLogs("catalog.hacker_news", "ERROR"), self.assertRaises(CommandError):
            call_command("import_hn", "--incremental", stdout=StringIO())
        self.assertEqual(self.misc_ids(), {"aaaaaaaaaaa"})
        self.assertEqual(self.remembered(), 1000)

    def test_full_run_asks_for_page_zero_once_per_slice(self):
        self.run_import([story(watch("aaaaaaaaaaa"))], [item("aaaaaaaaaaa")], None, "--full")
        self.assertEqual(sum("page=0" in url for url in self.algolia.urls), 1)

    def test_summary_counts_only_rows_really_inserted(self):
        real = FakeYouTube([item("aaaaaaaaaaa"), item("bbbbbbbbbbb")])

        def raced(url, *a, **kw):
            Video.objects.create(
                youtube_id="aaaaaaaaaaa", category=Category.objects.get(name=MISCELLANEOUS), title="x",
                uploaded_at=date(2019, 1, 1),
            )
            return real(url, *a, **kw)

        summary, _ = self.run_import([story(watch("aaaaaaaaaaa")), story(watch("bbbbbbbbbbb"))], [], youtube_edge=raced)
        self.assertIn("imported 1.", summary)

    def test_missing_miscellaneous_fails_clearly_before_any_fetch(self):
        Category.objects.filter(name=MISCELLANEOUS).update(name="Renamed")
        algolia = mock.Mock()
        with mock.patch("catalog.hacker_news.urlopen", algolia), self.assertRaisesMessage(CommandError, MISCELLANEOUS):
            call_command("import_hn", stdout=StringIO())
        algolia.assert_not_called()

    def test_full_and_incremental_cannot_be_combined(self):
        with self.assertRaisesMessage(CommandError, "not allowed"):
            call_command("import_hn", "--full", "--incremental", stdout=StringIO())

    def test_video_in_overlap_is_not_imported_twice(self):
        last_run = OLDEST + 10 * OVERLAP
        stories = [story(watch("aaaaaaaaaaa"), created=last_run - 1)]
        self.run_incremental(stories, [item("aaaaaaaaaaa")], last_run)
        summary, _ = self.run_incremental(stories, [], last_run + 1)
        self.assertEqual(Video.objects.filter(youtube_id="aaaaaaaaaaa").count(), 1)
        self.assertIn("already_in_catalog 1", summary)

    def test_imported_video_stores_the_highest_points_of_its_posts(self):
        self.run_import(
            [story(watch("aaaaaaaaaaa"), 80), story("https://youtu.be/aaaaaaaaaaa", 300), story(watch("aaaaaaaaaaa"), 120)],
            [item("aaaaaaaaaaa")],
        )
        self.assertEqual(Video.objects.get().hn_points, 300)

    def test_hand_added_video_has_no_points(self):
        video = Video.objects.create(
            youtube_id="aaaaaaaaaaa", category=Category.objects.get(name=MISCELLANEOUS), title="x",
            uploaded_at=date(2019, 1, 1),
        )
        self.assertIsNone(video.hn_points)

    def test_later_import_does_not_change_stored_points(self):
        Video.objects.create(
            youtube_id="aaaaaaaaaaa", category=Category.objects.get(name=MISCELLANEOUS), title="x",
            uploaded_at=date(2019, 1, 1), hn_points=77,
        )
        self.run_import([story(watch("aaaaaaaaaaa"), 500)], [])
        self.assertEqual(Video.objects.get().hn_points, 77)

    def test_failed_algolia_page_is_logged_and_later_pages_still_import_then_rerun_gets_it(self):
        ids = ("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
        pages = [[story(watch(i))] for i in ids]
        healthy = FakeAlgolia(pages)

        def page_two_down(url, *a, **kw):
            if parse_qs(urlparse(url).query)["page"] == ["1"]:
                raise URLError("down")
            return healthy(url, *a, **kw)

        edge = FakeYouTube([item(i) for i in ids])
        with self.assertLogs("catalog.hacker_news", "ERROR") as logs, self.assertRaises(CommandError):
            with mock.patch("catalog.hacker_news.urlopen", page_two_down), mock.patch("catalog.youtube.urlopen", edge):
                call_command("import_hn", stdout=StringIO())
        self.assertIn("page 1", logs.output[0])
        self.assertEqual(self.misc_ids(), {"aaaaaaaaaaa", "ccccccccccc"})
        self.run_import(pages, [item(i) for i in ids])
        self.assertEqual(self.misc_ids(), set(ids))


class HnStateTests(TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.state_file = os.path.join(state_dir.name, "hn_last_run")
        env = mock.patch.dict(os.environ, {"HN_IMPORT_STATE_FILE": self.state_file})
        env.start()
        self.addCleanup(env.stop)

    def test_empty_or_corrupt_state_file_counts_as_never_run(self):
        for text in ("", "garbage"):
            with open(self.state_file, "w") as handle:
                handle.write(text)
            self.assertIsNone(hn_state.read_last_run())

    def test_write_replaces_the_file_atomically(self):
        with mock.patch("catalog.hn_state.os.replace", wraps=os.replace) as replace:
            hn_state.write_last_run(123)
        replace.assert_called_once()
        self.assertEqual(hn_state.read_last_run(), 123)


SLICE_CAP = 2  # stub Algolia returns at most this many hits per query, like the real cap
OLDEST = 1160000000  # shortly after Hacker News began (Oct 2006)


def dated(url, created, points=100):
    return {"url": url, "points": points, "created_at_i": created}


class FakeSlicedAlgolia:
    """Honours points and created_at_i filters but returns only SLICE_CAP hits per query."""

    def __init__(self, stories):
        self.stories, self.urls = stories, []

    def __call__(self, url, *a, **kw):
        self.urls.append(url)
        filters = parse_qs(urlparse(url).query)["numericFilters"][0]
        floor = int(re.search(r"points>=(\d+)", filters).group(1))
        start = int(re.search(r"created_at_i>=(\d+)", filters).group(1))
        end = int(re.search(r"created_at_i<(\d+)", filters).group(1))
        found = [s for s in self.stories if s["points"] >= floor and start <= s["created_at_i"] < end]
        body = {"hits": found[:SLICE_CAP], "nbHits": len(found), "nbPages": 1}
        return io.BytesIO(json.dumps(body).encode())


class FullHistoryTests(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)
        claude = mock.patch("catalog.claude_cli.subprocess.run", FakeClaude())
        claude.start()
        self.addCleanup(claude.stop)

    def run_full(self, stories, items):
        with mock.patch("catalog.hacker_news.urlopen", FakeSlicedAlgolia(stories)), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube(items)), \
                mock.patch("catalog.hacker_news.RESULT_CAP", SLICE_CAP):
            call_command("import_hn", full=True, stdout=StringIO())

    def test_full_mode_imports_every_story_even_when_one_query_is_capped(self):
        recent = int(time.time()) - 100
        ids = [vid(n) for n in range(5)]
        times = [OLDEST, OLDEST + 1, OLDEST + 2, OLDEST + 3, recent]
        stories = [dated(watch(i), t) for i, t in zip(ids, times)]
        stories.append(dated(watch(vid(9)), OLDEST + 1, points=49))
        self.run_full(stories, [item(i) for i in ids + [vid(9)]])
        got = set(Video.objects.filter(category__name=MISCELLANEOUS).values_list("youtube_id", flat=True))
        self.assertEqual(got, set(ids))

    def test_full_mode_failed_slice_page_exits_non_zero_and_keeps_the_rest(self):
        def second_page_down(url, *a, **kw):
            if parse_qs(urlparse(url).query)["page"] == ["1"]:
                raise URLError("down")
            body = {"hits": [dated(watch(vid(1)), OLDEST)], "nbHits": 1, "nbPages": 2}
            return io.BytesIO(json.dumps(body).encode())

        with mock.patch("catalog.hacker_news.urlopen", second_page_down), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube([item(vid(1))])), \
                self.assertLogs("catalog.hacker_news", "ERROR"), self.assertRaises(CommandError):
            call_command("import_hn", full=True, stdout=StringIO())
        self.assertTrue(Video.objects.filter(youtube_id=vid(1)).exists())

    def test_incremental_run_over_the_cap_is_sliced_so_no_story_is_lost(self):
        ids = [vid(n) for n in range(5)]
        stories = [dated(watch(i), OLDEST + n) for n, i in enumerate(ids)]
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        env = {"HN_IMPORT_STATE_FILE": os.path.join(state_dir.name, "hn_last_run")}
        with mock.patch.dict(os.environ, env), mock.patch("catalog.hacker_news.urlopen", FakeSlicedAlgolia(stories)), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube([item(i) for i in ids])), \
                mock.patch("catalog.hacker_news.RESULT_CAP", SLICE_CAP):
            call_command("import_hn", incremental=True, stdout=StringIO())
        self.assertEqual(Video.objects.count(), len(ids))

    def test_failed_probe_is_recorded_names_its_slice_and_the_rest_still_imports(self):
        recent = int(time.time()) - 100
        stories = [dated(watch(vid(n)), OLDEST + n) for n in range(3)] + [dated(watch(vid(9)), recent)]
        real, calls = FakeSlicedAlgolia(stories), []

        def second_request_down(url, *a, **kw):
            calls.append(url)
            if len(calls) == 2:
                raise URLError("down")
            return real(url, *a, **kw)

        with mock.patch("catalog.hacker_news.urlopen", second_request_down), \
                mock.patch("catalog.youtube.urlopen", FakeYouTube([item(vid(9))])), \
                mock.patch("catalog.hacker_news.RESULT_CAP", SLICE_CAP), \
                self.assertLogs("catalog.hacker_news", "ERROR") as logs, self.assertRaises(CommandError):
            call_command("import_hn", full=True, stdout=StringIO())
        self.assertIn("slice", logs.output[0])
        self.assertTrue(Video.objects.filter(youtube_id=vid(9)).exists())

    def test_one_second_slice_over_the_cap_logs_a_warning(self):
        stories = [dated(watch(vid(n)), OLDEST) for n in range(3)]
        with mock.patch("catalog.hacker_news.urlopen", FakeSlicedAlgolia(stories)), \
                mock.patch("catalog.hacker_news.RESULT_CAP", SLICE_CAP), \
                self.assertLogs("catalog.hacker_news", "WARNING") as logs:
            found, failed = hacker_news.fetch_all_stories(OLDEST, OLDEST + 1)
        self.assertEqual((len(found), failed), (SLICE_CAP, []))
        self.assertIn(str(OLDEST), logs.output[0])


class FetchKeepsOnlyYouTubeTests(TestCase):
    def test_lookalike_hosts_dropped_and_real_youtube_hosts_kept(self):
        kept = [watch(vid(1)), f"https://youtube.com/watch?v={vid(2)}",
                f"https://m.youtube.com/watch?v={vid(3)}", f"https://youtu.be/{vid(4)}"]
        dropped = [f"https://notyoutube.com/watch?v={vid(5)}", "https://example.com/youtu-be-story",
                   f"https://youtu.be.evil.com/{vid(6)}"]
        algolia = FakeAlgolia([[story(url) for url in kept + dropped]])
        with mock.patch("catalog.hacker_news.urlopen", algolia):
            stories, failed = hacker_news.fetch_stories()
        self.assertEqual([url for url, _, _ in stories], kept)
        self.assertEqual(failed, [])
