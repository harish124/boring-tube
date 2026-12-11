# ADR-0001: Own Catalog, videos.list refresh, embed, Django
**Status:** Proposed | **Date:** 2026-12-11

## Context
- YouTube `search.list` has its own 100-calls/day project cap; viewer searches would exhaust it.
- Public dislike counts are not returned by the API; own votes would need accounts.
- Stored YouTube titles must be refreshed or deleted within 30 days.

| Option | Key Strength | Primary Trade-off / Verdict |
| :--- | :--- | :--- |
| **Own Catalog + `videos.list` refresh + embed** | Search is local; refresh costs 1 unit per 50 videos | **Chosen:** owner must curate links by hand |
| **Live YouTube search per viewer** | Unlimited choice of videos | **Rejected:** 100 searches/day cap breaks the site |
| **Host own uploads** | Full control, own stats | **Rejected:** storage, transcoding, moderation cost |

## Decision
- **We will:** store YouTube video ids by **Category** in a database; a scheduled job calls `videos.list` in batches of 50 at least every 30 days; **Search** reads only the **Catalog**; videos play in YouTube's embedded player. Built in Python with Django, using Django admin for owner-only curation.
- **Invariant:** `search.list` is never called, and dislikes are never shown.

## Consequences
- **Positive:** near-zero quota use, no viewer accounts, no moderation, owner screens come free.
- **Negative (Trade-off):** the **Catalog** grows only as fast as the owner adds links; dead videos need review.
- **Compliance:** refresh-job test with `videos.list` stubbed asserts no `search.list` call and 50-id batching; `/code-review` flags any new YouTube endpoint.
