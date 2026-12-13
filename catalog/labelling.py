"""Labelling: pick one existing Category per Video from its Hacker News and YouTube titles."""
import json
from dataclasses import dataclass

from catalog import claude_cli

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


def label_all(items: list[LabelInput], categories: list[str]) -> dict[str, str]:
    """Label in sequential batches; any CliError propagates and nothing from the failed batch is returned."""
    labels: dict[str, str] = {}
    for offset in range(0, len(items), LABEL_BATCH_SIZE):
        labels |= label_batch(items[offset:offset + LABEL_BATCH_SIZE], categories)
    return labels
