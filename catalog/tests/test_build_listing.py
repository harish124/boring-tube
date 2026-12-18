"""build_listing called directly: hostile or broken query-string params fall back to safe defaults; no templates render."""
from django.test import TestCase

from catalog.listing import DEFAULT_PAGE_SIZE, build_listing, format_duration
from catalog.models import Category
from catalog.tests.test_listing import make_video

VIDEO_COUNT = 12  # three pages at the default size of 5
PATH = "/category/1/"


class BuildListingTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Science")
        for number in range(VIDEO_COUNT):
            make_video(self.category, number)

    def build(self, **params):
        return build_listing(params, self.category, None, PATH)

    def current_page(self, listing):
        return [item["n"] for item in listing["pager"]["numbers"] if item["current"]]

    def test_page_param_falls_back_or_clamps(self):
        for page, expected in (("999", 3), ("0", 1), ("-4", 1), ("abc", 1), ("", 1), ("2", 2)):
            with self.subTest(page=page):
                self.assertEqual(self.current_page(self.build(page=page)), [expected])

    def test_size_param_outside_the_allowed_sizes_uses_the_default(self):
        for size in ("7", "0", "-1", "x", ""):
            with self.subTest(size=size):
                listing = self.build(size=size)
                self.assertEqual(len(listing["rows"]), DEFAULT_PAGE_SIZE)
                self.assertEqual([item["n"] for item in listing["pager"]["sizes"] if item["current"]], [DEFAULT_PAGE_SIZE])

    def test_start_param_never_pushes_the_pager_window_off_the_three_pages(self):
        for start in ("-3", "0", "500", "x"):
            with self.subTest(start=start):
                numbers = [item["n"] for item in self.build(start=start)["pager"]["numbers"]]
                self.assertEqual(numbers, [1, 2, 3])

    def test_unknown_sort_or_dir_keeps_default_order_and_ascending_links(self):
        listing = self.build(sort="password", dir="sideways")
        self.assertFalse(any(header["active"] for header in listing["headers"]))
        self.assertTrue(all(header["dir"] == "asc" for header in listing["headers"]))

    def test_known_sort_marks_its_header_active(self):
        active = [header["label"] for header in self.build(sort="views", dir="desc")["headers"] if header["active"]]
        self.assertEqual(active, ["Views"])

    def test_row_numbers_continue_across_pages(self):
        self.assertEqual([row["n"] for row in self.build(page="3")["rows"]], [11, 12])

    def test_rows_link_back_to_the_listing_path(self):
        self.assertIn("back=%2Fcategory%2F1%2F", self.build()["rows"][0]["url"])


class FormatDurationTests(TestCase):
    def test_hours_minutes_seconds(self):
        for seconds, expected in ((59, "0:59"), (600, "10:00"), (3725, "1:02:05")):
            with self.subTest(seconds=seconds):
                self.assertEqual(format_duration(seconds), expected)
