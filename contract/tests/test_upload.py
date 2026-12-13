import unittest
from datetime import date
from types import SimpleNamespace

from contract import upload

DETAILS = SimpleNamespace(title="T", description="D", duration_seconds=600, views=10, likes=2, uploaded_at=date(2024, 5, 1))


class RowBuilderTests(unittest.TestCase):
    def test_new_video_row_carries_every_video_field_and_the_category(self):
        row = upload.new_video_row("abc", "Music", DETAILS, 120)
        self.assertEqual(set(row), {"youtube_id", "category", *upload.VIDEO_FIELDS})
        self.assertEqual((row["uploaded_at"], row["hn_points"]), ("2024-05-01", 120))

    def test_new_video_row_leaves_out_unknown_points(self):
        self.assertNotIn("hn_points", upload.new_video_row("abc", "Music", DETAILS, None))

    def test_refresh_row_keeps_the_category_and_points_out_and_marks_available(self):
        row = upload.refresh_row("abc", DETAILS)
        self.assertEqual(set(row), {"youtube_id", "unavailable", *upload.VIDEO_FIELDS} - {"hn_points"})
        self.assertIs(row["unavailable"], False)

    def test_unavailable_row_flags_only_the_flag(self):
        self.assertEqual(upload.unavailable_row("abc"), {"youtube_id": "abc", "unavailable": True})

    def test_parked_row(self):
        self.assertEqual(upload.parked_row("abc", upload.ErrorCode.TOO_SHORT, 1),
                         {"youtube_id": "abc", "error_code": "TOO_SHORT", "attempts": 1})


class RowReaderTests(unittest.TestCase):
    def test_video_values_ignore_hidden_unavailable_and_unknown_keys(self):
        row = {"youtube_id": "abc", "title": "T", "hidden": True, "unavailable": True, "junk": 1}
        self.assertEqual(upload.video_values(row), {"title": "T"})

    def test_update_values_accept_unavailable(self):
        self.assertEqual(upload.update_values({"unavailable": True, "hidden": True}), {"unavailable": True})

    def test_parked_values(self):
        self.assertEqual(upload.parked_values({"error_code": "TOO_SHORT", "attempts": 2, "x": 1}),
                         {"error_code": "TOO_SHORT", "attempts": 2})
