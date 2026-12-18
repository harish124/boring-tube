"""The Feeder's one policy for work done in batches: stop the run, retry the batch next run, or let the error out."""
import logging
from collections.abc import Callable, Sequence

log = logging.getLogger(__name__)


def run_in_batches(items: Sequence, size: int, process: Callable[[list], bool],
                   retry_next_run: tuple[type[Exception], ...], stop: tuple[type[Exception], ...] = ()) -> list[tuple[int, list]]:
    """(number, batch) of each batch that returned False or raised a retry_next_run error.
    An error in `stop` (checked first) or an unnamed one ends the run, leaving later batches unprocessed."""
    failed = []
    for number, offset in enumerate(range(0, len(items), size), start=1):
        batch = list(items[offset:offset + size])
        try:
            log.debug("trying: done = process(batch)")
            done = process(batch)
        except stop as exc:
            log.error("batch %d hit an error that stops the run: %s", number, exc)
            raise
        except retry_next_run as exc:
            log.error("batch %d failed (%d items, first %s), retries next run: %s", number, len(batch), batch[0], exc)
            done = False
        if not done:
            failed.append((number, batch))
    return failed
