"""Skip-count file: a file of the wrong shape counts as empty and is logged."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from feeder import hn_state


class SkipCountsTests(unittest.TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        env = mock.patch.dict(os.environ, {hn_state.STATE_FILE_ENV: os.path.join(state_dir.name, "hn_last_run")})
        env.start()
        self.addCleanup(env.stop)

    def test_counts_round_trip(self):
        hn_state.write_skip_counts({"aaaaaaaaaaa": 2})
        self.assertEqual(hn_state.read_skip_counts(), {"aaaaaaaaaaa": 2})

    def test_missing_file_means_no_skips_yet(self):
        self.assertEqual(hn_state.read_skip_counts(), {})

    def test_corrupt_or_wrong_shaped_file_stops_the_run(self):
        for text in ('', '{not json', '[1, 2]', '{"a": "x"}', '{"a": true}', '{"a": 1.5}', '"text"'):
            with self.subTest(text=text):
                hn_state.skip_counts_path().write_text(text)
                with self.assertRaises(hn_state.SkipCountsError):
                    hn_state.read_skip_counts()

    def test_no_temp_file_is_left_after_writes(self):
        hn_state.write_last_run(5)
        hn_state.write_skip_counts({})
        names = sorted(path.name for path in Path(hn_state.state_path()).parent.iterdir())
        self.assertEqual(names, ["hn_last_run", "per_video_skip_counts.json"])


if __name__ == "__main__":
    unittest.main()
