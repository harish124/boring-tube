"""The App must run without the Feeder: no App module imports `feeder`."""
import ast
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
APP_DIRS = ("catalog", "config")
FEEDER = "feeder"


def imported_modules(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


class AppIsolationTests(SimpleTestCase):
    def test_no_app_module_imports_the_feeder(self):
        offenders = []
        for app_dir in APP_DIRS:
            for path in (ROOT / app_dir).rglob("*.py"):
                if "tests" in path.parts or "migrations" in path.parts:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                if any(name.split(".")[0] == FEEDER for name in imported_modules(tree)):
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])
