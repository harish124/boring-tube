"""Remembers when the Hacker News import last succeeded, in a one-number text file."""
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

STATE_FILE_ENV = "HN_IMPORT_STATE_FILE"
DEFAULT_STATE_FILE = "hn_last_run"
# A story can cross the points floor days after posting; re-reading a day is cheap as dedupe drops repeats.
OVERLAP_SECONDS = 86_400


def state_path() -> Path:
    return Path(os.environ.get(STATE_FILE_ENV) or DEFAULT_STATE_FILE)


def read_last_run() -> int | None:
    try:
        log.debug("trying: return int(state_path().read_text())")
        return int(state_path().read_text())
    except (FileNotFoundError, ValueError) as exc:  # empty or corrupt counts as never run
        log.warning("no usable last-run file, treating as never run: %s", exc)
        return None


def write_atomically(path: Path, text: str) -> None:
    """Write beside the file, then rename, so a crash never leaves a half-written state file."""
    tmp_file = path.with_name(path.name + ".tmp")
    tmp_file.write_text(text)
    os.replace(tmp_file, path)


def write_last_run(timestamp: int) -> None:
    write_atomically(state_path(), str(timestamp))


def skip_counts_path() -> Path:
    # LABELLING_FAILED attempts live in a local file beside the checkpoint: the App only learns an id once it is finally parked.
    return state_path().with_name("per_video_skip_counts.json")


def is_skip_count_mapping_valid(value) -> bool:
    """A dict of str ids to int counts (bool is not a count)."""
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(count, int) and not isinstance(count, bool)
        for key, count in value.items())


class SkipCountsError(Exception):
    """The per-video skip counts file is damaged; the run stops rather than forget the counts."""


def read_skip_counts() -> dict[str, int]:
    path = skip_counts_path()
    try:
        log.debug("trying: counts = json.loads(path.read_text())")
        counts = json.loads(path.read_text())
    except FileNotFoundError:  # first run: nothing skipped yet
        log.info("no skip counts file yet, starting from none")
        return {}
    except ValueError as exc:
        log.error("skip counts file is not json: %s", exc)
        raise SkipCountsError(f"{path} is not json ({exc}); fix or delete it, then run again") from exc
    if not is_skip_count_mapping_valid(counts):
        raise SkipCountsError(f"{path} is not a map of video id to count; fix or delete it, then run again")
    return counts


def write_skip_counts(counts: dict[str, int]) -> None:
    write_atomically(skip_counts_path(), json.dumps(counts))
