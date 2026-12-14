"""Run history: the last-run time and the skip counts, and what survives a crash between saving them."""
import tempfile
import unittest
from pathlib import Path

from feeder.run_history import OVERLAP_SECONDS, FeederRunHistory, SkipCountsError

LAST_RUN = 1_700_000_000


class FeederRunHistoryTests(unittest.TestCase):
    def setUp(self):
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        self.dir = Path(state_dir.name)
        self.history = FeederRunHistory(self.dir / "hn_last_run")

    def test_counts_round_trip(self):
        self.history.save_skip_counts({"aaaaaaaaaaa": 2})
        self.assertEqual(self.history.skip_counts(), {"aaaaaaaaaaa": 2})

    def test_missing_counts_file_means_no_skips_yet(self):
        self.assertEqual(self.history.skip_counts(), {})

    def test_corrupt_or_wrong_shaped_counts_file_stops_the_run(self):
        for text in ('', '{not json', '[1, 2]', '{"a": "x"}', '{"a": true}', '{"a": 1.5}', '"text"'):
            with self.subTest(text=text):
                self.history.skip_counts_path.write_text(text)
                with self.assertRaises(SkipCountsError):
                    self.history.skip_counts()

    def test_since_reads_everything_when_never_run(self):
        self.assertIsNone(self.history.since(incremental=True))

    def test_since_reads_everything_when_the_last_run_file_is_corrupt(self):
        for text in ('', 'soon'):
            with self.subTest(text=text):
                self.history.last_run_path.write_text(text)
                self.assertIsNone(self.history.since(incremental=True))

    def test_since_starts_one_overlap_before_the_last_run(self):
        self.history.commit(LAST_RUN, full=False)
        self.assertEqual(self.history.since(incremental=True), LAST_RUN - OVERLAP_SECONDS)

    def test_since_ignores_the_last_run_when_not_incremental(self):
        self.history.commit(LAST_RUN, full=False)
        self.assertIsNone(self.history.since(incremental=False))

    def test_full_run_does_not_move_the_last_run(self):
        self.history.commit(LAST_RUN, full=True)
        self.assertFalse(self.history.last_run_path.exists())

    def test_crash_before_commit_keeps_counts_and_leaves_the_last_run_alone(self):
        self.history.commit(LAST_RUN, full=False)
        self.history.save_skip_counts({"aaaaaaaaaaa": 1})  # a batch was uploaded, then the run died before commit
        after_crash = FeederRunHistory(self.history.last_run_path)
        self.assertEqual(after_crash.skip_counts(), {"aaaaaaaaaaa": 1})
        self.assertEqual(after_crash.since(incremental=True), LAST_RUN - OVERLAP_SECONDS)

    def test_no_temp_file_is_left_after_writes(self):
        self.history.commit(LAST_RUN, full=False)
        self.history.save_skip_counts({})
        self.assertEqual(sorted(path.name for path in self.dir.iterdir()), ["hn_last_run", "per_video_skip_counts.json"])


if __name__ == "__main__":
    unittest.main()
