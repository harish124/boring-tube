"""The Feeder's record of earlier runs: when the last run succeeded, and how often each video failed labelling."""
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

# The names are what the owner's setup already uses: renaming them would make the Feeder forget its last run and counts.
LAST_RUN_FILE_ENV = "HN_IMPORT_STATE_FILE"
DEFAULT_LAST_RUN_FILE = "hn_last_run"
SKIP_COUNTS_FILE = "per_video_skip_counts.json"
# A story can cross the points floor days after posting; re-reading a day is cheap as dedupe drops repeats.
OVERLAP_SECONDS = 86_400


class SkipCountsError(Exception):
    """The per-video skip counts file is damaged; the run stops rather than forget the counts."""


def is_skip_count_mapping_valid(value) -> bool:
    """A dict of str ids to int counts (bool is not a count)."""
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(count, int) and not isinstance(count, bool)
        for key, count in value.items())


def write_atomically(path: Path, text: str) -> None:
    """Write beside the file, then rename, so a crash never leaves a half-written file."""
    tmp_file = path.with_name(path.name + ".tmp")
    tmp_file.write_text(text)
    os.replace(tmp_file, path)


class FeederRunHistory:
    """Skip counts save after every batch, the last-run time only on success; a crash between re-reads the same stories.
    Uploaded videos are then dropped as known, but one that failed labelling is counted again and its video may be parked one run early."""

    def __init__(self, last_run_path: Path | None = None):
        self.last_run_path = last_run_path or Path(os.environ.get(LAST_RUN_FILE_ENV) or DEFAULT_LAST_RUN_FILE)
        # LABELLING_FAILED attempts live in a local file beside the last-run file: the App only learns an id once it is finally parked.
        self.skip_counts_path = self.last_run_path.with_name(SKIP_COUNTS_FILE)

    def since(self, incremental: bool) -> int | None:
        """Where to start reading Hacker News, overlap included; None means read everything."""
        last_run = self._read_last_run() if incremental else None
        return None if last_run is None else last_run - OVERLAP_SECONDS

    def saved_file(self, name: str) -> Path:
        """Where a file the Feeder keeps between runs lives: beside the last-run file."""
        return self.last_run_path.with_name(name)

    def commit(self, started: int, full: bool) -> None:
        """Record a successful run; a full run is not an incremental last-run time."""
        if not full:
            write_atomically(self.last_run_path, str(started))

    def skip_counts(self) -> dict[str, int]:
        try:
            log.debug("trying: counts = json.loads(self.skip_counts_path.read_text())")
            counts = json.loads(self.skip_counts_path.read_text())
        except FileNotFoundError:  # first run: nothing skipped yet
            log.info("no skip counts file yet, starting from none")
            return {}
        except ValueError as exc:
            log.error("skip counts file is not json: %s", exc)
            raise SkipCountsError(f"{self.skip_counts_path} is not json ({exc}); fix or delete it, then run again") from exc
        if not is_skip_count_mapping_valid(counts):
            raise SkipCountsError(f"{self.skip_counts_path} is not a map of video id to count; fix or delete it, then run again")
        return counts

    def save_skip_counts(self, counts: dict[str, int]) -> None:
        write_atomically(self.skip_counts_path, json.dumps(counts))

    def _read_last_run(self) -> int | None:
        try:
            log.debug("trying: return int(self.last_run_path.read_text())")
            return int(self.last_run_path.read_text())
        except (FileNotFoundError, ValueError) as exc:  # empty or corrupt counts as never run
            log.warning("no usable last-run file, treating as never run: %s", exc)
            return None
