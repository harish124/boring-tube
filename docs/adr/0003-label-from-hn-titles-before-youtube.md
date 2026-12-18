# ADR-0003: Label from Hacker News titles before the YouTube lookup, with Claude naming the Category
**Status:** Proposed | **Date:** 2026-12-18

> Changes the **Labelling** rules of [ADR-0002](0002-label-with-local-claude-cli.md): order, input, and Category choice. The Claude CLI decision there still holds.

## Context
- A Hacker News story holds only a title, but that is enough to name a topic; the YouTube lookup needs an API key and is the slow, quota-limited step.
- Re-labelling the same saved stories costs Claude usage each time; a fixed Category list forces the owner to guess topics before seeing the data.

| Option | Key Strength | Primary Trade-off / Verdict |
| :--- | :--- | :--- |
| **Label first, from HN title, save to file** | Runs with no key; paid once per story | **Chosen:** wastes calls on videos YouTube later rejects |
| **Label after YouTube lookup (today)** | Adds the YouTube title; skips rejected videos | **Rejected:** blocked without a key; labels lost if the run stops |
| **Add descriptions to the prompt** | More context per video | **Rejected:** long text makes each call costlier |

## Decision
- **We will:** label each saved story from its Hacker News title alone, before any YouTube call, and save the label beside the story in a local file.
- **We will:** let Claude name the **Category** freely; there is no allowlist. The App creates a **Category** the first time a label arrives.
- **Invariant:** a story is labelled once; later runs read the saved label and never ask Claude again.

## Consequences
- **Positive:** labelling needs no YouTube key; a crashed run loses nothing; no Category list to maintain.
- **Negative (Trade-off):** free names can drift ("Music", "Musical"), so the owner merges Categories in admin; "Labelling never creates a Category" ([ADR-0002](0002-label-with-local-claude-cli.md), `GLOSSARY.md`) no longer holds.
- **Compliance:** tests assert the label step makes no YouTube call, a saved label is not re-asked, and an unknown label creates its **Category** on upload.
