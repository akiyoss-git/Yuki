from __future__ import annotations

import ctypes
import ctypes.wintypes
import tkinter as tk
from typing import Optional

from config import (
    DEBUG_TOUCH_ZONES,
    MEMORY_BACKEND,
    SHY_EMOTIONS,
    SPRITE_HEIGHT,
    TIMER_WORK_COLOR,
    TOUCH_ZONE_CHEST,
    TOUCH_ZONE_FACE,
    TOUCH_ZONE_HEAD,
    TOUCH_ZONE_SHOULDERS,
    TRANSPARENT,
    WEATHER_CITY,
    WIN_BUBBLE_H,
)
from core import log
from core.mods_loader import load_mods
from core.window_utils import detect_context, get_foreground_info, get_window_minutes
from mixins.away import AwayMixin
from mixins.blink_stretch import BlinkStretchMixin
from mixins.dialogue import DialogueMixin
from mixins.mods_manager import ModsManagerMixin
from mixins.periodic import PeriodicMixin
from mixins.phrases import PhrasesMixin
from mixins.poke import PokeMixin
from mixins.pomo import PomoMixin
from mixins.tg import TgMixin
from mixins.touch import TouchMixin
from mixins.ymp_integration import YMPIntegrationMixin
from services import music, obsidian, tg_bot, weather
from services.llm import (
    MEMORY_UPDATE_EVERY,
    get_balance,
    on_balance_update,
    update_memory,
)
from services.mod_manager import init_mod_manager
from services.plugplay import init_plugplay
from ui import sprites
from ui.bubble import SpeechBubble

# Глобальная ссылка на экземпляр приложения (для mods)
_app_instance: Optional["MascotApp"] = None


class MascotApp(
    TgMixin,
    PhrasesMixin,
    AwayMixin,
    PokeMixin,
    DialogueMixin,
    PomoMixin,
    PeriodicMixin,
    BlinkStretchMixin,
    TouchMixin,
    ModsManagerMixin,
    YMPIntegrationMixin,
):
    def __init__(self) -> None:
        global _app_instance
        _app_instance = self  # Сохраняем ссылку для mods

        self.root = tk.Tk()
        self.root.title("Mascot")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", TRANSPARENT)
        self.root.configure(bg=TRANSPARENT)

        sw = sprites.sprite_width()
        win_w = sw + 20
        win_h = SPRITE_HEIGHT + WIN_BUBBLE_H
        _BAR_EXT = 18  # extra width for balance bar column
        total_w = win_w + _BAR_EXT

        self.win_w = win_w
        self.canvas = tk.Canvas(
            self.root,
            width=total_w,
            height=win_h,
            bg=TRANSPARENT,
            highlightthickness=0,
        )
        self.canvas.pack()

        self._sprite_item = self.canvas.create_image(10, WIN_BUBBLE_H, anchor="nw")
        self._current_photo = None

        # blink / sprite state
        self._current_emotion = "neutral"
        self._current_shy = "not shy"
        self._current_hands: tuple[str, ...] = ()
        self._sprite_size: Optional[tuple] = None
        self._blink_job: Optional[str] = None
        self._fade_job: Optional[str] = None

        # stretch (idle hand movement)
        self._stretch_job: Optional[str] = None
        self._stretching = False
        self._stretch_hands: tuple[str, ...] = ()

        _saved_mood = obsidian.load_mood()
        self._set_emotion(_saved_mood, "not shy")

        self.bubble = SpeechBubble(self.canvas, win_w, WIN_BUBBLE_H - 40)

        # Таймер -- внизу bubble-зоны, прямо над спрайтом
        timer_y = WIN_BUBBLE_H - 18
        self._timer_bg = self.canvas.create_rectangle(
            0,
            timer_y - 14,
            win_w,
            timer_y + 6,
            fill="#1a1a2e",
            outline="#3a3a5e",
            width=1,
            state="hidden",
        )
        self._timer_item = self.canvas.create_text(
            win_w // 2,
            timer_y - 4,
            text="",
            font=("Segoe UI", 11, "bold"),
            fill=TIMER_WORK_COLOR,
            anchor="center",
        )

        # Кнопка-помидорка для быстрого запуска
        self._pomo_btn = self.canvas.create_text(
            win_w - 14,
            WIN_BUBBLE_H + 10,
            text="🍅",
            font=("Segoe UI", 14),
            anchor="ne",
            tags="pomo_btn",
        )
        self.canvas.tag_bind("pomo_btn", "<Button-1>", self._on_pomo_btn_click)

        # Иконка микрофона: скрыта по умолчанию, показывается только при записи
        self._mic_icon = self.canvas.create_text(
            win_w - 34,
            WIN_BUBBLE_H + 10,
            text="🎙",
            font=("Segoe UI", 11),
            fill="#cc3333",
            anchor="ne",
            state="hidden",
        )

        from services import stt

        stt.on_model_ready(lambda: self.root.after(0, self._on_stt_ready))

        # position -- чуть ниже таскбара
        work_area = ctypes.wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(work_area), 0
        )
        x = work_area.right - total_w - 10
        y = work_area.bottom - win_h
        self.root.geometry(f"{total_w}x{win_h}+{x}+{y}")

        self._llm_busy = False
        self._emotion_job: Optional[str] = None

        self._pomo_running = False
        self._pomo_phase = "idle"
        self._pomo_remaining = 0
        self._pomo_sessions = 0
        self._pomo_tick_job: Optional[str] = None
        self._game_check_job: Optional[str] = None

        # memory observations
        self._observations: list[str] = []

        # watch / play tracking
        self._watch_current_title = ""
        self._watch_session_ticks = 0
        self._playing_current_title = ""
        self._playing_session_ticks = 0

        # away mode
        self._away = False
        self._sleeping = False
        self._sleeping_tg_messages: list[str] = []
        self._sleep_wakeup_job: Optional[str] = None
        self._morning_greet_job: Optional[str] = None
        self._idle_tg_job: Optional[str] = None

        # mod state tracking
        self._current_fg_exe: str = ""
        self._current_music_track: str = ""
        self._music_mod_handled: bool = False
        self._watch_mod_handled: bool = False
        self._mod_touch_zones: list = []  # [(y_start, y_end, callback)]

        # touch zones
        self._touch_zone: str = ""
        self._touch_zone_ticks: int = 0
        self._touch_tick_job: Optional[str] = None
        self._touch_reset_job: Optional[str] = None
        self._head_comfort: int = 0
        self._head_comfort_reset_job: Optional[str] = None

        # poke easter egg
        self._poke_level = 0  # 0=normal, 1=shy, 2=very shy, 3=sulking
        self._poke_reset_job: Optional[str] = None
        self._poke_sulk_job: Optional[str] = None

        # pomodoro pause
        self._pomo_paused = False

        # dialogue
        self._dialogue_active = False
        self._dialogue_timeout_job: Optional[str] = None
        self._dialogue_sulking = False
        self._dialogue_sulk_job: Optional[str] = None

        # dialogue session history
        self._dialogue_history: list = []
        self._dialogue_msg_count: int = 0
        self._dialogue_session_job: Optional[str] = None
        self._entry_var = tk.StringVar()
        self._entry = tk.Entry(
            self.root,
            textvariable=self._entry_var,
            font=("Segoe UI", 9),
            bg="#1a1a2e",
            fg="#e0e0e0",
            insertbackground="#e0e0e0",
            relief="flat",
            bd=0,
            width=22,
        )
        self._entry.bind("<Return>", self._on_dialogue_submit)
        self._entry.bind("<Escape>", lambda _: self._dialogue_cancel())

        # away timer -- когда ушёл
        self._away_since: Optional[float] = None

        # дата последнего запуска
        self._save_launch_date()

        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Enter>", self._on_hover_enter)
        self.canvas.bind("<Leave>", self._on_hover_leave)
        self.canvas.bind("<Motion>", self._on_mouse_motion)

        # Балансбар — справа от Юки, появляется при наведении
        _BAR_W, _BAR_H = 10, SPRITE_HEIGHT - 20
        _BAR_X = win_w + 4
        _BAR_Y = WIN_BUBBLE_H + 10
        self._balance_max = 500.0
        self._balancebar_bg = self.canvas.create_rectangle(
            _BAR_X,
            _BAR_Y,
            _BAR_X + _BAR_W,
            _BAR_Y + _BAR_H,
            fill="#2a2a3e",
            outline="#444466",
            state="hidden",
        )
        self._balancebar_fg = self.canvas.create_rectangle(
            _BAR_X,
            _BAR_Y,
            _BAR_X + _BAR_W,
            _BAR_Y + _BAR_H,
            fill="#6BFFB8",
            outline="",
            state="hidden",
        )
        self._balancebar_txt = self.canvas.create_text(
            _BAR_X + _BAR_W // 2,
            _BAR_Y - 10,
            text="",
            font=("Segoe UI", 7),
            fill="#aaaacc",
            anchor="s",
            state="hidden",
        )
        self._BAR_X, self._BAR_Y = _BAR_X, _BAR_Y

        # Дебаг-линии зон касания
        if DEBUG_TOUCH_ZONES:
            _zones = [
                TOUCH_ZONE_HEAD,
                TOUCH_ZONE_FACE,
                TOUCH_ZONE_SHOULDERS,
                TOUCH_ZONE_CHEST,
            ]
            _colors = ["#ff4444", "#ff9900", "#44ff44", "#4488ff"]
            _labels = ["head", "face", "shoulders", "chest"]
            for (z_start, z_end), color, label in zip(_zones, _colors, _labels):
                y_top = WIN_BUBBLE_H + z_start
                y_bot = WIN_BUBBLE_H + z_end
                self.canvas.create_line(0, y_top, win_w, y_top, fill=color, dash=(4, 2))
                self.canvas.create_line(0, y_bot, win_w, y_bot, fill=color, dash=(4, 2))
                self.canvas.create_text(
                    2,
                    y_top + 4,
                    text=label,
                    fill=color,
                    font=("Segoe UI", 7),
                    anchor="nw",
                )
        self._BAR_W, self._BAR_H = _BAR_W, _BAR_H
        on_balance_update(
            lambda b: self.root.after(0, lambda: self._update_balancebar(b))
        )

        obsidian.init_vault()
        self._init_lightrag()
        self._pomo_today = obsidian.load_pomo_today()
        obsidian.set_milestone_callback(self._on_music_milestone)
        self._check_relationship_absence()
        music.start_polling(self.root, on_tick=self._on_music_tick)
        weather.start_polling(self.root, city=WEATHER_CITY)
        self.root.after(3000, self._load_pending_reminders)
        self.root.after(4000, self._check_birthdays)
        self.root.after(5000, self._schedule_diary_check)

        # Telegram бот
        self._tg_notify_job: Optional[str] = None
        tg_bot.start(self._on_tg_message, on_photo=self._on_tg_photo)

        # глобальная горячая клавиша Ctrl+Alt+A -- "Отошёл/Вернулся"
        self.root.after(500, self._register_hotkey)

        # Mods — с инициализацией менеджера для горячей перезагрузки
        registry, api = load_mods(self)
        init_mod_manager(self, registry, api)

        # Plug & Play — отслеживание новых модулей
        init_plugplay(self)

        # YMP — инициализация протокола модулей
        self.ymp_init()

        self.root.after(2000, lambda: self._hook_registry.fire("startup"))

        self._schedule_phrase()
        self.root.after(1500, self._startup_greeting)
        self.root.after(3000, self._schedule_blink)
        self.root.after(10_000, self._schedule_stretch)
        self.root.after(15_000, self._start_watch_polling)
        self.root.after(7_000, self._start_app_polling)
        if MEMORY_BACKEND == "lightrag":
            self.root.after(60_000, self._lightrag_periodic_flush)

    # -- lightrag init ---------------------------------------------------------

    _LIGHTRAG_FLUSH_INTERVAL_MS = 15 * 60_000  # 15 минут

    def _lightrag_periodic_flush(self) -> None:
        """Периодический flush буфера и обновление кэша памяти."""
        from services import lightrag_memory
        if not self._dialogue_active and not self._llm_busy:
            if lightrag_memory.pending_count() > 0:
                log.debug("[app] lightrag periodic flush")
                lightrag_memory.flush_pending()
            # Обновляем кэш памяти в фоне
            lightrag_memory.refresh_memory_context()
        self.root.after(self._LIGHTRAG_FLUSH_INTERVAL_MS, self._lightrag_periodic_flush)

    def _init_lightrag(self) -> None:
        """Инициализирует LightRAG если бекенд = lightrag."""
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
            log.debug("[app] LightRAG инициализирован")
            # Прогреваем кэш памяти в фоне сразу при старте
            lightrag_memory.refresh_memory_context()
        else:
            log.debug("[app] LightRAG не удалось инициализировать, fallback на файлы")

    # -- emotion ---------------------------------------------------------------

    def _set_emotion(self, emotion: str, shy_level: str) -> None:
        if getattr(self, "_sleeping", False):
            return
        new_hands = self._pick_pose(emotion)
        if not self._stretching:
            self._crossfade(emotion, shy_level, new_hands)
        else:
            # во время потягивания — просто запоминаем, не трогаем спрайт
            self._current_emotion = emotion
            self._current_shy = shy_level
            self._current_hands = new_hands
        obsidian.save_mood(emotion)

    def _cancel_emotion_reset(self) -> None:
        if self._emotion_job:
            self.root.after_cancel(self._emotion_job)
            self._emotion_job = None

    # -- memory ----------------------------------------------------------------

    def _record_observation(self, obs: str) -> None:
        self._observations.append(obs)
        if len(self._observations) >= MEMORY_UPDATE_EVERY:
            batch = self._observations.copy()
            self._observations.clear()
            update_memory(batch)

    # -- balance bar -----------------------------------------------------------

    def _on_hover_enter(self, _event: tk.Event) -> None:
        self._hook_registry.fire("hover")
        self._update_balancebar(get_balance())
        for item in (self._balancebar_bg, self._balancebar_fg, self._balancebar_txt):
            self.canvas.itemconfigure(item, state="normal")

    def _on_hover_leave(self, _event: tk.Event) -> None:
        for item in (self._balancebar_bg, self._balancebar_fg, self._balancebar_txt):
            self.canvas.itemconfigure(item, state="hidden")

    def _update_balancebar(self, balance_rub: float) -> None:
        pct = min(balance_rub / self._balance_max, 1.0)
        x1 = self._BAR_X
        y2 = self._BAR_Y + self._BAR_H
        fill_y = y2 - int(self._BAR_H * pct)
        self.canvas.coords(self._balancebar_fg, x1, fill_y, x1 + self._BAR_W, y2)
        color = "#6BFFB8" if pct > 0.3 else "#FF6B6B"
        self.canvas.itemconfigure(self._balancebar_fg, fill=color)
        self.canvas.itemconfigure(self._balancebar_txt, text=f"{balance_rub:.0f}₽")

    # -- workflow context ------------------------------------------------------

    def _build_workflow_context(self) -> dict:
        """Собирает полный текущий контекст для диалога."""
        # В режиме away не включаем данные о компе — Саша не за машиной
        if self._away:
            title = exe = ""
            context = "idle"
            window_minutes = 0
        else:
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
            phase_names = {
                "work": "работа",
                "break": "перерыв",
                "long_break": "длинный перерыв",
            }
            phase = phase_names.get(self._pomo_phase, self._pomo_phase)
            mins = self._pomo_remaining // 60
            secs = self._pomo_remaining % 60
            paused = " (на паузе)" if self._pomo_paused else ""
            pomo_info = (
                f"помодоро идёт: {phase}, осталось {mins:02d}:{secs:02d}{paused}"
            )

        context_labels = {
            "working": "работа / код / браузер по делу",
            "distracted": "отвлёкся — игры или развлечения",
            "watching": "смотрит кино или аниме",
            "music": "слушает музыку",
            "praise": "продуктивно работает",
            "idle": "бездействует",
        }

        lines = []
        if title:
            lines.append(f"Активное окно: «{title}» ({exe})")
        if not self._away:
            lines.append(f"Тип активности: {context_labels.get(context, context)}")
        if window_minutes > 0:
            lines.append(f"В этом окне: {window_minutes} мин")
        if track_str:
            lines.append(f"Музыка: {track_str}")
        if pomo_info:
            lines.append(f"Помодоро: {pomo_info}")
        if self._pomo_today > 0:
            lines.append(f"Помодоро сегодня: {self._pomo_today} сессий")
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

    # -- events ----------------------------------------------------------------

    def _on_click(self, _event: tk.Event) -> None:
        if self._llm_busy:
            return
        self._handle_poke()

    def _on_right_click(self, event: tk.Event) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        # Mod items первыми
        self._hook_registry.fire("right_click_menu", menu=menu)
        if self._away:
            menu.add_command(label="Я вернулся", command=self._set_back)
            menu.add_separator()
        else:
            away_menu = tk.Menu(menu, tearoff=0)
            away_menu.add_command(
                label="😴 Спать", command=lambda: self._set_away("away_sleep")
            )
            away_menu.add_command(
                label="🛋️ Почиллить", command=lambda: self._set_away("away_chill")
            )
            away_menu.add_command(
                label="🛒 В магазин", command=lambda: self._set_away("away_shop")
            )
            away_menu.add_command(
                label="🚽 В туалет", command=lambda: self._set_away("away_toilet")
            )
            menu.add_cascade(label="Отошёл от компа →", menu=away_menu)
            menu.add_separator()
        if self._poke_level == 3:
            menu.add_command(label="Извиниться", command=self._accept_apology)
            menu.add_separator()
        if self._pomo_running:
            phase_label = {
                "work": "🍅 Работа",
                "break": "☕ Перерыв",
                "long_break": "☕ Длинный перерыв",
            }.get(self._pomo_phase, "")
            menu.add_command(label=f"Помодоро: {phase_label}", state="disabled")
            pause_label = "▶ Продолжить" if self._pomo_paused else "⏸ Пауза"
            menu.add_command(label=pause_label, command=self._pomo_pause_toggle)
            menu.add_command(label="⏹ Остановить помодоро", command=self._pomo_stop)
        else:
            menu.add_command(
                label="🍅 Запустить помодоро (25/5)", command=self._start_pomo
            )
        menu.add_separator()
        menu.add_command(label="📦 Модули", command=self.open_mods_manager)
        menu.add_separator()
        menu.add_command(label="Exit", command=self.root.destroy)
        menu.tk_popup(event.x_root, event.y_root)

    def _check_relationship_absence(self) -> None:
        """При старте: если >24ч без сообщений — уменьшаем уровень отношений."""
        import time

        from services.llm import update_relationship

        data = obsidian.load_relationship()
        last_ts = data.get("last_message_ts", 0.0)
        if last_ts > 0 and (time.time() - last_ts) > 86400:
            update_relationship("absence")

    def _on_stt_ready(self) -> None:
        pass  # STT готова — иконка скрыта, ничего не делаем

    def _set_recording(self, active: bool) -> None:
        """Показать/скрыть иконку микрофона во время записи."""
        state = "normal" if active else "hidden"
        self.canvas.itemconfigure(self._mic_icon, state=state)

    def _on_pomo_btn_click(self, _event: tk.Event) -> None:
        if self._pomo_running:
            self._pomo_pause_toggle()
        else:
            self._start_pomo()

    def _start_pomo(self) -> None:
        self._pomo_running = True
        self._pomo_paused = False
        self._pomo_sessions = 0
        self._pomo_start_work()

    # -- launch date -----------------------------------------------------------

    def _save_launch_date(self) -> None:
        """Сохраняет дату текущего запуска, замечает долгое отсутствие."""
        import json as _json
        from datetime import date, datetime
        from pathlib import Path

        state_path = Path(__file__).parent / "launch_state.json"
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
        state_path.write_text(
            _json.dumps({"last_launch": today}, ensure_ascii=False),
            encoding="utf-8",
        )

    # -- hotkey ----------------------------------------------------------------

    def _register_hotkey(self) -> None:
        """Запускает фоновый поток с собственным message loop для хоткеев.
        ID 1 -- Ctrl+Alt+A: Отошёл/Вернулся
        ID 2 -- Ctrl+Alt+Y: открыть диалог с Юки"""
        import threading as _threading

        MOD_CONTROL = 0x0002
        MOD_ALT = 0x0001
        VK_A = 0x41
        VK_Y = 0x59
        WM_HOTKEY = 0x0312
        root = self.root

        def _dispatch(hotkey_id):
            if hotkey_id == 1:
                if self._away:
                    self._set_back()
                else:
                    self._set_away("away_chill")
            elif hotkey_id == 2:
                self._open_user_dialogue()

        def _hotkey_loop():
            ok1 = ctypes.windll.user32.RegisterHotKey(
                None, 1, MOD_CONTROL | MOD_ALT, VK_A
            )
            ok2 = ctypes.windll.user32.RegisterHotKey(
                None, 2, MOD_CONTROL | MOD_ALT, VK_Y
            )
            log.debug(f"[hotkey] регистрация: A={ok1} Y={ok2}")
            MSG = ctypes.wintypes.MSG()
            while ctypes.windll.user32.GetMessageW(ctypes.byref(MSG), None, 0, 0) != 0:
                if MSG.message == WM_HOTKEY:
                    hid = MSG.wParam
                    root.after(0, lambda i=hid: _dispatch(i))
            ctypes.windll.user32.UnregisterHotKey(None, 1)
            ctypes.windll.user32.UnregisterHotKey(None, 2)

        _threading.Thread(target=_hotkey_loop, daemon=True).start()

    # -- run -------------------------------------------------------------------

    def run(self) -> None:
        """Запускает приложение с обработкой закрытия."""
        import atexit

        # Регистрируем cleanup
        def _cleanup():
            self.ymp_cleanup()
            self.stop_all_sources()

        atexit.register(_cleanup)

        # Обработчик закрытия окна
        def _on_closing():
            _cleanup()
            self.root.destroy()

        self.root.protocol("WM_DELETE_WINDOW", _on_closing)
        self.root.mainloop()
