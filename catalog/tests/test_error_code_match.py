from django.test import SimpleTestCase

from catalog.models import ParkedVideo
from feeder.importer import ErrorCode


class ErrorCodeMatchTests(SimpleTestCase):
    def test_feeder_error_codes_match_the_app_error_codes(self):
        self.assertEqual({code.value for code in ErrorCode}, {code.value for code in ParkedVideo.ErrorCode})
