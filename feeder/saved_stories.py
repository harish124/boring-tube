"""Hacker News stories kept on disk, so later steps can run again without asking Hacker News again."""
import json
import logging
from pathlib import Path

from feeder.hacker_news import HackerNewsError
from feeder.run_history import write_atomically

log = logging.getLogger(__name__)

SAVED_FILE = "hn_stories.json"
Story = tuple[str, int, str]


def load(path: Path) -> list[Story]:
    """Every saved (url, points, title); none when nothing is saved yet, an error when the file is unusable."""
    try:
        log.debug("trying: text = path.read_text()")
        text = path.read_text()
    except FileNotFoundError:
        log.debug("no saved stories file yet at %s", path)
        return []
    try:
        log.debug("trying: return [(url, points, title) for url, points, title in json.loads(text)]")
        return [(url, points, title) for url, points, title in json.loads(text)]
    except (ValueError, TypeError) as exc:
        log.error("saved stories file %s is unusable: %s", path, exc)
        raise HackerNewsError(f"saved stories file {path} is unusable; fix or delete it") from exc


def save(path: Path, stories: list[Story]) -> None:
    """Merge `stories` into the file by url, keeping the higher points, so a re-fetch never loses or doubles one."""
    merged = {url: (points, title) for url, points, title in load(path)}
    for url, points, title in stories:
        if url not in merged or points > merged[url][0]:
            merged[url] = (points, title)
    write_atomically(path, json.dumps([[url, points, title] for url, (points, title) in merged.items()]))
