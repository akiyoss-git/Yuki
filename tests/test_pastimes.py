from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from client.pastimes import Pastimes, choose, context
from services import preferences


def fixture_app():
    backend = SimpleNamespace(_sleeping=False, _away=False, _pomo_running=False, _pomo_paused=False,
                              _pomo_phase="work", _current_music_track="", _dialogue_active=False,
                              _llm_busy=False, _pending_speak={}, _poke_level=0, _quiet_until=0,
                              pastimes_off=False, last_expression=("happy", 0))
    return SimpleNamespace(_backend_app=backend, root=MagicMock(), canvas=MagicMock(), win_w=307,
                           _dialogue_active=False, _ptt_recording=False, _current_speak_id=None,
                           _drag_offset=None, _is_active_renderer=True, _stretching=False,
                           _current_emotion="neutral", _current_shy="not shy", _current_hands=(),
                           _crossfade=MagicMock(), bubble=SimpleNamespace(_items=[]))


def test_night_and_mood():
    rng = MagicMock()
    rng.choice.side_effect = lambda pool: pool[0]
    assert choose(2, "happy", rng=rng) == "nap"
    assert choose(14, "sad", rng=rng) == "tea"
    assert choose(14, "sad", "tea", rng) != "tea"
    assert choose(14, "happy", rng=rng) == "book"


def test_priority():
    b = fixture_app()._backend_app
    b._current_music_track = "Demo"
    assert context(b) == "music"
    b._pomo_running = True
    assert context(b) == "focus"
    b._pomo_phase = "break"
    assert context(b) == "tea"
    b._sleeping = True
    assert context(b) == "nap"


@pytest.mark.parametrize("flag", ["_ptt_recording", "_dialogue_active", "_current_speak_id", "_drag_offset"])
def test_interruption_restores_original_pose(flag):
    app = fixture_app()
    life = Pastimes(app, 130)
    app._backend_app._current_music_track = "Demo"
    life.update(life.resume_at + 1)
    assert life.mode == "music"
    setattr(app, flag, True)
    life.update(life.resume_at + 2)
    assert not life.mode and not life.props.job
    app._crossfade.assert_called_with("neutral", "not shy", ())


def test_quiet_and_preview(tmp_path):
    app = fixture_app()
    b = app._backend_app
    life = Pastimes(app, 130)
    b._quiet_until = life.idle_at + 600
    life.update(life.idle_at + 1)
    assert life.mode is None
    b.pastimes_off = True
    life.preview("nap")
    assert life.mode == "nap" and not b._sleeping
    life.update(life.deadline + 1)
    assert life.mode is None
    path = tmp_path / "prefs.json"
    assert preferences.save(path, True, False, pastimes_off=True)
    assert preferences.load(path)["pastimes_off"]


def test_music_ends_and_no_duplicate_timer():
    app = fixture_app()
    life = Pastimes(app, 130)
    life.start()
    life.start()
    app.root.after.assert_called_once()
    app._backend_app._current_music_track = "Demo"
    life.update(life.resume_at + 1)
    assert life.mode == "music"
    app._backend_app._current_music_track = ""
    life.update(life.resume_at + 2)
    assert not life.mode
    life.close()
    assert life.job is None


def test_wish_tracks_distinct_expressions_and_fades():
    life = Pastimes(fixture_app(), 130)
    now = life.resume_at
    life.backend.last_expression = ("happy", now)
    assert life.plan(now, 14) == "happy"
    wish = life.wish
    life.plan(now+1, 14)
    assert life.wish == wish and 0 < life.warmth < .45
    life.backend.last_expression = ("happy", now+2)
    life.plan(now+2, 14)
    assert life.warmth > .8
    assert life.plan(now+1500, 14) == "neutral"
    assert life.plan(now+1501, 23) == "sleepy"


def test_autonomous_activity_uses_announced_wish():
    life = Pastimes(fixture_app(), 130)
    assert life.wish_label()
    wish = life.wish
    life.update(life.idle_at + 1)
    assert life.mode == wish


def test_tea_trip_keeps_cup_and_sprite_together_and_restores_position(monkeypatch):
    monkeypatch.setattr("PIL.ImageTk.PhotoImage", MagicMock())
    from ui.rig import Motion
    app = fixture_app()
    app._sprite_item = 33
    props = Pastimes(app, 130).props
    props.animator = SimpleNamespace(owner=app)
    props.mode = "tea"
    motion = Motion(1)
    for i in range(60):
        props.draw_live(i/30, motion.sample(i/30, "tea"), 0)
    assert props.travel < -287
    app.canvas.create_image.assert_not_called()
    props.draw_live(2.9, motion.sample(2.9, "tea"), 0)
    assert -287 < props.travel < 0
    app.canvas.create_image.assert_called()
    app.canvas.move.assert_called_with(props.tag, props.travel, 0)
    props.stop()
    assert props.travel == 0
    assert sum(c.args[1] for c in app.canvas.move.call_args_list if c.args[0] == 33) == 0
    for i in range(90, 185):
        pose = motion.sample(i/30, "tea")
    assert pose.lift > .98 and pose.lids > .98


def test_tea_grip_uses_gesture_frames_throughout_lift():
    import numpy as np
    from ui.tea import tea_layer, _fallback

    arms = _fallback()
    for step in range(61):
        layer = np.asarray(tea_layer(step, arms))
        rim = 74-step
        assert layer[rim, 115, 3] == 255
        # Both sets of fingers overlap the glazed sides at every height.
        for x in (85, 130):
            grip = layer[rim+6:rim+46, x:x+15].astype(int)
            skin = (grip[:,:,0]-grip[:,:,2] > 25) & (grip[:,:,3] > 180)
            assert skin.sum() > 90
        assert not layer[:,[0,-1],3].any()
