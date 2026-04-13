"""Tests for services/tts_client.py -- circuit breaker and speak_stream_ws."""

import threading
import time
from unittest.mock import MagicMock, patch, PropertyMock

import pytest


# ---------------------------------------------------------------------------
# Import the module under test (conftest.py stubs config + core.log)
# ---------------------------------------------------------------------------
from services import tts_client
from services.tts_client import (
    _TTSCircuitBreaker,
    get_circuit_breaker,
    is_available,
    speak_stream_ws,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wait_thread(timeout: float = 2.0) -> None:
    """Wait for daemon threads spawned by speak_stream_ws to finish."""
    time.sleep(0.05)
    for t in threading.enumerate():
        if t.daemon and t.name.startswith("Thread"):
            t.join(timeout=timeout)


class FakeResponse:
    """Minimal mock for requests.Response with iter_content."""

    def __init__(self, ok: bool = True, status_code: int = 200,
                 chunks: list[bytes] | None = None, text: str = ""):
        self.ok = ok
        self.status_code = status_code
        self.text = text
        self._chunks = chunks or []

    def iter_content(self, chunk_size: int = 8192):
        yield from self._chunks


# ---------------------------------------------------------------------------
# Circuit Breaker unit tests
# ---------------------------------------------------------------------------

class TestTTSCircuitBreaker:

    def test_starts_closed(self):
        cb = _TTSCircuitBreaker(threshold=3, recovery_sec=10)
        assert cb.is_open() is False

    def test_opens_after_threshold(self):
        cb = _TTSCircuitBreaker(threshold=3, recovery_sec=60)
        cb.record_failure()
        cb.record_failure()
        assert cb.is_open() is False
        cb.record_failure()
        assert cb.is_open() is True

    def test_skips_request_when_open(self):
        cb = _TTSCircuitBreaker(threshold=2, recovery_sec=60)
        cb.record_failure()
        cb.record_failure()
        assert cb.is_open() is True

    def test_recovers_after_timeout(self):
        cb = _TTSCircuitBreaker(threshold=2, recovery_sec=0.1)
        cb.record_failure()
        cb.record_failure()
        assert cb.is_open() is True
        time.sleep(0.15)
        assert cb.is_open() is False

    def test_resets_on_success(self):
        cb = _TTSCircuitBreaker(threshold=3, recovery_sec=60)
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        # Failures reset to 0, so even one more failure shouldn't open it
        cb.record_failure()
        assert cb.is_open() is False

    def test_get_circuit_breaker_returns_module_instance(self):
        cb = get_circuit_breaker()
        assert isinstance(cb, _TTSCircuitBreaker)


# ---------------------------------------------------------------------------
# speak_stream_ws tests
# ---------------------------------------------------------------------------

class TestSpeakStreamWS:

    def setup_method(self):
        """Reset the module-level circuit breaker before each test."""
        cb = get_circuit_breaker()
        cb.record_success()  # resets failures to 0

    @patch("services.tts_client.requests", create=True)
    def test_success_calls_on_chunk_and_on_done(self, mock_requests_mod):
        """Successful stream: on_chunk fires per chunk, on_done fires once."""
        chunks = [b"\x00" * 100, b"\x01" * 200]
        mock_requests_mod.post.return_value = FakeResponse(ok=True, chunks=chunks)

        on_chunk = MagicMock()
        on_done = MagicMock()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello", on_chunk=on_chunk, on_done=on_done)
            _wait_thread()

        assert on_chunk.call_count == 2
        on_done.assert_called_once()

    @patch("services.tts_client.requests", create=True)
    def test_success_records_cb_success(self, mock_requests_mod):
        mock_requests_mod.post.return_value = FakeResponse(ok=True, chunks=[b"\x00"])
        cb = get_circuit_breaker()
        # Introduce 1 failure, then a success should reset
        cb.record_failure()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello")
            _wait_thread()

        assert cb.is_open() is False
        assert cb._failures == 0

    @patch("services.tts_client._speak_pyttsx3")
    @patch("services.tts_client.requests", create=True)
    def test_server_down_fires_on_done(self, mock_requests_mod, mock_pyttsx3):
        """ConnectionError: fallback на pyttsx3, on_done fires via pyttsx3."""
        mock_requests_mod.post.side_effect = ConnectionError("refused")
        # _speak_pyttsx3 calls on_done itself — simulate that
        mock_pyttsx3.side_effect = lambda text, on_done=None: on_done() if on_done else None

        on_done = MagicMock()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello", on_done=on_done)
            _wait_thread()

        mock_pyttsx3.assert_called_once()
        on_done.assert_called_once()

    @patch("services.tts_client.requests", create=True)
    def test_server_down_records_failure(self, mock_requests_mod):
        mock_requests_mod.post.side_effect = ConnectionError("refused")
        cb = get_circuit_breaker()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello")
            _wait_thread()

        assert cb._failures >= 1

    @patch("services.tts_client._speak_pyttsx3")
    @patch("services.tts_client.requests", create=True)
    def test_bad_status_fires_on_done(self, mock_requests_mod, mock_pyttsx3):
        """HTTP 503: fallback на pyttsx3, on_done fires via pyttsx3."""
        mock_requests_mod.post.return_value = FakeResponse(
            ok=False, status_code=503, text="Service Unavailable"
        )
        mock_pyttsx3.side_effect = lambda text, on_done=None: on_done() if on_done else None

        on_done = MagicMock()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello", on_done=on_done)
            _wait_thread()

        mock_pyttsx3.assert_called_once()
        on_done.assert_called_once()

    @patch("services.tts_client.requests", create=True)
    def test_bad_status_records_failure(self, mock_requests_mod):
        mock_requests_mod.post.return_value = FakeResponse(
            ok=False, status_code=503, text="err"
        )
        cb = get_circuit_breaker()

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello")
            _wait_thread()

        assert cb._failures >= 1

    @patch("services.tts_client._speak_pyttsx3")
    @patch("services.tts_client.requests", create=True)
    def test_circuit_breaker_skips_request_when_open(self, mock_requests_mod, mock_pyttsx3):
        """When CB is open, requests.post must NOT be called; pyttsx3 used instead."""
        cb = get_circuit_breaker()
        for _ in range(5):
            cb.record_failure()
        assert cb.is_open() is True

        on_done = MagicMock()
        mock_pyttsx3.side_effect = lambda text, on_done=None: on_done() if on_done else None

        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("hello", on_done=on_done)
            _wait_thread()

        mock_requests_mod.post.assert_not_called()
        mock_pyttsx3.assert_called_once()
        on_done.assert_called_once()

    @patch("services.tts_client._speak_pyttsx3")
    @patch("services.tts_client.requests", create=True)
    def test_pyttsx3_fallback_receives_original_text(self, mock_requests_mod, mock_pyttsx3):
        """Fallback должен получить тот же текст что был передан в speak_stream_ws."""
        mock_requests_mod.post.side_effect = ConnectionError("refused")
        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            speak_stream_ws("привет юки", on_done=MagicMock())
            _wait_thread()
        args, _ = mock_pyttsx3.call_args
        assert args[0] == "привет юки"


# ---------------------------------------------------------------------------
# is_available tests
# ---------------------------------------------------------------------------

class TestIsAvailable:

    @patch("services.tts_client.requests", create=True)
    def test_returns_false_on_connection_error(self, mock_requests_mod):
        mock_requests_mod.get.side_effect = ConnectionError("refused")
        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            assert is_available() is False

    @patch("services.tts_client.requests", create=True)
    def test_returns_true_on_healthy(self, mock_requests_mod):
        resp = MagicMock()
        resp.ok = True
        resp.json.return_value = {"status": "ok"}
        mock_requests_mod.get.return_value = resp
        with patch.dict("sys.modules", {"requests": mock_requests_mod}):
            assert is_available() is True
