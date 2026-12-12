"""Remembers when the Hacker News import last succeeded, in a one-number text file."""
import os
from pathlib import Path

from django.conf import settings

STATE_FILE_ENV = "HN_IMPORT_STATE_FILE"
# A story can cross the points floor days after posting; re-reading a day is cheap as dedupe drops repeats.
OVERLAP_SECONDS = 86_400


def state_path() -> Path:
    return Path(os.environ.get(STATE_FILE_ENV) or settings.BASE_DIR / "hn_last_run")


def read_last_run() -> int | None:
    try:
        return int(state_path().read_text())
    except (FileNotFoundError, ValueError):  # empty or corrupt counts as never run
        return None


def write_last_run(timestamp: int) -> None:
    path = state_path()
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(str(timestamp))
    os.replace(temp, path)
