"""The Upload contract must import neither Django nor either side: the Feeder has no Django, the App must not need the Feeder."""
import ast
import unittest
from pathlib import Path

CONTRACT_DIR = Path(__file__).resolve().parents[1]
FORBIDDEN = {"django", "catalog", "config", "feeder"}


def imported_roots(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield (node.module or "").split(".")[0]


class ContractIsolationTests(unittest.TestCase):
    def test_contract_imports_nothing_from_django_or_either_side(self):
        offenders = [
            str(path.relative_to(CONTRACT_DIR))
            for path in CONTRACT_DIR.rglob("*.py")
            if "tests" not in path.parts
            and FORBIDDEN & set(imported_roots(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))))
        ]
        self.assertEqual(offenders, [])
