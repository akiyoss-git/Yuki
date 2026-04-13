"""Tests for server/app.py -- WSConnectionManager."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from server.app import WSConnectionManager


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_ws() -> AsyncMock:
    """Create a mock WebSocket that supports accept/send/receive."""
    ws = AsyncMock()
    ws.accept = AsyncMock()
    ws.send_text = AsyncMock()
    ws.send_bytes = AsyncMock()
    return ws


def _run(coro):
    """Run an async coroutine in a fresh event loop."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestWSConnectionManager:

    def test_connected_count_zero_initially(self):
        mgr = WSConnectionManager()
        assert mgr.connected_count == 0

    def test_connected_count_after_connect(self):
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)
            assert mgr.connected_count == 1
        _run(_test())

    def test_connected_count_after_disconnect(self):
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)
            await mgr.disconnect(ws)
            assert mgr.connected_count == 0
        _run(_test())

    def test_on_all_disconnected_fires_when_last_leaves(self):
        async def _test():
            mgr = WSConnectionManager()
            callback = MagicMock()
            mgr._on_all_disconnected = callback

            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            # First disconnect -- still 1 connected
            await mgr.disconnect(ws1)
            callback.assert_not_called()

            # Second disconnect -- now 0
            await mgr.disconnect(ws2)
            callback.assert_called_once()
        _run(_test())

    def test_on_all_disconnected_not_called_when_not_set(self):
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)
            # Should not raise even with no callback set
            await mgr.disconnect(ws)
            assert mgr.connected_count == 0
        _run(_test())

    def test_broadcast_binary_sync_uses_run_coroutine_threadsafe(self):
        mgr = WSConnectionManager()
        loop = MagicMock()
        loop.is_running.return_value = True
        mgr.set_loop(loop)

        with patch("asyncio.run_coroutine_threadsafe") as mock_rct:
            mgr.broadcast_binary_sync(b"\x00\x01\x02")
            mock_rct.assert_called_once()

    def test_broadcast_sync_no_loop_is_noop(self):
        mgr = WSConnectionManager()
        # _loop is None by default; should not raise
        mgr.broadcast_sync({"type": "test"})

    def test_broadcast_sends_to_all(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            await mgr.broadcast({"type": "ping"})
            ws1.send_text.assert_called_once()
            ws2.send_text.assert_called_once()
        _run(_test())
