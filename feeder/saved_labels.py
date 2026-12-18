"""Labels Claude has given, kept on disk by video id, so a video is labelled once and never paid for twice (ADR-0003)."""
import json
import logging
from pathlib import Path

from feeder.run_history import write_atomically

log = logging.getLogger(__name__)

SAVED_FILE = "hn_labels.json"


class SavedLabelsError(Exception):
    """The saved labels file exists but cannot be read; fix or delete it."""


def load(path: Path) -> dict[str, str]:
    """Every saved {video id: category name}; empty when nothing is saved yet."""
    try:
        log.debug("trying: text = path.read_text()")
        text = path.read_text()
    except FileNotFoundError:
        log.debug("no saved labels file yet at %s", path)
        return {}
    try:
        log.debug("trying: labels = json.loads(text)")
        labels = json.loads(text)
        if not isinstance(labels, dict) or not all(isinstance(video_id, str) and isinstance(name, str) for video_id, name in labels.items()):
            raise ValueError("expected an object of text to text")
        return labels
    except ValueError as exc:
        log.error("saved labels file %s is unusable: %s", path, exc)
        raise SavedLabelsError(f"saved labels file {path} is unusable; fix or delete it") from exc


def save(path: Path, labels: dict[str, str]) -> None:
    """Add `labels` to the file; an id already labelled keeps its first label."""
    write_atomically(path, json.dumps({**labels, **load(path)}))
