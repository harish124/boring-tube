import importlib.util
import unittest

from django.test import SimpleTestCase

from catalog.models import ParkedVideo

FEEDER_PRESENT = importlib.util.find_spec("feeder") is not None


@unittest.skipUnless(FEEDER_PRESENT, "the App tests must pass with feeder/ absent")
class ErrorCodeMatchTests(SimpleTestCase):
    def test_feeder_error_codes_match_the_app_error_codes(self):
        from feeder.importer import ErrorCode

        self.assertEqual({code.value for code in ErrorCode}, {code.value for code in ParkedVideo.ErrorCode})
