"""The Feeder's run entry: import new videos from Hacker News, add one by link (--add), or refresh every stored video (--refresh). Exit code 0 means success."""
import argparse
import logging
import os
import sys
import time
from collections.abc import Mapping, Sequence

from feeder import claude_cli, hacker_news, run_history, saved_labels, saved_stories, uploader, videos, youtube
from feeder.app_client import AppClient, AppError
from feeder.run_history import FeederRunHistory

log = logging.getLogger(__name__)

APP_URL_ENV = "IMPORT_APP_URL"
TOKEN_ENV = "IMPORT_TOKEN"
EXIT_OK = 0
EXIT_FAILED = 1


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m feeder", description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--incremental", action="store_true", help="Only stories since the last successful run.")
    mode.add_argument("--full", action="store_true", help="Page through all Hacker News history in time slices.")
    mode.add_argument("--saved", action="store_true", help="Use the stories saved by earlier runs; asks Hacker News for nothing.")
    mode.add_argument("--label", action="store_true", help="Only label the saved stories and save the labels; no YouTube or upload.")
    mode.add_argument("--refresh", action="store_true", help="Re-fetch every stored video from YouTube and upload the changes.")
    mode.add_argument("--add", metavar="LINK", help="Add one video from a YouTube link; needs --category.")
    parser.add_argument("--category", help="Category name for --add.")
    args = parser.parse_args(argv)
    if bool(args.add) != bool(args.category):
        parser.error("--add and --category go together")
    return args


def fetch_stories(args: argparse.Namespace, history: FeederRunHistory) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Saved stories for --saved; otherwise fetched ones, saved at once so a later failure never costs a re-fetch."""
    saved_file = history.saved_file(saved_stories.SAVED_FILE)
    if args.saved or args.label:
        return saved_stories.load(saved_file), []
    stories, failed_pages = hacker_news.fetch_all_stories() if args.full else hacker_news.fetch_stories(history.since(args.incremental))
    saved_stories.save(saved_file, stories)
    return stories, failed_pages


def run_import(client: AppClient, args: argparse.Namespace) -> None:
    """Raises AppError, HackerNewsError or a Claude error to stop the run; the last-run time moves only on success."""
    started, history = int(time.time()), FeederRunHistory()
    known_ids = client.fetch_known_ids()
    print(f"App has {len(known_ids)} known ids.")
    stories, failed_pages = fetch_stories(args, history)
    if args.label:
        report_labels(client, history, stories, set(known_ids))
    else:
        import_videos(client, history, args, (stories, failed_pages), set(known_ids), started)


def import_videos(client: AppClient, history: FeederRunHistory, args: argparse.Namespace, fetched: tuple[list, list[str]],
                  known_ids: set[str], started: int) -> None:
    """Label, check and upload the new videos; the last-run time moves only when nothing failed."""
    stories, failed_pages = fetched
    report = uploader.upload_new_videos(client, history, stories, known_ids)
    print(f"Found {report.found} videos, {report.new} new.")
    if report.failed_batches or report.label_failed or failed_pages:
        raise AppError(f"failed hacker news pages {failed_pages}, import batches {report.failed_batches}, "
                       f"{report.label_failed} videos whose label call failed")
    history.commit(started, args.full or args.saved)


def report_labels(client: AppClient, history: FeederRunHistory, stories: list, known_ids: set[str]) -> None:
    """--label: label what is not yet labelled, send parked rows, and say how many labels exist; raises AppError on a failed call."""
    posts = uploader.select_top_posts(stories)
    ids = uploader.fresh_ids(posts, known_ids)
    report = uploader.label_new_videos(history, posts, ids)
    if report.parked:
        client.upload([], report.parked)
    print(f"{len(ids)} new videos, {sum(1 for one in ids if one in report.labels)} labelled, "
          f"{len(report.parked)} parked, {len(report.failed_ids)} failed.")
    if report.failed_ids:
        raise AppError(f"{len(report.failed_ids)} videos whose label call failed; run --label again")


def run_command(client: AppClient, args: argparse.Namespace) -> None:
    if args.add:
        videos.add_video(client, args.add, args.category)
    elif args.refresh:
        videos.refresh_all(client)
    else:
        run_import(client, args)


def main(environ: Mapping[str, str] = os.environ, argv: Sequence[str] = ()) -> int:
    args = parse_args(argv)
    try:
        log.debug("trying: missing = [name for name in (APP_URL_ENV, TOKEN_EN")
        missing = [name for name in (APP_URL_ENV, TOKEN_ENV) if not environ.get(name)]
        if missing:
            raise AppError(f"set {' and '.join(missing)} before running the Feeder")
        run_command(AppClient(environ[APP_URL_ENV], environ[TOKEN_ENV]), args)
    except (AppError, hacker_news.HackerNewsError, youtube.YouTubeError, claude_cli.CliError, run_history.SkipCountsError, saved_labels.SavedLabelsError) as exc:
        log.error("feeder stopped: %s", exc)
        print(f"Feeder stopped: {exc}", file=sys.stderr)
        return EXIT_FAILED
    return EXIT_OK
