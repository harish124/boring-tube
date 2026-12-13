"""Labelling: pick one existing Category per Video from its Hacker News and YouTube titles."""
import json
import logging
from dataclasses import dataclass
from time import sleep

from feeder import claude_cli

log = logging.getLogger("feeder.labelling")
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


def valid_row(row, asked: set[str], categories: list[str]) -> bool:
    """A dict row naming a sent id with an existing category; anything else is ignored."""
    if not isinstance(row, dict):
        return False
    youtube_id, category = row.get("id"), row.get("category")
    return isinstance(youtube_id, str) and youtube_id in asked and category in categories


def label_batch(batch: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Valid answers only: malformed rows, ids outside the batch, repeats and unknown categories are dropped."""
    answer = claude_cli.ask_json(build_prompt(batch), build_schema(categories))
    asked = {one.youtube_id for one in batch}
    labels: dict[str, str] = {}
    rows = answer.get("labels")
    for row in rows if isinstance(rows, list) else []:
        if valid_row(row, asked, categories) and row["id"] not in labels:
            labels[row["id"]] = row["category"]
    return labels


def label_with_retry(batch: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Retry a failed call after each wait; once retries run out, raise CliError for the caller to record."""
    for wait in (*RETRY_WAITS_SECONDS, None):
        try:
            log.debug("trying: return label_batch(batch, categories)")
            return label_batch(batch, categories)
        except claude_cli.UsageLimitError as exc:
            log.error("claude usage limit reached: %s", exc)
            raise
        except claude_cli.CliError as exc:
            log.warning("label call failed (next wait %s): %s", wait, exc)
            if wait is None:
                log.error("label batch failed after %d retries (first id %s): %s",
                          len(RETRY_WAITS_SECONDS), batch[0].youtube_id, exc)
                raise
            sleep(wait)
    raise AssertionError("unreachable")


def label_all(items: list[LabelInput], categories: list[str]) -> tuple[dict[str, str], set[str]]:
    """(labels, ids of batches that failed). A UsageLimitError propagates; failed batches are left for the next run."""
    labels: dict[str, str] = {}
    failed: set[str] = set()
    for offset in range(0, len(items), LABEL_BATCH_SIZE):
        batch = items[offset:offset + LABEL_BATCH_SIZE]
        try:
            log.debug("trying: labels |= label_with_retry(batch, categories)")
            labels |= label_with_retry(batch, categories)
        except claude_cli.UsageLimitError as exc:
            log.error("claude usage limit reached: %s", exc)
            raise
        except claude_cli.CliError as exc:
            log.error("label batch given up (first id %s): %s", batch[0].youtube_id, exc)
            failed |= {one.youtube_id for one in batch}
    return labels, failed
