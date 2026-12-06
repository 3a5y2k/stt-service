import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'service'))
from api_auth import authorized


class ApiAuthTest(unittest.TestCase):
    def test_auth_is_optional_for_local_development(self):
        with patch.dict(os.environ, {'STT_API_TOKEN': ''}):
            self.assertTrue(authorized(None))

    def test_requires_exact_bearer_token_when_configured(self):
        with patch.dict(os.environ, {'STT_API_TOKEN': 'secret'}):
            self.assertTrue(authorized('Bearer secret'))
            self.assertFalse(authorized('Bearer wrong'))
            self.assertFalse(authorized(None))
