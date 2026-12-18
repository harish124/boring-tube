"""Saved Hacker News stories: merge by url, survive a restart, and refuse a corrupt file."""
import tempfile
import unittest
from pathlib import Path

from feeder import saved_stories
from feeder.hacker_news import HackerNewsError


class SavedStoriesTests(unittest.TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.path = Path(state_dir.name) / saved_stories.SAVED_FILE

    def test_nothing_saved_yet_loads_empty(self):
        self.assertEqual(saved_stories.load(self.path), [])

    def test_saved_stories_come_back_in_order_with_any_script_in_the_title(self):
        stories = [("https://youtu.be/aaaaaaaaaaa", 90, "கடலோரம்"), ("https://youtu.be/bbbbbbbbbbb", 60, "Café")]
        saved_stories.save(self.path, stories)
        self.assertEqual(saved_stories.load(self.path), stories)

    def test_saving_again_never_doubles_a_story_and_keeps_the_higher_points(self):
        saved_stories.save(self.path, [("u1", 50, "old"), ("u2", 70, "two")])
        saved_stories.save(self.path, [("u1", 80, "new"), ("u2", 60, "lower"), ("u3", 55, "three")])
        self.assertEqual(saved_stories.load(self.path), [("u1", 80, "new"), ("u2", 70, "two"), ("u3", 55, "three")])

    def test_corrupt_or_wrong_shaped_file_stops_the_run(self):
        for text in ("", "{not json", '{"a": 1}', "[[1, 2]]"):
            with self.subTest(text=text):
                self.path.write_text(text)
                with self.assertRaises(HackerNewsError):
                    saved_stories.load(self.path)
