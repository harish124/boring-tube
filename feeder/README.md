# Feeder

The Feeder is the program on the owner's Mac that finds YouTube videos on Hacker News, labels them and sends them to the hosted App. It owns every YouTube and Claude call; the App only stores and shows (decision on issue #38).

## Contents

- [How it works](#how-it-works)
- [Setup](#setup)
- [Commands](#commands)
- [Rules it follows](#rules-it-follows)
- [Files](#files)
- [Test](#test)

## How it works

Diagram: [feeder-flow.excalidraw](feeder-flow.excalidraw) (open in the Excalidraw app). The whole system is in [../docs/architecture.excalidraw](../docs/architecture.excalidraw).

1. Read Hacker News stories that link to YouTube (Algolia search, no key).
2. Ask the App which video ids it already knows and drop them.
3. Ask the local Claude CLI to name one Category per new video from its Hacker News title alone, 50 titles per call (ADR-0003). Each answer is saved at once in `hn_labels.json`, so a video is labelled only once.
4. Check the labelled videos on YouTube (`videos.list`, 50 ids per call, never `search.list`).
5. Upload the rows to the App, at most 50 per call, with a bearer Import token.

## Setup

Plain Python 3, no Django, no packages to install. The Claude CLI must be installed and logged in.

| Env var | Needed | Meaning |
|---|---|---|
| `IMPORT_APP_URL` | yes | Base URL of the App. Must be `https`, except `http://localhost` for tests |
| `IMPORT_TOKEN` | yes | Import token from the App's admin: Import tokens, Add. Shown once, valid one day |
| `YOUTUBE_API_KEY` | yes | Google Cloud API key; the App holds none |
| `LABEL_CLI` | no | Claude binary, default `claude` |
| `LABEL_MODEL` | no | Passed as `--model`; unset uses the CLI default |
| `HN_IMPORT_STATE_FILE` | no | Where the last-run time is kept, default `hn_last_run` |

## Commands

Run from the repo root. Pick one mode per run.

```bash
python -m feeder --incremental                              # stories since the last successful run
python -m feeder --saved                                    # redo from the stories saved by earlier runs, no Hacker News call
python -m feeder --label                                    # only label the saved stories (no YouTube key, no upload)
python -m feeder --full                                     # all Hacker News history, in time slices
python -m feeder --add "https://youtu.be/<id>" --category Music   # one video by link
python -m feeder --refresh                                  # views, likes, details; marks dead videos unavailable
```

| Command | What | Notes |
|---|---|---|
| `--incremental` | New stories only | Moves the last-run time only after every upload succeeds |
| `--full` | Whole history | Never moves the last-run time |
| `--label` | Names a Category for every saved story that has none | Needs no YouTube key; sends no videos; never moves the last-run time |
| `--saved` | Stories saved by earlier runs | Asks Hacker News for nothing; never moves the last-run time |
| `--add LINK --category NAME` | Adds one video | Needs both flags. The Category must exist; a link already stored is refused. Replaces the admin add form |
| `--refresh` | Updates every stored video | Run at least every 30 days (YouTube's limit on keeping stored data). Never changes `hidden` |

Exit code 0 means success; 1 means it stopped, with the reason on stderr. A bad or expired token, a failed upload or a missing `YOUTUBE_API_KEY` all stop the run. Videos already uploaded are updated in place on a re-run, never duplicated.

## Rules it follows

- Claude names each Category freely, and is shown the names already in use (80 most used) so it reuses one when the topic fits; the App creates a new one on first use. A video that fits no topic goes to Miscellaneous.
- A failed Claude call is retried 3 times (2s, 4s, 8s waits). A usage-limit error stops the run.
- A video that Claude skips 3 times, or that YouTube rejects, is parked and never sent again. Deleting the parked row in admin un-parks it.
- Videos under 1 minute, or private, deleted or not embeddable, are parked, not stored.

## Files

| File | Job |
|---|---|
| `run.py` | Argument parsing and the four modes |
| `app_client.py` | HTTPS calls to the App; refuses redirects and non-https |
| `hacker_news.py` | Story fetch |
| `run_history.py` | Last-run time and per-video skip counts |
| `saved_stories.py` | Every story fetched, kept in `hn_stories.json` beside the last-run file; `--saved` reads it |
| `youtube.py` | `videos.list` client |
| `labelling.py`, `claude_cli.py` | Category naming through the Claude CLI |
| `saved_labels.py` | Every label given, kept in `hn_labels.json` beside the last-run file |
| `batches.py` | The one batch policy: stop the run, retry the batch next run, or let the error out |
| `uploader.py` | Check, label and upload new videos in batches |
| `videos.py` | `--add` and `--refresh` |

## Test

```bash
python3 -m unittest discover -s feeder/tests -t .
```

The network and the Claude CLI are stubbed, so no key or login is needed.
