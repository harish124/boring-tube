"""Run with `python -m import_job [--incremental | --full]`."""
import os
import sys

from import_job.run import main

sys.exit(main(os.environ, sys.argv[1:]))
