"""Tests for configuration defaults."""

import pytest


class TestConfigDefaults:

    def test_xtts_url_default(self):
        """When no xtts_server config, XTTS_URL should default to localhost:8080."""
        from services.tts_client import XTTS_URL
        assert XTTS_URL == "http://127.0.0.1:8080"

    def test_ears_headless_default(self):
        """EARS_HEADLESS should default to False."""
        from config import EARS_HEADLESS
        assert EARS_HEADLESS is False
