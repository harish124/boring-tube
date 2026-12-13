"""Labelling: pick one existing Category per Video from its Hacker News and YouTube titles."""
import json
import logging
from dataclasses import dataclass
from time import sleep

from catalog import claude_cli

log = logging.getLogger("catalog.labelling")
# Doubling waits (2s, 4s, 8s) give a brief outage time to clear without stalling a run for long.
RETRY_WAITS_SECONDS = (2, 4, 8)
# Fifty titles per call keeps the answer short and a full history to about 72 calls.
LABEL_BATCH_SIZE = 50
INSTRUCTION = ("Pick exactly one category for each video, from its Hacker News title and YouTube title. "
               "Use Miscellaneous only when no other category fits. Answer for every id.\n")


@dataclass(frozen=True)
class LabelInput:
    youtube_id: str
    hn_title: str
    youtube_title: str


def build_schema(categories: list[str]) -> dict:
    row = {"type": "object", "required": ["id", "category"], "additionalProperties": False,
           "properties": {"id": {"type": "string"}, "category": {"type": "string", "enum": categories}}}
    return {"type": "object", "required": ["labels"],
            "properties": {"labels": {"type": "array", "items": row}}}


def build_prompt(batch: list[LabelInput]) -> str:
    items = [{"id": one.youtube_id, "hn_title": one.hn_title, "youtube_title": one.youtube_title} for one in batch]
    return INSTRUCTION + json.dumps(items)


def label_batch(batch: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Valid answers only: ids outside the batch, repeated ids and unknown categories are dropped."""
    answer = claude_cli.ask_json(build_prompt(batch), build_schema(categories))
    asked = {one.youtube_id for one in batch}
    seen: set[str] = set()
    labels: dict[str, str] = {}
    for row in answer.get("labels", []):
        youtube_id, category = row.get("id"), row.get("category")
        if youtube_id in asked and youtube_id not in seen and category in categories:
            labels[youtube_id] = category
        seen.add(youtube_id)
    return labels


def label_with_retry(batch: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Retry a failed call after each wait; once retries run out, store nothing for the batch (next run retries)."""
    for wait in (*RETRY_WAITS_SECONDS, None):
        try:
            return label_batch(batch, categories)
        except claude_cli.UsageLimitError:
            raise
        except claude_cli.CliError as exc:
            if wait is None:
                log.error("label batch skipped after %d retries (first id %s): %s",
                          len(RETRY_WAITS_SECONDS), batch[0].youtube_id, exc)
                return {}
            log.warning("label call failed, retrying in %ds: %s", wait, exc)
            sleep(wait)
    return {}


def label_all(items: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Label in sequential batches; a UsageLimitError propagates, other failed batches are skipped."""
    labels: dict[str, str] = {}
    for offset in range(0, len(items), LABEL_BATCH_SIZE):
        labels |= label_with_retry(items[offset:offset + LABEL_BATCH_SIZE], categories)
    return labels
