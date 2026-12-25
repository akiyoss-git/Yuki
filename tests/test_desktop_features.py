import asyncio
import base64
import io
import sys
from unittest.mock import AsyncMock, MagicMock

from PIL import Image

from services import music, preferences
from services.radio import Radio
from ui.vision import encode_crop, selection_box


def test_radio_requires_opt_in_and_track_change():
    radio = Radio()
    radio.observe(("Группа", "Один"), 1)
    assert radio.announce(0) is None
    radio.enabled = True
    assert "Один" in radio.announce(0)[0]
    assert radio.announce(1000) is None
    radio.observe(("Группа", "Два"), 1)
    assert radio.announce(479) is None
    assert radio.announce(480)[1] == "excited"


def test_radio_manual_and_memory():
    radio = Radio()
    assert radio.announce(0, manual=True) is None
    radio.observe(("Автор", "Песня"), 21)
    assert "10 мин" in radio.announce(1, manual=True)[0]
    assert not radio.enabled
    radio.enabled = True
    radio.observe(("", "Знакомая"), 20)
    assert radio.announce(500)[1] == "smug"


def test_preferences(tmp_path):
    path = tmp_path / "folder" / ".desktop.json"
    assert not any(preferences.load(path).values())
    assert preferences.save(path, True, False)
    assert preferences.load(path) == {"radio": True, "auto_vision": False, "muted": False}
    for contents in ("{", "[]", '{"auto_vision":"false"}'):
        path.write_text(contents)
        assert not any(preferences.load(path).values())


def test_crop_reversed_outside_and_tiny():
    assert selection_box((60, 30), (-3, 10), (50, 50), (100, 100)) == (0, 20, 100, 60)
    assert selection_box((4, 4), (5, 6), (50, 50), (100, 100)) is None


def test_only_selected_pixels_encoded():
    image = Image.new("RGB", (200, 200), "red")
    box = (30, 60, 120, 100)
    image.paste("white", box)
    encoded = encode_crop(image, box)
    decoded = Image.open(io.BytesIO(base64.b64decode(encoded)))
    assert decoded.size == (90, 40)
    assert decoded.convert("L").getextrema() == (255, 255)


def test_paused_priority_session_does_not_hide_playing_track(monkeypatch):
    control = MagicMock()
    monkeypatch.setitem(sys.modules, "winrt.windows.media.control", control)
    manager = control.GlobalSystemMediaTransportControlsSessionManager
    state = control.GlobalSystemMediaTransportControlsSessionPlaybackStatus
    state.PLAYING = 4
    paused, playing = MagicMock(), MagicMock()
    paused.source_app_user_model_id = "Yandex"
    playing.source_app_user_model_id = "player"
    paused.get_playback_info.return_value.playback_status = 5
    playing.get_playback_info.return_value.playback_status = 4
    playing.try_get_media_properties_async = AsyncMock(return_value=MagicMock(artist="A", title="B"))
    manager.request_async = AsyncMock(return_value=MagicMock())
    manager.request_async.return_value.get_sessions.return_value = [paused, playing]
    assert asyncio.run(music._fetch()) == ("A", "B")
    playing.get_playback_info.return_value.playback_status = 5
    assert asyncio.run(music._fetch()) is None


def test_audio_split_bytes_fifo_gain_and_end(monkeypatch):
    import numpy as np
    from client.audio_player import AudioPlayer

    device = MagicMock()
    monkeypatch.setitem(sys.modules, "sounddevice", device)
    player = AudioPlayer()
    player.start()
    render = device.OutputStream.call_args.kwargs["callback"]
    signal = np.array([-.8, -.1, 0, .1, .8, .03, -.03], dtype="<f4")
    raw = signal.tobytes()
    for part in (raw[:3], raw[3:17], raw[17:19], raw[19:]):
        player.push(part)
    assert not player.drained
    output = np.empty((10, 1), dtype=np.float32)
    render(output[:3], 3, None, None)
    assert not player.drained
    render(output[3:], 7, None, None)
    assert player.drained
    np.testing.assert_allclose(output[:7, 0], np.clip(signal * 5, -1, 1))
    assert not output[7:].any()
    player.stop()
    device.OutputStream.return_value.close.assert_called_once()


def test_audio_restart_discards_old_bytes(monkeypatch):
    import numpy as np
    from client.audio_player import AudioPlayer

    device = MagicMock()
    monkeypatch.setitem(sys.modules, "sounddevice", device)
    player = AudioPlayer()
    player.start()
    player.push(bytes(7))
    player.start()
    player.push(np.array([.1], dtype="<f4").tobytes())
    output = np.empty((1, 1), dtype=np.float32)
    device.OutputStream.call_args.kwargs["callback"](output, 1, None, None)
    assert output[0, 0] == .5
    player.stop()


def test_overlay_work_area_and_monitor_change():
    from client.placement import place
    area = (-1920, -180, 0, 860)
    assert place(None, (320, 450), area) == (-330, 410)
    assert place((-2200, 900), (320, 450), area) == (-1920, 410)
    assert place((-850, 80), (320, 450), area) == (-850, 80)
    assert place((-850, 80), (320, 450), (0, 0, 1920, 1040)) == (0, 80)


def test_overlay_settings(tmp_path):
    path = tmp_path / "prefs.json"
    assert preferences.save(path, True, False, True, (-500, 60))
    prefs = preferences.load(path)
    assert prefs["muted"] and prefs["position"] == (-500, 60)
    for invalid in ("[true, false]", "[1]", "[1000000, 0]", "null"):
        path.write_text('{"position":' + invalid + '}')
        assert preferences.load(path).get("position") is None


def test_desktop_commands_are_explicit():
    from services.desktop_commands import parse

    assert parse("  ЮКИ,  что сейчас играет?! ") == "track"
    assert parse("/тихий режим") == "quiet"
    assert parse("Юки включи радио.") == "radio_on"
    assert parse("Что играет?") is None
    assert parse("Юки, включи радио завтра") is None
    assert parse("Не говори Юки, включи голос") is None
