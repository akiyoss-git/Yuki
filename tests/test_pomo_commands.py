from unittest.mock import MagicMock

from mods import commands


def test_commands_dispatch_to_timer_on_scheduler():
    api = MagicMock()
    app = api._app
    app.root.after.side_effect = lambda delay, callback: callback()
    api.is_pomo_running = False
    assert commands._pomo_start(api)
    app._start_pomo.assert_called_once_with()
    api.is_pomo_running = app._pomo_running = True
    app._pomo_remaining = 0
    commands._pomo_pause(api)
    app._pomo_pause_toggle.assert_not_called()
    app._pomo_remaining = 60
    commands._pomo_pause(api)
    app._pomo_pause_toggle.assert_called_once_with()
    assert commands._pomo_stop(api)
    app._pomo_stop.assert_called_once_with()
