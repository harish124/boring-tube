"""The Import job's run entry: read config, fetch what the App already holds. Exit code 0 means success."""
import logging
import os
import sys
from collections.abc import Mapping

from import_job.app_client import AppClient, AppError

log = logging.getLogger(__name__)

APP_URL_ENV = "IMPORT_APP_URL"
TOKEN_ENV = "IMPORT_TOKEN"
EXIT_OK = 0
EXIT_FAILED = 1


def main(environ: Mapping[str, str] = os.environ) -> int:
    try:
        missing = [name for name in (APP_URL_ENV, TOKEN_ENV) if not environ.get(name)]
        if missing:
            raise AppError(f"set {' and '.join(missing)} before running the Import job")
        client = AppClient(environ[APP_URL_ENV], environ[TOKEN_ENV])
        categories, known_ids = client.fetch_categories(), client.fetch_known_ids()
    except AppError as exc:
        log.error("import job stopped: %s", exc)
        print(f"Import job stopped: {exc}", file=sys.stderr)
        return EXIT_FAILED
    print(f"App has {len(categories)} categories and {len(known_ids)} known ids.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
