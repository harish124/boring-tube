"""The Feeder's run entry: import new videos from Hacker News, add one by link (--add), or refresh every stored video (--refresh). Exit code 0 means success."""
import argparse
import logging
import os
import sys
import time
from collections.abc import Mapping, Sequence

from contract.upload import MISCELLANEOUS
from feeder import claude_cli, hacker_news, hn_state, importer, videos, youtube
from feeder.app_client import AppClient, AppError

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
    mode.add_argument("--refresh", action="store_true", help="Re-fetch every stored video from YouTube and upload the changes.")
    mode.add_argument("--add", metavar="LINK", help="Add one video from a YouTube link; needs --category.")
    parser.add_argument("--category", help="Category name for --add.")
    args = parser.parse_args(argv)
    if bool(args.add) != bool(args.category):
        parser.error("--add and --category go together")
    return args


def fetch_stories(args: argparse.Namespace) -> tuple[list[tuple[str, int, str]], list[str]]:
    if args.full:
        return hacker_news.fetch_all_stories()
    last_run = hn_state.read_last_run() if args.incremental else None
    return hacker_news.fetch_stories(None if last_run is None else last_run - hn_state.OVERLAP_SECONDS)


def run_import(client: AppClient, args: argparse.Namespace) -> None:
    """Raises AppError, HackerNewsError or a Claude error to stop the run; the checkpoint moves only on success."""
    started = int(time.time())
    categories, known_ids = client.fetch_categories(), client.fetch_known_ids()
    print(f"App has {len(categories)} categories and {len(known_ids)} known ids.")
    if MISCELLANEOUS not in categories:
        raise AppError(f"the App has no {MISCELLANEOUS} Category; restore it before importing")
    stories, failed_pages = fetch_stories(args)
    posts = importer.select_top_posts(stories)
    ids = importer.fresh_ids(posts, set(known_ids))
    failed = importer.import_all(client, ids, posts, categories)
    print(f"Found {len(posts)} videos, {len(ids)} new.")
    if failed or failed_pages:
        raise AppError(f"failed hacker news pages {failed_pages}, import batches {failed}")
    if not args.full:  # a full run is not an incremental checkpoint
        hn_state.write_last_run(started)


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
    except (AppError, hacker_news.HackerNewsError, youtube.YouTubeError, claude_cli.CliError, hn_state.SkipCountsError) as exc:
        log.error("feeder stopped: %s", exc)
        print(f"Feeder stopped: {exc}", file=sys.stderr)
        return EXIT_FAILED
    return EXIT_OK
