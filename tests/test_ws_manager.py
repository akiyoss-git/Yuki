"""Tests for server/app.py -- WSConnectionManager."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

WSConnectionManager = pytest.importorskip("server.app", reason="Legacy WS backend").WSConnectionManager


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


# ---------------------------------------------------------------------------
# Summon / presence tests
# ---------------------------------------------------------------------------

class TestSummon:

    def test_first_client_becomes_active(self):
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)
            assert mgr._active_ws is ws
        _run(_test())

    def test_second_client_does_not_steal_active(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)
            assert mgr._active_ws is ws1
        _run(_test())

    def test_summon_changes_active_ws(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)
            await mgr.summon(ws2)
            assert mgr._active_ws is ws2
        _run(_test())

    def test_summon_sends_dismissed_to_others(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            ws1.send_text.reset_mock()
            ws2.send_text.reset_mock()

            await mgr.summon(ws2)

            # ws1 должен получить dismissed
            calls_ws1 = [c.args[0] for c in ws1.send_text.call_args_list]
            assert any('"dismissed"' in m for m in calls_ws1)

        _run(_test())

    def test_summon_sends_summoned_to_caller(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            ws2.send_text.reset_mock()
            await mgr.summon(ws2)

            calls_ws2 = [c.args[0] for c in ws2.send_text.call_args_list]
            assert any('"summoned"' in m for m in calls_ws2)

        _run(_test())

    def test_summon_does_not_dismiss_caller(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            ws2.send_text.reset_mock()
            await mgr.summon(ws2)

            calls_ws2 = [c.args[0] for c in ws2.send_text.call_args_list]
            assert not any('"dismissed"' in m for m in calls_ws2)

        _run(_test())

    def test_active_disconnect_promotes_next(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)
            assert mgr._active_ws is ws1

            await mgr.disconnect(ws1)
            assert mgr._active_ws is ws2
        _run(_test())

    def test_non_active_disconnect_keeps_active(self):
        async def _test():
            mgr = WSConnectionManager()
            ws1 = _make_mock_ws()
            ws2 = _make_mock_ws()
            await mgr.connect(ws1)
            await mgr.connect(ws2)

            await mgr.disconnect(ws2)  # ws2 не активный
            assert mgr._active_ws is ws1
        _run(_test())

    def test_last_client_disconnect_clears_active(self):
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)
            await mgr.disconnect(ws)
            assert mgr._active_ws is None
        _run(_test())

    def test_summon_solo_client_is_noop(self):
        """Единственный клиент зовёт себя — dismissed никому не шлётся."""
        async def _test():
            mgr = WSConnectionManager()
            ws = _make_mock_ws()
            await mgr.connect(ws)

            ws.send_text.reset_mock()
            await mgr.summon(ws)

            calls = [c.args[0] for c in ws.send_text.call_args_list]
            assert not any('"dismissed"' in m for m in calls)
            assert any('"summoned"' in m for m in calls)
        _run(_test())
