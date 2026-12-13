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
        return int(state_path().read_text())
    except (FileNotFoundError, ValueError) as exc:  # empty or corrupt counts as never run
        log.warning("no usable last-run file, treating as never run: %s", exc)
        return None


def write_last_run(timestamp: int) -> None:
    path = state_path()
    tmp_file = path.with_name(path.name + ".tmp")
    tmp_file.write_text(str(timestamp))
    os.replace(tmp_file, path)


def skip_counts_path() -> Path:
    # LABEL_SKIPPED attempts live in a local file beside the checkpoint: the App only learns an id once it is finally parked.
    return state_path().with_name("label_skips.json")


def read_skip_counts() -> dict[str, int]:
    try:
        return json.loads(skip_counts_path().read_text())
    except (FileNotFoundError, ValueError) as exc:  # empty or corrupt counts as no skips yet
        log.warning("no usable label-skips file, starting from none: %s", exc)
        return {}


def write_skip_counts(counts: dict[str, int]) -> None:
    path = skip_counts_path()
    tmp_file = path.with_name(path.name + ".tmp")
    tmp_file.write_text(json.dumps(counts))
    os.replace(tmp_file, path)
