"""Автономная проверка Tk, диалога, радио и эмоций без запросов к сервисам."""
import logging
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main  # настройка DLL
from client.frontend_app import FrontendApp
from server.backend_app import BackendApp
from config import VALID_EMOTIONS, ASSETS_DIR
from ui import sprites


def check(tmp):
    logging.getLogger("PIL").setLevel(logging.WARNING)
    from contextlib import ExitStack
    with ExitStack() as stack:
        stack.enter_context(patch("config.MEMORY_DIR", tmp))
        for target in ("obsidian", "tg_bot.start", "weather.start_polling", "music.start_polling",
                       "BackendApp._init_lightrag", "BackendApp._save_launch_date",
                       "BackendApp._check_relationship_absence", "BackendApp.ymp_init",
                       "BackendScheduler.after", "init_mod_manager", "init_plugplay",
                       "on_balance_update"):
            stack.enter_context(patch("server.backend_app." + target))
        stack.enter_context(patch("server.backend_app.load_mods", return_value=(None, None)))
        backend = BackendApp()
    assert not backend.radio.enabled and not backend.auto_vision
    backend._current_emotion = "wink"
    backend._hook_registry = MagicMock()
    backend._hook_registry.fire.return_value = []
    backend.get_frontend_capabilities = lambda: []
    backend._record_observation = MagicMock()
    backend._show_phrase = MagicMock()
    backend._build_workflow_context = lambda: dict(track_str="", window_title="", window_exe="",
                                                    window_minutes=0, text="")
    app = FrontendApp(backend_app=backend, windowed=True)
    app.root.withdraw()
    backend.root = app.root
    errors = []
    app.root.report_callback_exception = lambda typ, value, tb: errors.append(value)
    app._show_tk_menu = MagicMock()
    try:
        app._ws.start()
        app._ws.send({"type": "right_click"})
        app.root.update()
        app._show_tk_menu.assert_called_once()
        def action(name):
            app._ws.send({"type": "menu_action", "action_id": name})
            app.root.update()

        with patch.object(backend, "_schedule_phrase") as schedule, \
             patch.object(backend, "_check_proactive", return_value=MagicMock()), \
             patch.object(backend, "_show_proactive_phrase") as speak:
            backend._auto_phrase()
            speak.assert_called_once()
            schedule.assert_called_once()
        action("_radio")
        assert backend.radio.enabled
        action("_quiet")
        with patch("mixins.periodic.obsidian.record_music_tick", return_value=2):
            backend._on_music_tick(("A", "B"))
            app.root.update()
            backend._show_phrase.assert_not_called()
            action("_quiet")
            backend._on_music_tick(("C", "D"))
            app.root.update()
            backend._show_phrase.assert_called_once()
        with patch("mixins.dialogue.generate_phrase") as generate, \
             patch("mixins.dialogue.update_relationship") as relationship, \
             patch("mixins.dialogue.obsidian.get_recent_notes", return_value=""), \
             patch("mixins.dialogue.classify_intent", return_value={"intent": "chat"}):
            generate.side_effect = lambda ctx, cb, **kw: cb("Привет!", "happy", None, None)
            action("_chat")
            assert app._dialogue_active
            backend._llm_busy = True
            app._entry_var.set("Как дела?")
            app._on_dialogue_submit()
            app.root.update()
            assert app._entry_var.get() == "Как дела?" and app._dialogue_active
            backend._llm_busy = False
            app._on_dialogue_submit()
            app.root.update()
            assert not app._dialogue_active
            relationship.assert_any_call("message", "wink")
            assert generate.call_args.kwargs["chat_history"] == []
            backend._receive_voice_message("А ещё?")
            app.root.update()
            assert len(generate.call_args.kwargs["chat_history"]) == 2
            assert [m["role"] for m in backend._dialogue_history] == ["user", "assistant"] * 2
        from services import preferences
        from types import SimpleNamespace
        event = SimpleNamespace(x_root=100, y_root=100)
        app._begin_drag(event)
        app._end_drag(SimpleNamespace(x_root=300, y_root=240))
        assert preferences.load(backend._prefs_path)["position"] == backend.overlay_position
        app._reset_position()
        assert backend.overlay_position is None
        action("_voice")
        assert backend.muted and preferences.load(backend._prefs_path)["muted"]
        with patch("services.tts_client.speak_stream_ws") as tts:
            backend._speak_via_ws("Привет", "happy")
            tts.assert_not_called()
        with patch("mixins.dialogue.classify_intent") as classifier:
            backend._receive_voice_message("Юки, включи голос!")
            classifier.assert_not_called()
        assert not backend.muted

        with patch("mixins.pomo.time") as clock, patch("mixins.pomo.obsidian.save_pomo_today") as save:
            clock.monotonic.return_value = 10
            backend._sched = MagicMock()
            backend._pomo_today = 0
            backend._start_pomo(3)
            assert backend._pomo_remaining == 180
            backend._start_pomo(1)
            assert backend._pomo_remaining == 180
            clock.monotonic.return_value = 40
            backend._pomo_tick()
            assert backend._pomo_remaining == 150
            backend._desktop_command("/пауза помодоро")
            clock.monotonic.return_value = 240
            backend._desktop_command("/продолжи помодоро")
            assert backend._pomo_remaining == 150
            clock.monotonic.return_value = 390
            backend._pomo_tick()
            save.assert_called_once_with(1)
            delay, late = backend._sched.after.call_args.args
            assert delay == 5500
            backend._pomo_stop()
            backend._start_pomo(2)
            late()
            assert backend._pomo_phase == "work" and backend._pomo_remaining == 120
            backend._pomo_stop()
            app.root.update()
            assert app.canvas.itemcget(app._timer_bg, "state") == "hidden"
        from services import llm
        with ExitStack() as stack:
            stack.enter_context(patch.object(llm, "MEMORY_BACKEND", "files"))
            stack.enter_context(patch.object(llm, "_load_text", return_value=""))
            stack.enter_context(patch.object(llm, "_diary_path", return_value=None))
            stack.enter_context(patch("services.obsidian.load_relationship", return_value={}))
            stack.enter_context(patch("services.obsidian.get_trust_facts", return_value=[]))
            stack.enter_context(patch("services.obsidian.load_emotion_history", return_value=[]))
            first = llm._build_system_prompt(proactive=True, proactive_prompt="TEST_TOPIC")
            second = llm._build_system_prompt(action_mode=True)
            assert "TEST_TOPIC" in first and "TEST_TOPIC" not in second
            assert '"do"' in second and '"do"' not in first
        from ui import topics
        from datetime import datetime, timedelta
        today = datetime(2026, 12, 21, 12)
        backend.continuity.clock = lambda: today
        assert backend._desktop_command("/запомни Делаю игру про космос")
        today += timedelta(days=1)
        with patch("services.proactive._can_proactive", return_value=True), \
             patch("services.proactive._mark_proactive") as mark:
            backend._pomo_running = True
            backend._check_topics()
            mark.assert_not_called()
            backend._pomo_running = False
            backend._check_topics()
            backend._check_topics()
            mark.assert_called_once()
        app.root.update()
        assert "игру про космос" in backend.continuity.context("Готово")
        panel = topics.show(app.root, backend)
        panel.withdraw()
        app.root.update()
        panel.destroy()
        from ui import projects
        import tkinter as tk

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        def press(window, label):
            next(w for w in descendants(window)
                 if isinstance(w, tk.Button) and w["text"] == label).invoke()
            app.root.update()

        panel = topics.show(app.root, backend)
        panel.withdraw()
        press(panel, "В проекты")
        diary = next(w for w in app.root.winfo_children()
                     if isinstance(w, tk.Toplevel) and "Дневник проектов" in w.title())
        diary.withdraw()
        with patch("ui.projects.simpledialog.askstring", return_value="Сделать космодром"):
            press(diary, "Следующий шаг")
            assert backend.continuity.projects.current()["step"] == "Сделать космодром"
            press(diary, "✓ Сделано")
        assert app.canvas.find_withtag("sparkle")
        press(diary, "Фокус · 25 мин")
        project_id = backend.continuity.projects.current()["id"]
        assert backend._pomo_project == project_id
        assert backend._desktop_command("/проект Другой проект")
        with patch("mixins.pomo.time") as clock, patch("mixins.pomo.obsidian.save_pomo_today"):
            clock.monotonic.return_value = backend._pomo_deadline
            backend._pomo_tick()
            backend._pomo_stop()
        press(diary, "Обновить")
        row = next(r for r in backend.continuity.projects.rows() if r["id"] == project_id)
        assert sum(row["minutes"].values()) == 25
        assert row["log"][-1]["text"] == "Сделать космодром"
        press(diary, "Завершить проект")
        assert len(app.canvas.find_withtag("sparkle")) == 18
        assert backend.continuity.select(project_id) is None
        diary.destroy()
        from ui import journal
        assert set(journal.NAMES) == VALID_EMOTIONS
        with patch("services.obsidian.load_emotion_history", return_value=[
            {"timestamp": "2026-01-02T18:45:02", "emotion": "wink", "trigger": "Привет!"}
        ]):
            win = journal.show(app.root)
            win.withdraw()
            app.root.update()
            win.destroy()
        for emotion in VALID_EMOTIONS:
            assert (ASSETS_DIR / "build-a-girl" / "eyes" / (emotion + ".png")).is_file()
            assert sprites.compose_sprite_rgba(emotion, "not shy", app._pick_pose(emotion))
        assert app._animator and app._animator.frames > 0
        backend.beat_off = True
        from client.pastimes import LABELS
        app.bubble.hide(cancel=True)
        app._cancel_touch()
        life = app._life
        for mode in LABELS:
            life.preview(mode)
            assert life.mode == mode, mode
            assert app.canvas.find_withtag("pastime")
            for elapsed in (0.25, 0.9, 2.3):
                app.canvas.delete("pastime_motion")
                getattr(life.props, "_" + mode + "_frame")(elapsed)
                app.root.update()
                assert app.canvas.find_withtag("pastime_motion")
            app._dispatch_ws({"type": "set_emotion", "emotion": "neutral"})
            assert not app.canvas.find_withtag("pastime") and life.props.job is None
        backend._away = True
        with patch.object(backend, "_schedule_sleep_wakeup"):
            backend._enter_sleep_mode()
            app.root.update()
            assert app._sleeping and app._current_emotion == "blink"
            life.update(life.resume_at + 1)
            assert life.mode == "nap"
            backend._away = False
            backend._exit_sleep_mode()
            app.root.update()
            assert not app._sleeping and not life.mode
            backend._enter_sleep_mode()
            assert not backend._sleeping
        app._toggle_pastimes()
        assert preferences.load(backend._prefs_path)["pastimes_off"]
        app._toggle_pastimes()
        from ui.pastime_demo import Preview
        demo_root = tk.Toplevel(app.root)
        demo_root.withdraw()
        demo = Preview(demo_root)
        demo.toggle()
        assert demo.next_job is None
        from ui.pastime_demo import MODES
        for _ in MODES:
            demo.advance()
            app.root.update()
            assert demo._animator
            assert bool(demo.canvas.find_withtag("pastime")) == bool(demo.props.mode)
        assert demo.index == 0
        demo._animator.stop()
        demo.props.stop()
        demo_root.destroy()
        assert not errors, errors
        print("OK: Tk, 5 pastimes, sleep, radio, dialogue, voice routing,", len(VALID_EMOTIONS), "sprites")
    finally:
        app._ws.stop()
        app.root.destroy()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
