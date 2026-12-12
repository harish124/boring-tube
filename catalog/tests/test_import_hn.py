"""HN import. Algolia and videos.list are stubbed at the HTTP edge (urlopen); no network."""
import io
import json
import os
import re
import time
from datetime import date
from io import StringIO
from unittest import mock
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse

from django.core.management import CommandError, call_command
from django.test import TestCase

from catalog.models import MISCELLANEOUS, Category, Video
from catalog.tests.test_youtube import FakeYouTube, item

MANY_VIDEOS = 120  # three videos.list batches: 50 + 50 + 20
FAILED_RUN_IMPORTED = 10  # the two later batches of a 60-video run when batch 1 fails
FAILED_RUN_TOTAL = 60


def vid(number):
    return f"v{number:010d}"


def story(url, points=100):
    return {"url": url, "points": points}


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
        hits = [hit for hit in self.pages[page] if hit["points"] >= floor]
        return io.BytesIO(json.dumps({"hits": hits, "nbPages": len(self.pages)}).encode())


class ImportHnTests(TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"YOUTUBE_API_KEY": "test-key"})
        env.start()
        self.addCleanup(env.stop)

    def run_import(self, stories, items, youtube_edge=None):
        algolia = FakeAlgolia(stories if isinstance(stories[0], list) else [stories])
        edge = youtube_edge or FakeYouTube(items)
        out = StringIO()
        with mock.patch("catalog.hacker_news.urlopen", algolia), mock.patch("catalog.youtube.urlopen", edge):
            call_command("import_hn", stdout=out)
        return out.getvalue(), edge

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
             {"title": "Ask HN: see youtube.com/watch?v=eeeeeeeeeee", "points": 300}],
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
            "Found 5, imported 1. Skipped: duplicate 0, already_in_catalog 0, unavailable 2, too_short 1, "
            "not_embeddable 1.\n",
        )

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
