"""Saved labels: keep the first label, survive a restart, refuse a corrupt file."""
import tempfile
import unittest
from pathlib import Path

from feeder import saved_labels
from feeder.saved_labels import SavedLabelsError


class SavedLabelsTests(unittest.TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.path = Path(state_dir.name) / saved_labels.SAVED_FILE

    def test_nothing_saved_yet_loads_empty(self):
        self.assertEqual(saved_labels.load(self.path), {})

    def test_labels_round_trip_in_any_script(self):
        saved_labels.save(self.path, {"aaaaaaaaaaa": "Музыка", "bbbbbbbbbbb": "தமிழ்"})
        self.assertEqual(saved_labels.load(self.path), {"aaaaaaaaaaa": "Музыка", "bbbbbbbbbbb": "தமிழ்"})

    def test_a_video_keeps_its_first_label(self):
        saved_labels.save(self.path, {"aaaaaaaaaaa": "Music"})
        saved_labels.save(self.path, {"aaaaaaaaaaa": "Science", "bbbbbbbbbbb": "News"})
        self.assertEqual(saved_labels.load(self.path), {"aaaaaaaaaaa": "Music", "bbbbbbbbbbb": "News"})

    def test_corrupt_or_wrong_shaped_file_stops_the_run(self):
        for text in ("", "{not json", '["a"]', '{"a": 1}'):
            with self.subTest(text=text):
                self.path.write_text(text)
                with self.assertRaises(SavedLabelsError):
                    saved_labels.load(self.path)
