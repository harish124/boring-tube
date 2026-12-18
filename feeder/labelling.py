"""Labelling: Claude names one Category per Video from its Hacker News title alone (ADR-0003)."""
import json
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from time import sleep

from contract.upload import MAX_CATEGORY_NAME_LENGTH
from feeder import claude_cli
from feeder.batches import run_in_batches

log = logging.getLogger("feeder.labelling")
# Doubling waits (2s, 4s, 8s) give a brief outage time to clear without stalling a run for long.
RETRY_WAITS_SECONDS = (2, 4, 8)
# Fifty titles per call keeps the answer short and a full history to about 72 calls.
LABEL_BATCH_SIZE = 50
INSTRUCTION = ("Name one short topic category (one to three words, Title Case, such as Music or Space Exploration) "
               "for each video, from its Hacker News title. Use Miscellaneous only when no topic fits. "
               "Answer for every id.\n")
# Reuse hint: the names already given, most used first; more than this makes every call's prompt long for little gain.
MAX_NAMES_SHOWN = 80


@dataclass(frozen=True)
class LabelInput:
    youtube_id: str
    hn_title: str


def build_schema() -> dict:
    name = {"type": "string", "minLength": 1, "maxLength": MAX_CATEGORY_NAME_LENGTH}
    row = {"type": "object", "required": ["id", "category"], "additionalProperties": False,
           "properties": {"id": {"type": "string"}, "category": name}}
    return {"type": "object", "required": ["labels"],
            "properties": {"labels": {"type": "array", "items": row}}}


def build_prompt(batch: list[LabelInput], used: Counter) -> str:
    """The instruction, the names already in use (so Claude reuses one when the topic fits), then the titles as JSON."""
    items = [{"id": one.youtube_id, "hn_title": one.hn_title} for one in batch]
    names = json.dumps([name for name, _ in used.most_common(MAX_NAMES_SHOWN)])
    return f"{INSTRUCTION}Names already in use, reuse one when the topic fits, else coin a new one: {names}\n{json.dumps(items)}"


def clean_name(name) -> str:
    """The name with spaces tidied and cut to the App's limit; empty when it is not usable text."""
    return " ".join(name.split())[:MAX_CATEGORY_NAME_LENGTH] if isinstance(name, str) else ""


def valid_row(row, asked: set[str]) -> bool:
    """A dict row naming a sent id with a usable category name; anything else is ignored."""
    return isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"] in asked and bool(clean_name(row.get("category")))


def label_batch(batch: list[LabelInput], used: Counter) -> dict[str, str]:
    """Valid answers only: malformed rows, ids outside the batch and repeats are dropped."""
    answer = claude_cli.ask_json(build_prompt(batch, used), build_schema())
    asked = {one.youtube_id for one in batch}
    labels: dict[str, str] = {}
    rows = answer.get("labels")
    for row in rows if isinstance(rows, list) else []:
        if valid_row(row, asked) and row["id"] not in labels:
            labels[row["id"]] = clean_name(row["category"])
    return labels


def label_with_retry(batch: list[LabelInput], used: Counter) -> dict[str, str]:
    """Retry a failed call after each wait; once retries run out, raise CliError for the caller to record."""
    for wait in (*RETRY_WAITS_SECONDS, None):
        try:
            log.debug("trying: return label_batch(batch, used)")
            return label_batch(batch, used)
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


def label_all(items: list[LabelInput], saved: dict[str, str],
              on_labels: Callable[[dict[str, str]], None]) -> tuple[dict[str, str], set[str]]:
    """(labels, ids of batches that failed). Each call is shown the names in use, those in `saved` and those just given.
    `on_labels` gets each batch's answers at once, so a stop loses none. A UsageLimitError propagates."""
    labels: dict[str, str] = {}
    used = Counter(saved.values())

    def label_one(batch: list[LabelInput]) -> bool:
        answered = label_with_retry(batch, used)
        labels.update(answered)
        used.update(answered.values())
        on_labels(answered)
        return True

    failed = run_in_batches(items, LABEL_BATCH_SIZE, label_one, (claude_cli.CliError,), stop=(claude_cli.UsageLimitError,))
    return labels, {one.youtube_id for _, batch in failed for one in batch}
