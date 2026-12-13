"""The App must run without the Feeder: no App module imports `feeder`, statically or by name."""
import ast
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]
APP_DIRS = ("catalog", "config")
APP_FILES = ("manage.py",)
FEEDER = "feeder"


def names_feeder(tree):
    """True for `import feeder...`, `from feeder... import`, and any "feeder..." string (import_module, __import__)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(alias.name.split(".")[0] == FEEDER for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == FEEDER:
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.split(".")[0] == FEEDER:
            return True
    return False


def app_sources():
    for app_dir in APP_DIRS:
        for path in (ROOT / app_dir).rglob("*.py"):
            if "tests" not in path.parts and "migrations" not in path.parts:
                yield path
    yield from (ROOT / name for name in APP_FILES)


class AppIsolationTests(SimpleTestCase):
    def test_no_app_module_imports_the_feeder(self):
        offenders = [
            str(path.relative_to(ROOT))
            for path in app_sources()
            if names_feeder(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)))
        ]
        self.assertEqual(offenders, [])
