"""Run with `python -m feeder [--incremental | --full]`."""
import os
import sys

from feeder.run import main

sys.exit(main(os.environ, sys.argv[1:]))
