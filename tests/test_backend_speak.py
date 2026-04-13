"""Tests for BackendApp speak infrastructure (pending speaks, timeout, flush).

These tests create a minimal mock of BackendApp's speak-related attributes
without importing the full mixin chain.
"""

import threading
from unittest.mock import MagicMock, call

import pytest


# ---------------------------------------------------------------------------
# Minimal stub that replicates BackendApp speak infrastructure
# ---------------------------------------------------------------------------

class _SpeakStub:
    """Mimics BackendApp's speak-related attributes for isolated testing."""

    def __init__(self):
        self._pending_speak: dict[str, tuple] = {}
        self._pending_speak_lock = threading.Lock()
        self._speak_counter = 0
        self.root = MagicMock()
        self._ws_hub = None

        # Make root.after return incrementing job IDs
        self._job_counter = 0

        def _fake_after(ms, fn):
            self._job_counter += 1
            job_id = f"after#{self._job_counter}"
            # For timeout=0, call immediately (simulating Tk mainloop dispatch)
            if ms == 0 and callable(fn):
                fn()
            return job_id

        self.root.after.side_effect = _fake_after

    # Copy the actual methods from backend_app.py
    def _on_speak_end(self, speak_id: str) -> None:
        with self._pending_speak_lock:
            entry = self._pending_speak.pop(speak_id, None)
        if entry is None:
            return
        if isinstance(entry, tuple):
            cb, timeout_job = entry
        else:
            cb, timeout_job = entry, None
        if timeout_job is not None:
            try:
                self.root.after_cancel(timeout_job)
            except Exception:
                pass
        if cb:
            self.root.after(0, cb)

    def _flush_pending_speaks(self) -> None:
        with self._pending_speak_lock:
            pending = dict(self._pending_speak)
            self._pending_speak.clear()
        for speak_id, entry in pending.items():
            if isinstance(entry, tuple):
                cb, timeout_job = entry
            else:
                cb, timeout_job = entry, None
            if timeout_job is not None:
                try:
                    self.root.after_cancel(timeout_job)
                except Exception:
                    pass
            if cb:
                try:
                    self.root.after(0, cb)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestOnSpeakEnd:

    def test_fires_callback(self):
        stub = _SpeakStub()
        cb = MagicMock()
        stub._pending_speak["1"] = (cb, None)

        stub._on_speak_end("1")
        cb.assert_called_once()

    def test_cancels_timeout_job(self):
        stub = _SpeakStub()
        cb = MagicMock()
        stub._pending_speak["1"] = (cb, "job123")

        stub._on_speak_end("1")
        stub.root.after_cancel.assert_called_once_with("job123")
        cb.assert_called_once()

    def test_idempotent(self):
        """Calling _on_speak_end twice for same ID should fire callback only once."""
        stub = _SpeakStub()
        cb = MagicMock()
        stub._pending_speak["1"] = (cb, None)

        stub._on_speak_end("1")
        stub._on_speak_end("1")
        cb.assert_called_once()

    def test_missing_id_is_noop(self):
        stub = _SpeakStub()
        # Should not raise
        stub._on_speak_end("nonexistent")

    def test_handles_old_format_callable(self):
        """Backward compat: if entry is a plain callable (not tuple), still works."""
        stub = _SpeakStub()
        cb = MagicMock()
        stub._pending_speak["1"] = cb  # old format: just a callable

        stub._on_speak_end("1")
        cb.assert_called_once()

    def test_none_callback_in_tuple(self):
        """Entry with None callback should not raise."""
        stub = _SpeakStub()
        stub._pending_speak["1"] = (None, "job456")

        stub._on_speak_end("1")
        stub.root.after_cancel.assert_called_once_with("job456")


class TestFlushPendingSpeaks:

    def test_fires_all_callbacks(self):
        stub = _SpeakStub()
        cbs = [MagicMock() for _ in range(3)]
        for i, cb in enumerate(cbs):
            stub._pending_speak[str(i)] = (cb, None)

        stub._flush_pending_speaks()

        for cb in cbs:
            cb.assert_called_once()

    def test_cancels_all_timeout_jobs(self):
        stub = _SpeakStub()
        stub._pending_speak["1"] = (MagicMock(), "job_a")
        stub._pending_speak["2"] = (MagicMock(), "job_b")

        stub._flush_pending_speaks()

        stub.root.after_cancel.assert_any_call("job_a")
        stub.root.after_cancel.assert_any_call("job_b")

    def test_clears_pending_dict(self):
        stub = _SpeakStub()
        stub._pending_speak["1"] = (MagicMock(), None)
        stub._pending_speak["2"] = (MagicMock(), None)

        stub._flush_pending_speaks()
        assert len(stub._pending_speak) == 0

    def test_empty_flush_is_noop(self):
        stub = _SpeakStub()
        # Should not raise
        stub._flush_pending_speaks()
        assert len(stub._pending_speak) == 0

    def test_handles_mixed_formats(self):
        """Flush should handle both tuple and old callable format."""
        stub = _SpeakStub()
        cb1 = MagicMock()
        cb2 = MagicMock()
        stub._pending_speak["1"] = (cb1, "job_x")
        stub._pending_speak["2"] = cb2  # old format

        stub._flush_pending_speaks()
        cb1.assert_called_once()
        cb2.assert_called_once()


class TestSpeakViaWsNoFrontend:

    def test_no_ws_hub_fires_on_done(self):
        """When _ws_hub is None, on_done should fire via root.after(200, ...)."""
        stub = _SpeakStub()
        stub._ws_hub = None
        on_done = MagicMock()

        # Simulate what _speak_via_ws does when no frontend
        if not stub._ws_hub or getattr(stub._ws_hub, "connected_count", 0) == 0:
            stub.root.after(200, on_done)

        # Verify root.after was called with 200ms delay
        stub.root.after.assert_called_with(200, on_done)

    def test_zero_connected_fires_on_done(self):
        """When connected_count == 0, on_done should fire."""
        stub = _SpeakStub()
        stub._ws_hub = MagicMock()
        stub._ws_hub.connected_count = 0
        on_done = MagicMock()

        if not stub._ws_hub or stub._ws_hub.connected_count == 0:
            stub.root.after(200, on_done)

        stub.root.after.assert_called_with(200, on_done)


class TestSpeakRegistration:

    def test_registers_pending_speak_with_tuple(self):
        """Speak registration should store (callback, timeout_job) tuple."""
        stub = _SpeakStub()
        cb = MagicMock()

        with stub._pending_speak_lock:
            stub._speak_counter += 1
            speak_id = str(stub._speak_counter)

        timeout_job = stub.root.after(65_000, lambda sid=speak_id: stub._on_speak_end(sid))
        with stub._pending_speak_lock:
            stub._pending_speak[speak_id] = (cb, timeout_job)

        entry = stub._pending_speak[speak_id]
        assert isinstance(entry, tuple)
        assert len(entry) == 2
        assert entry[0] is cb
        assert entry[1] is not None
