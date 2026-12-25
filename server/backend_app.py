"""
BackendApp — Юки без Tkinter.

Содержит всю логику: LLM, память, Telegram, музыка, погода,
мод-система, YMP, Помодоро, диалог — но без рендеринга.

Вместо tkinter root использует SchedulerProxy → asyncio.
Вместо canvas — CanvasProxy (no-op).
Вместо SpeechBubble — BubbleProxy (WS broadcast).

Запуск:
    python backend.py
"""
from __future__ import annotations

import logging
import random
import threading
from typing import Any, Callable, Optional

from config import (
    MEMORY_BACKEND,
    SHY_EMOTIONS,
    VERY_SHY_CHANCE,
    WEATHER_CITY,
)
from core import log
from core.mods_loader import load_mods
from mixins.away import AwayMixin
from mixins.dialogue import DialogueMixin
from mixins.mods_manager import ModsManagerMixin
from mixins.periodic import PeriodicMixin
from mixins.phrases import PhrasesMixin
from mixins.poke import PokeMixin
from mixins.pomo import PomoMixin
from mixins.tg import TgMixin
from mixins.ymp_integration import YMPIntegrationMixin
from server.scheduler import BackendScheduler, SchedulerProxy
from services import music, obsidian, tg_bot, weather
from services.llm import (
    MEMORY_UPDATE_EVERY,
    on_balance_update,
    update_memory,
)
from services.mod_manager import init_mod_manager
from services.plugplay import init_plugplay


# ---------------------------------------------------------------------------
# CanvasProxy — заглушка вместо tkinter.Canvas
# ---------------------------------------------------------------------------

class CanvasProxy:
    """No-op прокси для tkinter.Canvas. Тихо игнорирует все вызовы."""

    def itemconfigure(self, *args, **kwargs) -> None:
        pass

    def coords(self, *args, **kwargs) -> None:
        pass

    def create_image(self, *args, **kwargs) -> int:
        return 0

    def create_text(self, *args, **kwargs) -> int:
        return 0

    def create_rectangle(self, *args, **kwargs) -> int:
        return 0

    def create_polygon(self, *args, **kwargs) -> int:
        return 0

    def create_line(self, *args, **kwargs) -> int:
        return 0

    def delete(self, *args, **kwargs) -> None:
        pass

    def bbox(self, item) -> tuple:
        return (0, 0, 100, 20)

    def tag_bind(self, *args, **kwargs) -> None:
        pass

    def after(self, delay_ms: int, fn: Callable, *args) -> str:
        # Делегируем в BackendScheduler если он доступен через глобальный экземпляр
        app = get_backend_app()
        if app is not None:
            return app._sched.after(delay_ms, fn, *args)
        logging.getLogger("yuki.canvas").debug(
            "[canvas] after() вызван до инициализации BackendApp — игнорируем"
        )
        return ""

    def pack(self, *args, **kwargs) -> None:
        pass

    def bind(self, *args, **kwargs) -> None:
        pass


# ---------------------------------------------------------------------------
# BubbleProxy — WS broadcast вместо рендеринга пузыря
# ---------------------------------------------------------------------------

class BubbleProxy:
    """Транслирует bubble события напрямую во фронтенд."""

    def __init__(self, app: "BackendApp") -> None:
        self._app = app

    def show(self, text: str) -> None:
        self._app._broadcast({"type": "show_phrase", "text": text, "emotion": "neutral", "shy": "not shy"})

    def hide(self, cancel: bool = False) -> None:
        self._app._broadcast({"type": "bubble_hide"})

    def cancel_hide(self) -> None:
        pass


# ---------------------------------------------------------------------------
# BackendApp — основной класс
# ---------------------------------------------------------------------------

class BackendApp(
    TgMixin,
    PhrasesMixin,
    AwayMixin,
    PokeMixin,
    DialogueMixin,
    PomoMixin,
    PeriodicMixin,
    ModsManagerMixin,
    YMPIntegrationMixin,
):
    """Юки без Tkinter. Все UI-операции либо игнорируются, либо идут через WS."""

    def __init__(self, on_message: Optional[Callable[[dict], None]] = None,
                 on_binary: Optional[Callable[[bytes], None]] = None) -> None:
        global _app_instance
        _app_instance = self

        self.on_message = on_message
        self.on_binary = on_binary

        # Аудио-стриминг к фронтенду
        self._frontend_context: dict = {}
        self._pending_speak: dict[str, tuple] = {}   # speak_id → (on_done, timeout_job)
        self._pending_speak_lock = threading.Lock()
        self._speak_counter = 0

        # Планировщик без Tkinter (asyncio)
        self._sched_impl = BackendScheduler(root=None)
        self._sched = self._sched_impl

        # root = SchedulerProxy — все self.root.after() в миксинах работают
        self.root = SchedulerProxy(self._sched_impl)

        # canvas = CanvasProxy — все self.canvas.* no-op
        self.canvas = CanvasProxy()

        # bubble = BubbleProxy — транслирует напрямую
        self.bubble = BubbleProxy(self)

        # win_w нужен для обратной совместимости с некоторыми миксинами
        self.win_w = 370

        # ── State init ────────────────────────────────────────────────────────

        _saved_mood = obsidian.load_mood()
        self._current_emotion = _saved_mood
        self.last_expression = (_saved_mood, 0.0)
        self._current_shy = "not shy"

        # blink / stretch state — не используются, но поля нужны для миксинов
        self._current_hands: tuple = ()
        self._sprite_size = None
        self._blink_job = None
        self._fade_job = None
        self._stretch_job = None
        self._stretching = False
        self._stretch_hands: tuple = ()

        self._llm_busy = False
        self._emotion_job: Optional[str] = None

        self._pomo_generation = 0
        self._pomo_running = False
        self._pomo_phase = "idle"
        self._pomo_remaining = 0
        self._pomo_sessions = 0
        self._pomo_paused = False
        self._pomo_tick_job: Optional[str] = None
        self._game_check_job: Optional[str] = None

        self._timer_item = 0  # CanvasProxy item id (no-op)
        self._timer_bg = 0

        self._observations: list = []

        self._watch_current_title = ""
        self._watch_session_ticks = 0
        self._playing_current_title = ""
        self._playing_session_ticks = 0

        self._away = False
        self._sleeping = False
        self._sleeping_tg_messages: list = []
        self._sleep_start_job = None
        self._sleep_wakeup_job: Optional[str] = None
        self._morning_greet_job: Optional[str] = None
        self._idle_tg_job: Optional[str] = None
        self._away_since: Optional[float] = None

        self._current_fg_exe = ""
        self._current_music_track = ""
        self._music_mod_handled = False
        self._watch_mod_handled = False
        self._mod_touch_zones: list = []

        self._touch_zone = ""
        self._touch_zone_ticks = 0
        self._touch_tick_job: Optional[str] = None
        self._touch_reset_job: Optional[str] = None
        self._head_comfort = 0
        self._head_comfort_reset_job: Optional[str] = None

        self._poke_level = 0
        self._poke_reset_job: Optional[str] = None
        self._poke_sulk_job: Optional[str] = None

        self._dialogue_active = False
        self._dialogue_timeout_job: Optional[str] = None
        self._dialogue_sulking = False
        self._dialogue_sulk_job: Optional[str] = None
        self._dialogue_history: list = []
        self._dialogue_msg_count = 0
        self._dialogue_session_job: Optional[str] = None

        self._tg_notify_job: Optional[str] = None

        self._balance_max = 500.0
        self._pomo_today = obsidian.load_pomo_today()

        # ── Services init ─────────────────────────────────────────────────────

        obsidian.init_vault()
        self._init_lightrag()
        obsidian.set_milestone_callback(self._on_music_milestone)
        self._check_relationship_absence()

        weather.start_polling(self.root, city=WEATHER_CITY)

        self.root.after(3000, self._load_pending_reminders)
        self.root.after(4000, self._check_birthdays)
        self.root.after(5000, self._schedule_diary_check)

        on_balance_update(
            lambda b: self.root.after(0, lambda: self._on_balance_change(b))
        )

        # Telegram бот
        tg_bot.start(self._on_tg_message, on_photo=self._on_tg_photo)

        # Mods
        registry, api = load_mods(self)
        init_mod_manager(self, registry, api)
        init_plugplay(self)

        # YMP
        self.ymp_init()
        from services.radio import Radio
        from services import preferences
        from config import MEMORY_DIR
        from services.continuity import Continuity
        self.continuity = Continuity(MEMORY_DIR / ".topics.json")
        self._prefs_path = MEMORY_DIR / ".desktop.json"
        prefs = preferences.load(self._prefs_path)
        self.radio = Radio(enabled=prefs["radio"])
        self.auto_vision = prefs["auto_vision"]
        self.beat_off = prefs.get("beat_off", False)
        self.pastimes_off = prefs.get("pastimes_off", False)
        self.muted = prefs["muted"]
        self.overlay_position = prefs.get("position")
        self._quiet_until = 0.0
        music.start_polling(self.root, on_tick=self._on_music_tick)

        self.root.after(2000, lambda: self._hook_registry.fire("startup"))

        self.root.after(600_000, self._check_topics)
        self._schedule_phrase()
        self.root.after(1500, self._startup_greeting)
        self.root.after(15_000, self._start_watch_polling)
        self.root.after(7_000, self._start_app_polling)

        if MEMORY_BACKEND == "lightrag":
            self.root.after(60_000, self._lightrag_periodic_flush)

        if MEMORY_BACKEND == "hybrid":
            from services import sleep_consolidation
            self.root.after(300_000, lambda: sleep_consolidation.schedule_sleep_consolidation(self.root))

        self._save_launch_date()

        log.debug("[backend] BackendApp инициализирован")

    # ── Overrides ─────────────────────────────────────────────────────────────

    def _set_emotion(self, emotion: str, shy_level: str) -> None:
        """Устанавливает эмоцию (без рендеринга спрайта) + WS broadcast."""
        if getattr(self, "_sleeping", False):
            return

        from datetime import datetime
        self._last_emotion_change_ts = datetime.now()

        self._current_emotion = emotion
        self._current_shy = shy_level
        obsidian.save_mood(emotion)

        # WS broadcast
        self._ws_broadcast({"type": "set_emotion", "emotion": emotion, "shy": shy_level})

    def _show_phrase(self, text: str, emotion: str, shy_level: str = "not shy",
                     text2=None, emotion2=None) -> None:
        """Показывает фразу через WS (без Tkinter bubble). TTS стримится на frontend."""
        shy = "shy" if emotion in SHY_EMOTIONS else shy_level
        if emotion in SHY_EMOTIONS and random.random() < VERY_SHY_CHANCE:
            shy = "very shy"

        self._set_emotion(emotion, shy)
        from time import monotonic
        self.last_expression = (emotion, monotonic())
        self._save_emotion_tracking(text, emotion)
        self._phrase_generation = generation = getattr(self, "_phrase_generation", 0) + 1

        def _on_tts_done():
            if generation != self._phrase_generation:
                return
            self._cancel_emotion_reset()
            if text2 and emotion2:
                shy2 = "shy" if emotion2 in SHY_EMOTIONS else "not shy"
                self._set_emotion(emotion2, shy2)
                self._save_emotion_tracking(text2, emotion2)
                self._speak_via_ws(
                    text2, emotion2, shy2,
                    on_done=lambda: self.root.after(0, lambda: self._set_emotion("neutral", "not shy")
                                                    if generation == self._phrase_generation else None),
                )
            else:
                self._set_emotion("neutral", "not shy")

        self._speak_via_ws(text, emotion, shy,
                           on_done=lambda: self.root.after(0, _on_tts_done))

    def _speak_via_ws(self, text: str, emotion: str, shy: str = "not shy",
                      on_done: Optional[Callable] = None) -> None:
        """Стримит TTS аудио на frontend."""
        if self.muted:
            self._broadcast({"type": "show_phrase", "text": text, "emotion": emotion, "shy": shy})
            if on_done:
                self.root.after(min(8500, max(2400, len(text) * 65)), on_done)
            return
        from services import tts_client

        # Если нет обработчика (сообщение или бинарка), то on_done сразу
        if not self.on_message or not self.on_binary:
            if on_done:
                self.root.after(200, on_done)
            return

        with self._pending_speak_lock:
            self._speak_counter += 1
            speak_id = str(self._speak_counter)

        if on_done:
            timeout_job = self.root.after(
                65_000, lambda sid=speak_id: self._on_speak_end(sid)
            )
            with self._pending_speak_lock:
                self._pending_speak[speak_id] = (on_done, timeout_job)
        else:
            with self._pending_speak_lock:
                self._pending_speak[speak_id] = (None, None)

        # speak_start — frontend показывает bubble и запускает плеер
        self._ws_broadcast({
            "type": "speak_start",
            "speak_id": speak_id,
            "emotion": emotion,
            "shy": shy,
            "text": text,
            "sample_rate": 24000,
        })

        # Стримим PCM chunks в отдельном потоке
        def _stream():
            def on_chunk(chunk: bytes):
                if self.on_binary and speak_id == str(self._speak_counter):
                    try:
                        self.on_binary(chunk)
                    except Exception:
                        pass

            def on_stream_done():
                self._broadcast({"type": "speak_end", "speak_id": speak_id})

            def on_word():
                self._broadcast({"type": "voice_word", "speak_id": speak_id})

            def on_cues(cues):
                self._broadcast({"type": "voice_cues", "speak_id": speak_id, "cues": cues})

            tts_client.speak_stream_ws(text, emotion, on_chunk=on_chunk, on_done=on_stream_done,
                                       on_word=on_word, on_cues=on_cues)

        threading.Thread(target=_stream, daemon=True).start()

    def _update_timer_label(self) -> None:
        """Рассылает состояние таймера через WS."""
        if not self._pomo_running:
            self._ws_broadcast({"type": "timer_update", "text": "", "visible": False})
            return
        mins = self._pomo_remaining // 60
        secs = self._pomo_remaining % 60
        icon = "🍅" if self._pomo_phase == "work" else "☕"
        pause_mark = " ⏸" if self._pomo_paused else ""
        text = f"{icon} {mins:02d}:{secs:02d}{pause_mark}"
        self._ws_broadcast({"type": "timer_update", "text": text, "visible": True})

    def _set_recording(self, active: bool) -> None:
        self._ws_broadcast({"type": "mic_state", "recording": active})

    def _cancel_emotion_reset(self) -> None:
        if self._emotion_job:
            self._sched.cancel(self._emotion_job)
            self._emotion_job = None

    def _on_balance_change(self, balance_rub: float) -> None:
        self._ws_broadcast({"type": "balance_update", "value": balance_rub})

    def _ws_broadcast(self, msg: dict) -> None:
        self._broadcast(msg)

    def _broadcast(self, msg: dict) -> None:
        """Рассылает событие фронтенду."""
        if self.on_message:
            try:
                self.on_message(msg)
            except Exception as e:
                log.debug(f"[backend] broadcast error: {e}")

    def get_state_sync(self) -> dict:
        """Возвращает dict для state_sync WS события."""
        return {
            "type": "state_sync",
            "away": self._away,
            "sleeping": self._sleeping,
            "pomo_running": self._pomo_running,
            "pomo_phase": self._pomo_phase,
            "pomo_remaining": self._pomo_remaining,
            "emotion": self._current_emotion,
            "shy": self._current_shy,
        }

    def _broadcast_capabilities(self) -> None:
        """Рассылает capabilities фронтенду."""
        hooks = self.get_frontend_capabilities()
        self._broadcast({"type": "capabilities", "hooks": hooks})

    def get_frontend_capabilities(self) -> list[str]:
        """Возвращает список событий которые frontend должен слать бэкенду.

        Вызывается при подключении клиента и после перезагрузки модов.
        Frontend активирует только те каналы, которые есть в этом списке.
        """
        caps = [
            "click",       # всегда — тык
            "touch",       # всегда — зоны касания
            "dialogue",    # всегда — ввод текста
            "context_update",  # всегда — бэкенд строит workflow контекст
        ]

        # hover — только если есть мод с @api.on("hover")
        registry = getattr(self, "_hook_registry", None)
        if registry and registry._hooks.get("hover"):
            caps.append("hover")

        # ptt — только если уши на фронтенде (headless-режим)
        from config import EARS_HEADLESS
        if EARS_HEADLESS:
            caps.append("ptt")

        return caps

    # ── Touch events from WS ──────────────────────────────────────────────────

    def _trigger_touch_from_ws(self, zone: str, ticks: int = 1) -> None:
        """Обрабатывает touch событие от frontend клиента."""
        if zone.startswith("mod:"):
            try:
                idx = int(zone[4:])
                if 0 <= idx < len(self._mod_touch_zones):
                    _, _, callback = self._mod_touch_zones[idx]
                    callback(ticks)
            except (ValueError, IndexError):
                pass
            return

        # Стандартные зоны — через TouchMixin._trigger_touch
        # TouchMixin не использует ticks напрямую (считает их внутри через _touch_tick)
        trigger = getattr(self, "_trigger_touch", None)
        if trigger:
            trigger(zone)

    def _on_speak_end(self, speak_id: str) -> None:
        """Frontend закончил воспроизводить — стреляем on_done callback."""
        with self._pending_speak_lock:
            entry = self._pending_speak.pop(speak_id, None)
        if entry is None:
            return
        # Support both old format (callable) and new format (tuple)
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
        """Fire all pending speak callbacks immediately (called on WS disconnect)."""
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
        if pending:
            log.debug(f"[backend] flushed {len(pending)} pending speaks on disconnect")

    def _on_audio_ptt(self, wav_b64: str, duration_sec: float) -> None:
        """Frontend прислал PTT-аудио — транскрибируем через STT и обрабатываем."""
        def _transcribe():
            from services import stt
            text = stt.transcribe_wav(wav_b64)
            if text:
                self.root.after(0, lambda: self._receive_voice_message(text))
            else:
                self.root.after(0, lambda: self.bubble.show("Не расслышала. Повторишь?"))

        threading.Thread(target=_transcribe, daemon=True).start()

    def _on_context_update(self, title: str, exe: str, minutes: int) -> None:
        """Кэшируем контекст активного окна от frontend."""
        self._frontend_context = {"title": title, "exe": exe, "minutes": minutes}

    def _on_click_from_ws(self) -> None:
        self._handle_poke()

    def _on_hover_enter_from_ws(self) -> None:
        self._hook_registry.fire("hover")

    def _on_hover_leave_from_ws(self) -> None:
        pass

    def _on_dialogue_submit_text(self, text: str) -> None:
        """Передаём текст миксину без зависимости от Tkinter."""
        def submit():
            if self._desktop_command(text):
                return
            if self._llm_busy:
                self._dialogue_cancel()
                self._dialogue_active = True
                self.bubble.show("Ещё отвечаю. Оставлю текст в поле ввода.")
                self._broadcast({"type": "dialogue_open", "draft": text})
                return
            try:
                self._process_dialogue_text(text.strip())
            except Exception:
                self._llm_busy = False
                log.warning("[dialogue] Ошибка подготовки ответа")
                self.bubble.show("Не получилось ответить. Попробуем ещё раз?")

        self.root.after(0, submit)

    def _toggle_voice(self):
        self.muted = not self.muted
        self.bubble.show("Новые реплики покажу текстом." if self.muted else "Голос включён.")
        self._save_preferences()

    def _desktop_command(self, text):
        from services.desktop_commands import parse
        import time

        import re
        reply = self.continuity.projects.command(text)
        if reply is not None:
            self._dialogue_cancel()
            self.bubble.show(reply)
            return True
        note = re.fullmatch(r"(?:/|юки[ ,!]+)(?:запомни|спроси завтра)[ ,:]+(.+)",
                            text.strip(), re.I)
        if note:
            self._dialogue_cancel()
            if not self.continuity.enabled:
                self.bubble.show("Темы отключены. Загляни в «О чём мы говорили».")
            elif self.continuity.remember(note[1], explicit=True):
                self.bubble.show("Запомнила. Вернусь к этому со следующего дня.")
            else:
                self.bubble.show("Не записала. Попробуй до 110 символов без ссылок и секретов.")
            return True
        command = parse(text)
        if not command:
            return False
        self._dialogue_cancel()
        if command == "focus":
            if self._pomo_running:
                self.bubble.show("Таймер уже идёт.")
            else:
                self._start_pomo()
        elif command in ("pause_focus", "resume_focus", "stop_focus"):
            if not self._pomo_running:
                self.bubble.show("Таймер не запущен.")
            elif command == "stop_focus":
                self._pomo_stop()
                self.bubble.show("Остановила таймер.")
            elif self._pomo_paused != (command == "pause_focus"):
                self._pomo_pause_toggle()
        elif command == "track":
            self._radio_announce(manual=True)
        elif command in ("radio_on", "radio_off"):
            if self.radio.enabled != (command == "radio_on"):
                self._toggle_radio()
            else:
                self.bubble.show("Радио уже включено." if self.radio.enabled else "Радио уже выключено.")
        elif command in ("mute", "unmute"):
            if self.muted != (command == "mute"):
                self._toggle_voice()
            else:
                self.bubble.show("Уже пишу текстом." if self.muted else "Голос уже включён.")
        elif command in ("quiet", "resume"):
            if (self._quiet_until > time.monotonic()) != (command == "quiet"):
                self._toggle_quiet()
            else:
                self.bubble.show("Пауза уже действует." if command == "quiet" else "Я на связи.")
        else:
            self.bubble.show("Скажи «Юки, что играет?» или напиши /только текст, /включи голос, /включи радио.")
        return True

    def _save_preferences(self):
        from services import preferences
        if not preferences.save(self._prefs_path, self.radio.enabled, self.auto_vision,
                                self.muted, self.overlay_position, self.pastimes_off, self.beat_off):
            self.bubble.show("Настройки изменились только до перезапуска.")

    def _dialogue_show_entry(self) -> None:
        """В backend-режиме: сообщаем frontend открыть input."""
        self._ws_broadcast({"type": "dialogue_open"})

    def _dialogue_hide_entry(self) -> None:
        self._ws_broadcast({"type": "dialogue_close"})

    def open_mods_manager(self) -> None:
        """В backend-режиме: список модов доступен через REST API /api/mods."""
        pass

    def _pick_pose(self, emotion: str) -> tuple:
        """BlinkStretchMixin метод — нужен для _set_emotion в PhrasesMixin."""
        return ()

    def _do_blink(self, *args) -> None:
        """Анимация моргания — no-op в backend."""
        pass

    def _crossfade(self, emotion: str, shy_level: str, hands: tuple) -> None:
        """Кроссфейд спрайта — no-op в backend."""
        pass

    def _schedule_blink(self) -> None:
        pass

    def _schedule_stretch(self) -> None:
        pass

    def _update_mood_indicator(self, emotion: str) -> None:
        pass

    def _init_mood_indicator(self, win_w: int) -> None:
        pass

    # ── LightRAG / Hybrid ─────────────────────────────────────────────────────

    _LIGHTRAG_FLUSH_INTERVAL_MS = 15 * 60_000

    def _lightrag_periodic_flush(self) -> None:
        from services import lightrag_memory
        if not self._dialogue_active and not self._llm_busy:
            if lightrag_memory.pending_count() > 0:
                lightrag_memory.flush_pending()
            lightrag_memory.refresh_memory_context()
        self.root.after(self._LIGHTRAG_FLUSH_INTERVAL_MS, self._lightrag_periodic_flush)

    def _init_lightrag(self) -> None:
        if MEMORY_BACKEND != "lightrag":
            return
        from config import (
            LIGHTRAG_DIR, LIGHTRAG_LLM_MODEL, LIGHTRAG_LLM_QUERY_MODEL,
            LIGHTRAG_LLM_BASE_URL, LIGHTRAG_LLM_API_KEY,
            LIGHTRAG_EMBEDDING_MODEL, LIGHTRAG_EMBEDDING_DIM,
            LIGHTRAG_EMBEDDING_BASE_URL, LIGHTRAG_EMBEDDING_API_KEY,
        )
        from services import lightrag_memory
        ok = lightrag_memory.init(
            working_dir=LIGHTRAG_DIR,
            llm_model=LIGHTRAG_LLM_MODEL,
            llm_base_url=LIGHTRAG_LLM_BASE_URL,
            llm_api_key=LIGHTRAG_LLM_API_KEY,
            llm_query_model=LIGHTRAG_LLM_QUERY_MODEL,
            embedding_model=LIGHTRAG_EMBEDDING_MODEL,
            embedding_dim=LIGHTRAG_EMBEDDING_DIM,
            embedding_base_url=LIGHTRAG_EMBEDDING_BASE_URL,
            embedding_api_key=LIGHTRAG_EMBEDDING_API_KEY,
        )
        if ok:
            lightrag_memory.refresh_memory_context()

    # ── Misc ──────────────────────────────────────────────────────────────────

    def _record_observation(self, obs: str) -> None:
        self._observations.append(obs)
        if len(self._observations) >= MEMORY_UPDATE_EVERY:
            batch = self._observations.copy()
            self._observations.clear()
            update_memory(batch)

    def _build_workflow_context(self) -> dict:
        from services import music, weather
        from core.window_utils import detect_context, get_foreground_info, get_window_minutes
        if self._away:
            title = exe = ""
            context = "idle"
            window_minutes = 0
        elif self._frontend_context:
            # Используем контекст от frontend (ctypes работают на стороне фронтенда)
            title = self._frontend_context.get("title", "")
            exe = self._frontend_context.get("exe", "")
            window_minutes = self._frontend_context.get("minutes", 0)
            context = detect_context(title, exe)
        else:
            # Fallback: локальный ctypes (фронтенд ещё не прислал context_update)
            title, exe = get_foreground_info()
            context = detect_context(title, exe)
            window_minutes = get_window_minutes(title, exe)

        track = music.get_current_track()
        track_str = ""
        if track:
            artist, song = track
            track_str = f"{artist} — {song}" if artist else song

        pomo_info = ""
        if self._pomo_running:
            phase_names = {"work": "работа", "break": "перерыв", "long_break": "длинный перерыв"}
            phase = phase_names.get(self._pomo_phase, self._pomo_phase)
            mins = self._pomo_remaining // 60
            secs = self._pomo_remaining % 60
            paused = " (на паузе)" if self._pomo_paused else ""
            pomo_info = f"помодоро идёт: {phase}, осталось {mins:02d}:{secs:02d}{paused}"

        lines = []
        if title:
            lines.append(f"Активное окно: «{title}» ({exe})")
        if not self._away:
            context_labels = {
                "working": "работа / код / браузер по делу",
                "distracted": "отвлёкся — игры или развлечения",
                "watching": "смотрит кино или аниме",
                "music": "слушает музыку",
                "praise": "продуктивно работает",
                "idle": "бездействует",
            }
            lines.append(f"Тип активности: {context_labels.get(context, context)}")
        if track_str:
            lines.append(f"Музыка: {track_str}")
        if pomo_info:
            lines.append(f"Помодоро: {pomo_info}")
        w = weather.weather_str()
        if w:
            lines.append(f"Погода: {w}")

        return {
            "text": "\n".join(lines),
            "track_str": track_str,
            "window_title": title,
            "window_exe": exe,
            "window_minutes": window_minutes,
            "weather": w,
        }

    def _check_relationship_absence(self) -> None:
        import time
        from services.llm import update_relationship
        data = obsidian.load_relationship()
        last_ts = data.get("last_message_ts", 0.0)
        if last_ts > 0 and (time.time() - last_ts) > 86400:
            update_relationship("absence")

    def _save_launch_date(self) -> None:
        import json as _json
        from datetime import date
        from pathlib import Path
        state_path = Path(__file__).parent.parent / "launch_state.json"
        today = date.today().isoformat()
        try:
            if state_path.exists():
                data = _json.loads(state_path.read_text(encoding="utf-8"))
                last = data.get("last_launch")
                if last and last != today:
                    try:
                        days_ago = (date.today() - date.fromisoformat(last)).days
                        if days_ago >= 3:
                            self._away_days = days_ago
                    except Exception:
                        pass
        except Exception:
            pass
        try:
            state_path.write_text(
                _json.dumps({"last_launch": today}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception as e:
            log.warning(f"[backend] не удалось сохранить дату запуска: {e}")

    def _on_stt_ready(self) -> None:
        pass

    def _start_pomo(self, minutes=None) -> None:
        from config import POMODORO_WORK_SEC
        if self._pomo_running:
            return
        self._work_seconds = POMODORO_WORK_SEC if minutes is None else minutes * 60
        self._pomo_generation += 1
        self._pomo_running = True
        self._pomo_paused = False
        self._pomo_sessions = 0
        self._pomo_start_work()

    def _accept_apology(self) -> None:
        # Делегируем к PokeMixin через MRO
        super_method = getattr(super(), "_accept_apology", None)
        if super_method:
            super_method()

    def stop_all_sources(self) -> None:
        self.ymp_cleanup()


# Глобальная ссылка для модов
_app_instance: Optional["BackendApp"] = None


def get_backend_app() -> Optional["BackendApp"]:
    return _app_instance
