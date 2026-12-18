"""run_in_batches: each failure class once; a stop error, a retry-next-run error, a partial batch, and an unnamed error."""
import unittest

from feeder.batches import run_in_batches


class Retryable(Exception):
    pass


class Fatal(Retryable):
    """A subclass of the retryable error that must still stop the run."""


class RunInBatchesTests(unittest.TestCase):
    def run_with(self, process, **kwargs):
        seen = []

        def record(batch):
            seen.append(batch)
            return process(batch)

        return seen, run_in_batches([1, 2, 3, 4, 5], 2, record, (Retryable,), **kwargs)

    def test_every_batch_runs_and_nothing_fails_when_each_returns_true(self):
        seen, failed = self.run_with(lambda batch: True)
        self.assertEqual((seen, failed), ([[1, 2], [3, 4], [5]], []))

    def test_batch_returning_false_is_listed_as_failed_and_the_rest_still_run(self):
        seen, failed = self.run_with(lambda batch: batch != [3, 4])
        self.assertEqual((len(seen), failed), (3, [(2, [3, 4])]))

    def test_retry_next_run_error_is_listed_as_failed_and_the_rest_still_run(self):
        def process(batch):
            if batch == [1, 2]:
                raise Retryable("boom")
            return True

        seen, failed = self.run_with(process)
        self.assertEqual((len(seen), failed), (3, [(1, [1, 2])]))

    def test_stop_error_ends_the_run_even_when_it_is_also_a_retry_error(self):
        def process(batch):
            raise Fatal("limit")

        seen = []
        with self.assertRaises(Fatal):
            run_in_batches([1, 2, 3], 1, lambda batch: seen.append(batch) or process(batch), (Retryable,), stop=(Fatal,))
        self.assertEqual(seen, [[1]])

    def test_unnamed_error_ends_the_run(self):
        seen = []
        with self.assertRaises(KeyError):
            run_in_batches([1, 2, 3], 1, lambda batch: seen.append(batch) or {}[0], (Retryable,))
        self.assertEqual(seen, [[1]])


if __name__ == "__main__":
    unittest.main()
