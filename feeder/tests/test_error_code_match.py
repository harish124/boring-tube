"""The Feeder's ErrorCode must equal the App's ParkedVideo.ErrorCode. Read from source: the Feeder has no Django."""
import ast
import unittest
from pathlib import Path

from feeder.importer import ErrorCode

APP_MODELS = Path(__file__).resolve().parents[2] / "catalog" / "models.py"
APP_ENUM = "ErrorCode"


def app_error_codes():
    tree = ast.parse(APP_MODELS.read_text(encoding="utf-8"), filename=str(APP_MODELS))
    enum = next(node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == APP_ENUM)
    return {node.value.value for node in enum.body if isinstance(node, ast.Assign)}


class ErrorCodeMatchTests(unittest.TestCase):
    def test_feeder_error_codes_match_the_app_error_codes(self):
        self.assertEqual({code.value for code in ErrorCode}, app_error_codes())
