"""Интерфейс Юки. Запускается через main.py в главном потоке."""
from __future__ import annotations

from contextlib import ExitStack
from client import placement
import logging
import threading
import tkinter as tk
from typing import Optional

from config import (
    TRANSPARENT, SPRITE_HEIGHT, WIN_BUBBLE_H,
    TOUCH_ZONE_HEAD, TOUCH_ZONE_FACE, TOUCH_ZONE_SHOULDERS, TOUCH_ZONE_CHEST,
    TOUCH_TICK_MS, DEBUG_TOUCH_ZONES,
)
from client.audio_player import AudioPlayer
from client.pastimes import Pastimes, LABELS
from ui import sprites
from ui.bubble import SpeechBubble
from mixins.blink_stretch import BlinkStretchMixin

log = logging.getLogger("yuki.frontend")


class FrontendApp(BlinkStretchMixin):
    """
    Интерфейс Юки с прямой связью с BackendApp.

    Рендерит спрайт и bubble, обрабатывает мышь/тач,
    форвардит события на backend.
    """

    def __init__(self, backend_app: Optional[Any] = None, windowed: bool = False) -> None:
        self._backend_app = backend_app
        self._life = None
        self._windowed = windowed
        self._mod_touch_zones: list = []
        self._right_click_x: int = 0
        self._right_click_y: int = 0

        # Tkinter setup
        self.root = tk.Tk()
        self.root.title("Yuki")

        if not self._windowed:
            # Скрываем окно на время инициализации для прозрачного режима
            self.root.withdraw()
            self.root.overrideredirect(False)
            self.root.attributes("-topmost", True)
            self.root.attributes("-transparentcolor", TRANSPARENT)
            self.root.configure(bg=TRANSPARENT)
        else:
            # Обычное окно с рамкой
            self.root.geometry("400x500") # Дефолтный размер для оконного режима
            self.root.configure(bg="#1a1a2e") # Темный фон вместо прозрачности

        sw = sprites.sprite_width()
        win_w = sw + 20
        win_h = SPRITE_HEIGHT + WIN_BUBBLE_H
        _BAR_EXT = 18
        total_w = win_w + _BAR_EXT

        self.win_w = win_w
        self.canvas = tk.Canvas(
            self.root, width=total_w, height=win_h,
            bg=TRANSPARENT, highlightthickness=0,
        )
        self.canvas.pack()

        self._sprite_item = self.canvas.create_image(10, WIN_BUBBLE_H, anchor="nw")
        self._current_photo = None

        # BlinkStretchMixin state
        self._current_emotion = "neutral"
        self._current_shy = "not shy"
        self._current_hands: tuple[str, ...] = ()
        self._sprite_size: Optional[tuple] = None
        self._blink_job: Optional[str] = None
        self._fade_job: Optional[str] = None
        self._stretch_job: Optional[str] = None
        self._stretching = False
        self._stretch_hands: tuple[str, ...] = ()
        self._sleeping = False

        self.bubble = SpeechBubble(self.canvas, win_w, WIN_BUBBLE_H - 40)

        # Таймер Помодоро
        timer_y = WIN_BUBBLE_H - 18
        self._timer_bg = self.canvas.create_rectangle(
            0, timer_y - 14, win_w, timer_y + 6,
            fill="#1a1a2e", outline="#3a3a5e", width=1, state="hidden",
        )
        self._timer_item = self.canvas.create_text(
            win_w // 2, timer_y - 4, text="",
            font=("Segoe UI", 11, "bold"), fill="#FF6B6B", anchor="center",
        )

        # Иконка микрофона (скрыта по умолчанию, показывается при recording)
        _mic_r = 5
        _mic_x = total_w - _mic_r - 4
        _mic_y = WIN_BUBBLE_H + _mic_r + 4
        self._mic_dot = self.canvas.create_oval(
            _mic_x - _mic_r, _mic_y - _mic_r,
            _mic_x + _mic_r, _mic_y + _mic_r,
            fill="#FF3B30", outline="#FF6B60", width=1, state="hidden",
        )
        self._mic_label = self.canvas.create_text(
            _mic_x - _mic_r - 3, _mic_y, text="🎙", font=("Segoe UI", 8),
            anchor="e", state="hidden",
        )

        # Диалоговый ввод
        self._entry_var = tk.StringVar()
        self._entry = tk.Entry(
            self.root, textvariable=self._entry_var,
            font=("Segoe UI", 9), bg="#1a1a2e", fg="#e0e0e0",
            insertbackground="#e0e0e0", relief="flat", bd=0, width=22,
        )
        self._entry.bind("<Return>", self._on_dialogue_submit)
        self._entry.bind("<Escape>", lambda _: self._on_dialogue_cancel())
        self._dialogue_active = False

        # Touch state
        self._touch_zone: str = ""
        self._touch_zone_ticks: int = 0
        self._touch_tick_job: Optional[str] = None

        self._drag_offset = None
        self._overlay_size = (total_w, win_h)
        if not self._windowed:
            self._place_overlay(getattr(backend_app, "overlay_position", None))
            self.canvas.bind("<Shift-Button-1>", self._begin_drag)
            self.canvas.bind("<B1-Motion>", self._move_drag)
            self.canvas.bind("<ButtonRelease-1>", self._end_drag)

        # Привязка событий
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<Enter>", self._on_hover_enter)
        self.canvas.bind("<Leave>", self._on_hover_leave)
        self.canvas.bind("<Motion>", self._on_mouse_motion)

        # Восстановление из таскбара в standby = summon
        self.root.bind("<Map>", self._on_window_restore)

        # Debug zones
        if DEBUG_TOUCH_ZONES:
            self._draw_debug_zones()

        # Инициализируем спрайт
        self._set_emotion_local("neutral", "not shy")

        # Аудиоплеер (TTS стрим от backend)
        self._player = AudioPlayer()
        self._current_speak_id: Optional[str] = None

        # PTT state
        self._ptt_recording = False
        self._ptt_resources = ExitStack()

        # Capability negotiation — заполняется при получении capabilities от backend
        self._active_hooks: set[str] = set()
        self._ptt_started = False       # PTT запускаем только один раз
        self._context_started = False   # context polling запускаем только один раз

        # Presence — активный рендерер или standby
        self._is_active_renderer = True

        self._animation_started = False
        self._ws = _DirectBridge(self, backend_app) if backend_app else None
        self._life = Pastimes(self, WIN_BUBBLE_H) if backend_app else None

        if self._life:
            from ui.live import attach
            attach(self, self._life.props)
        # Финализация окна для OBS и таскбара
        if not self._windowed:
            self.root.deiconify()
            self.root.update_idletasks()
            # Убираем рамки через небольшую паузу, чтобы ОС успела добавить окно в список захвата
            self.root.after(200, lambda: self.root.overrideredirect(True))
        else:
            # В оконном режиме просто обновляем и всё
            self.root.update_idletasks()

    def _draw_debug_zones(self) -> None:
        zones = [TOUCH_ZONE_HEAD, TOUCH_ZONE_FACE, TOUCH_ZONE_SHOULDERS, TOUCH_ZONE_CHEST]
        colors = ["#ff4444", "#ff9900", "#44ff44", "#4488ff"]
        labels = ["head", "face", "shoulders", "chest"]
        for (z_start, z_end), color, label in zip(zones, colors, labels):
            y_top = WIN_BUBBLE_H + z_start
            y_bot = WIN_BUBBLE_H + z_end
            self.canvas.create_line(0, y_top, self.win_w, y_top, fill=color, dash=(4, 2))
            self.canvas.create_line(0, y_bot, self.win_w, y_bot, fill=color, dash=(4, 2))
            self.canvas.create_text(2, y_top + 4, text=label, fill=color,
                                    font=("Segoe UI", 7), anchor="nw")

    # ── WS event handlers ──────────────────────────────────────────────────────

    def _on_ws_message_raw(self, msg: dict) -> None:
        """Принимаем WS сообщения в background thread — диспатчим в Tkinter thread."""
        self.root.after(0, lambda: self._dispatch_ws(msg))

    def _dispatch_ws(self, msg: dict) -> None:
        msg_type = msg.get("type")

        if msg_type == "show_phrase":
            if msg.get("celebrate"):
                from ui.sparkles import celebrate
                celebrate(self.canvas, self.win_w, WIN_BUBBLE_H, msg["celebrate"] == "close")
            self.bubble.show(msg.get("text", ""))
            emotion = msg.get("emotion", "neutral")
            shy = msg.get("shy", "not shy")
            self._set_emotion_local(emotion, shy)

        elif msg_type == "show_phrase2":
            # Показываем вторую фразу после небольшой паузы
            text2 = msg.get("text2", "")
            emotion2 = msg.get("emotion2", "neutral")
            if text2:
                self.root.after(3500, lambda: self.bubble.show(text2))
                self.root.after(3500, lambda: self._set_emotion_local(emotion2, "not shy"))

        elif msg_type == "bubble_hide":
            self.bubble.hide()

        elif msg_type == "set_emotion":
            self._set_emotion_local(msg.get("emotion", "neutral"), msg.get("shy", "not shy"))

        elif msg_type == "timer_update":
            self._handle_timer_update(msg)

        elif msg_type == "sleep_mode":
            self._handle_sleep_mode(msg.get("sleeping", False))

        elif msg_type == "mic_state":
            self._handle_mic_state(msg.get("recording", False))

        elif msg_type == "dialogue_open":
            if "draft" in msg:
                self._entry_var.set(msg["draft"])
            self._show_dialogue_entry()

        elif msg_type == "dialogue_close":
            self._hide_dialogue_entry()

        elif msg_type == "balance_update":
            self._handle_balance_update(msg.get("value", 0.0))

        elif msg_type == "state_sync":
            self._handle_state_sync(msg)

        elif msg_type == "touch_zones":
            self._mod_touch_zones = [
                (z["y_start"], z["y_end"], self._make_zone_callback(z["id"]))
                for z in msg.get("zones", [])
            ]

        elif msg_type == "menu_items":
            items = msg.get("items", [])
            self._show_tk_menu(items)

        elif msg_type == "speak_start":
            speak_id = msg.get("speak_id", "")
            sample_rate = int(msg.get("sample_rate", 24000))
            emotion = msg.get("emotion", "neutral")
            shy = msg.get("shy", "not shy")
            text = msg.get("text", "")
            if self._current_speak_id:
                self._ws.send({"type": "speak_end", "speak_id": self._current_speak_id})
            self._current_speak_id = speak_id
            self._player.start(sample_rate)
            if text:
                self.bubble.show(text)
            self._set_emotion_local(emotion, shy)

        elif msg_type == "voice_cues":
            if self._current_speak_id == msg.get("speak_id"):
                self._player.set_cues(msg["cues"])

        elif msg_type == "voice_word":
            if self._current_speak_id == msg.get("speak_id"):
                from time import monotonic
                self._player.word_at = monotonic()

        elif msg_type == "speak_end":
            speak_id = msg.get("speak_id", "")
            if speak_id and speak_id == self._current_speak_id:
                # Не блокируем Tk, пока звуковая карта дочитывает буфер.
                import time
                deadline = time.monotonic() + 60

                def finish():
                    if self._current_speak_id != speak_id:
                        return
                    if not self._player.drained and time.monotonic() < deadline:
                        self.root.after(40, finish)
                        return
                    self.root.after(220, acknowledge)

                def acknowledge():
                    if self._current_speak_id == speak_id:
                        self._current_speak_id = None
                        self._player.stop()
                        self._ws.send({"type": "speak_end", "speak_id": speak_id})

                finish()

        elif msg_type == "speak_cancel":
            if self._current_speak_id:
                sid = self._current_speak_id
                self._ws.send({"type": "speak_end", "speak_id": sid})
                self._current_speak_id = None
            self._player.stop()

        elif msg_type == "capabilities":
            self._apply_capabilities(msg.get("hooks", []))

        elif msg_type == "dismissed":
            self._enter_standby()

        elif msg_type == "summoned":
            self._leave_standby()

        elif msg_type == "pong":
            pass

    def _make_zone_callback(self, zone_id: int):
        """Создаёт callback для mod touch zone, который шлёт событие на backend."""
        def callback(ticks: int):
            self._ws.send({"type": "touch", "zone": f"mod:{zone_id}", "ticks": ticks})
        return callback

    # ── State sync ─────────────────────────────────────────────────────────────

    def _handle_state_sync(self, msg: dict) -> None:
        emotion = msg.get("emotion", "neutral")
        shy = msg.get("shy", "not shy")
        self._sleeping = msg.get("sleeping", False)
        self._set_emotion_local(emotion, shy)

        pomo_running = msg.get("pomo_running", False)
        if not pomo_running:
            self.canvas.itemconfigure(self._timer_item, text="")
            self.canvas.itemconfigure(self._timer_bg, state="hidden")

    def _handle_timer_update(self, msg: dict) -> None:
        text = msg.get("text", "")
        visible = msg.get("visible", bool(text))
        if visible and text:
            self.canvas.itemconfigure(self._timer_bg, state="normal")
            self.canvas.itemconfigure(self._timer_item, text=text)
        else:
            self.canvas.itemconfigure(self._timer_item, text="")
            self.canvas.itemconfigure(self._timer_bg, state="hidden")

    def _handle_sleep_mode(self, sleeping: bool) -> None:
        self._sleeping = sleeping
        if sleeping:
            self._set_emotion_local("blink", "not shy")
        else:
            self._set_emotion_local("neutral", "not shy")

    def _handle_mic_state(self, recording: bool) -> None:
        """Показывает/скрывает индикатор записи микрофона."""
        if recording and self._life:
            self._life.interrupt()
        state = "normal" if recording else "hidden"
        self.canvas.itemconfigure(self._mic_dot, state=state)
        self.canvas.itemconfigure(self._mic_label, state=state)

    def _handle_balance_update(self, value: float) -> None:
        """Логирует обновление баланса (без UI — личный проект)."""
        log.debug(f"[frontend] баланс обновлён: {value:.2f} руб.")

    # ── Sprite / animation ─────────────────────────────────────────────────────

    def _set_emotion_local(self, emotion: str, shy_level: str) -> None:
        """Устанавливает эмоцию локально (рендерит спрайт)."""
        if self._life:
            self._life.interrupt(restore=False)
        if self._stretching:
            self.root.after_cancel(self._stretch_job)
            self._stretching = False
            self._schedule_stretch()
        if self._sleeping:
            emotion, shy_level = "blink", "not shy"
        self._crossfade(emotion, shy_level, self._pick_pose(emotion))

    def _toggle_beat(self):
        backend = self._backend_app
        backend.beat_off = not backend.beat_off
        if backend.beat_off and self._animator:
            self._animator.audio.stop()
        backend._save_preferences()

    def _toggle_pastimes(self):
        backend = self._backend_app
        backend.pastimes_off = not backend.pastimes_off
        self._life.interrupt()
        backend._save_preferences()

    # ── Menu ───────────────────────────────────────────────────────────────────

    def _show_tk_menu(self, items: list) -> None:
        """Создаёт и показывает tk.Menu из полученного списка items."""
        menu = tk.Menu(self.root, tearoff=0)

        if not self._windowed:
            menu.add_command(label="↘ Вернуть в угол", command=self._reset_position)
            menu.add_command(label="Перемещение · Shift + ЛКМ", state="disabled")
            menu.add_separator()

        if self._life:
            activities = tk.Menu(menu, tearoff=0)
            if not self._life.mode and not self._backend_app.pastimes_off and not self._sleeping:
                activities.add_command(label=self._life.wish_label(), state="disabled")
                activities.add_separator()
            for key, label in LABELS.items():
                activities.add_command(label=label, command=lambda mode=key: self._life.preview(mode),
                                       state="disabled" if self._sleeping or self._life.busy() else "normal")
            activities.add_separator()
            if self._animator:
                label = "Включить кивки под системный звук" if self._backend_app.beat_off else "Отключить кивки под системный звук"
                activities.add_command(label=label, command=self._toggle_beat)
                if self._life.mode == "music":
                    activities.add_command(label="Ритм · " + self._animator.audio.status, state="disabled")
            activities.add_command(label="Закончить занятие", command=self._life.interrupt,
                                   state="normal" if self._life.mode and not self._sleeping else "disabled")
            activities.add_command(label="Включить самостоятельные занятия" if self._backend_app.pastimes_off
                                   else "Отключить самостоятельные занятия", command=self._toggle_pastimes)
            menu.add_cascade(label="Чем заняться?", menu=activities)
        for item in items:
            if item.get("type") == "separator":
                menu.add_separator()
            else:
                label = item.get("label", "")
                action_id = item.get("action_id")
                if action_id:
                    menu.add_command(
                        label=label,
                        command=lambda aid=action_id: self._ws.send(
                            {"type": "menu_action", "action_id": aid}
                        ),
                    )
        # Показываем в позиции right-click (сохранена при клике)
        try:
            menu.tk_popup(self._right_click_x, self._right_click_y)
        except Exception:
            pass

    # ── Mouse / touch events ───────────────────────────────────────────────────

    def _place_overlay(self, xy=None, pointer=None):
        area = placement.work_area(pointer or xy)
        x, y = placement.place(xy, self._overlay_size, area)
        w, h = self._overlay_size
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        return x, y

    def _begin_drag(self, event):
        self._life.interrupt()
        self._cancel_touch()
        self._drag_offset = event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y()
        self.canvas.configure(cursor="fleur")
        return "break"

    def _move_drag(self, event):
        if self._drag_offset is None:
            return
        dx, dy = self._drag_offset
        return self._place_overlay((event.x_root - dx, event.y_root - dy), (event.x_root, event.y_root))

    def _end_drag(self, event):
        if self._drag_offset is None:
            return
        position = self._move_drag(event)
        self._drag_offset = None
        self.canvas.configure(cursor="")
        self._ws.send({"type": "save_position", "position": position})

    def _reset_position(self):
        self._place_overlay()
        self._ws.send({"type": "save_position", "position": None})

    def _on_click(self, event: tk.Event) -> None:
        self._life.interrupt()
        if self._dialogue_active:
            return
        self._ws.send({"type": "click"})

    def _on_right_click(self, event: tk.Event) -> None:
        self._right_click_x = event.x_root
        self._right_click_y = event.y_root
        self._ws.send({"type": "right_click"})

    def _on_hover_enter(self, event: tk.Event) -> None:
        if "hover" in self._active_hooks:
            self._ws.send({"type": "hover_enter"})

    def _on_hover_leave(self, event: tk.Event) -> None:
        if "hover" in self._active_hooks:
            self._ws.send({"type": "hover_leave"})
        self._cancel_touch()

    def _on_mouse_motion(self, event: tk.Event) -> None:
        if self._drag_offset is not None:
            return
        y = event.y - WIN_BUBBLE_H
        zone = self._detect_zone(y)
        if zone != self._touch_zone:
            self._cancel_touch()
            self._touch_zone = zone
            self._touch_zone_ticks = 0
            if zone:
                self._touch_tick()

    def _detect_zone(self, y: int) -> str:
        """Определяет зону касания по Y-координате."""
        if TOUCH_ZONE_HEAD[0] <= y < TOUCH_ZONE_HEAD[1]:
            return "head"
        if TOUCH_ZONE_FACE[0] <= y < TOUCH_ZONE_FACE[1]:
            return "face"
        if TOUCH_ZONE_SHOULDERS[0] <= y < TOUCH_ZONE_SHOULDERS[1]:
            return "shoulders"
        if TOUCH_ZONE_CHEST[0] <= y < TOUCH_ZONE_CHEST[1]:
            return "chest"
        # Mod зоны
        for i, (y_start, y_end, _) in enumerate(self._mod_touch_zones):
            if y_start <= y < y_end:
                return f"mod:{i}"
        return ""

    def _touch_tick(self) -> None:
        if not self._touch_zone:
            return
        self._touch_zone_ticks += 1
        self._ws.send({"type": "touch", "zone": self._touch_zone})
        self._touch_tick_job = self.root.after(TOUCH_TICK_MS, self._touch_tick)

    def _cancel_touch(self) -> None:
        if self._touch_tick_job:
            self.root.after_cancel(self._touch_tick_job)
            self._touch_tick_job = None
        self._touch_zone = ""
        self._touch_zone_ticks = 0

    # ── Dialogue ───────────────────────────────────────────────────────────────

    def _show_dialogue_entry(self) -> None:
        self._life.interrupt()
        self._dialogue_active = True
        x = 10
        y = WIN_BUBBLE_H - 30
        self._entry.place(x=x, y=y)
        self._entry.focus_set()

    def _hide_dialogue_entry(self) -> None:
        self._dialogue_active = False
        self._entry.place_forget()
        self._entry_var.set("")

    def _on_dialogue_submit(self, _event=None) -> None:
        text = self._entry_var.get().strip()
        if not text:
            self._on_dialogue_cancel()
            return
        self._ws.send({"type": "dialogue_submit", "text": text})
        self._hide_dialogue_entry()

    def _on_dialogue_cancel(self) -> None:
        self._ws.send({"type": "dialogue_cancel"})
        self._hide_dialogue_entry()

    # ── WS connection callbacks ────────────────────────────────────────────────

    def _on_ws_binary(self, data: bytes) -> None:
        """Принимаем PCM-чанк в фоновом потоке — кладём в плеер (thread-safe)."""
        self.root.after(0, self._player.push, data)

    # ── Presence (summon / standby) ───────────────────────────────────────────

    def _enter_standby(self) -> None:
        """Юку позвали на другой клиент — уходим в standby: сворачиваем, глушим аудио."""
        log.debug("[frontend] dismissed → standby")
        self._life.interrupt()
        self._is_active_renderer = False
        # Если была активная речь — отправляем подтверждение
        if self._current_speak_id:
            sid = self._current_speak_id
            self._ws.send({"type": "speak_end", "speak_id": sid})
            self._current_speak_id = None
        self._player.stop()
        self.bubble.hide()
        self.root.iconify()  # свернуть в таскбар (не убивать процесс)

    def _leave_standby(self) -> None:
        """Мы снова активный рендерер — показываем окно и синхронизируемся."""
        log.debug("[frontend] summoned → active")
        self._is_active_renderer = True
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def _send_summon(self) -> None:
        """Отправляет summon — забрать Юки на этот клиент."""
        self._ws.send({"type": "summon"})

    def _on_window_restore(self, event: tk.Event) -> None:
        """Пользователь развернул окно из таскбара — если в standby, зовём Юки."""
        if not self._is_active_renderer:
            self._send_summon()

    def _apply_capabilities(self, hooks: list) -> None:
        """Применяет capabilities от backend: обновляет active_hooks и запускает нужные сервисы.

        Может вызываться несколько раз (при reload модов) — сервисы стартуют
        только один раз каждый, даже если capabilities пришли повторно.
        """
        self._active_hooks = set(hooks)
        log.debug(f"[frontend] capabilities: {sorted(self._active_hooks)}")

        if "ptt" in self._active_hooks and not self._ptt_started:
            self._ptt_started = True
            self.root.after(0, self._start_ptt)

        if "context_update" in self._active_hooks and not self._context_started:
            self._context_started = True
            self.root.after(5_000, self._poll_context)

    def _on_ws_connected(self) -> None:
        log.debug("[frontend] подключён к backend")
        # blink + stretch запускаем только один раз (не дублируем при реконнекте)
        if not self._animation_started:
            self._animation_started = True
            self._life.start()
            if not self._animator:
                self.root.after(3000, self._schedule_blink)
            self.root.after(10_000, self._schedule_stretch)
            # PTT и context_update стартуют в _apply_capabilities после получения capabilities

    def _on_ws_disconnected(self) -> None:
        log.debug("[frontend] отключён от backend — ожидание реконнекта")
        # Очищаем состояние при разрыве
        if self._current_speak_id:
            self._current_speak_id = None
        self._player.stop()

    # ── PTT (push-to-talk) ────────────────────────────────────────────────────

    def _start_ptt(self) -> None:
        """Инициализирует PTT: Ctrl+Space → запись → send audio_ptt."""
        try:
            import keyboard
            import sounddevice as sd
            import numpy as np

            _RATE = 16000
            _buf: list = []

            def _sd_callback(indata, frames, t, status):
                if self._ptt_recording:
                    _buf.append((indata[:, 0] * 32767).astype(np.int16).copy())

            stream = sd.InputStream(
                samplerate=_RATE, channels=1,
                dtype="float32", callback=_sd_callback,
            )
            self._ptt_resources.callback(stream.close)
            stream.start()

            def _on_press(e):
                if keyboard.is_pressed("ctrl") and not self._ptt_recording:
                    self._ptt_recording = True
                    _buf.clear()
                    self.root.after(0, lambda: self._handle_mic_state(True))
                    self._ws.send({"type": "mic_state", "recording": True})

            def _on_release(e):
                if self._ptt_recording:
                    self._ptt_recording = False
                    self.root.after(0, lambda: self._handle_mic_state(False))
                    self._ws.send({"type": "mic_state", "recording": False})
                    buf_copy = _buf[:]
                    _buf.clear()
                    if buf_copy:
                        threading.Thread(
                            target=self._send_ptt_audio,
                            args=(buf_copy, _RATE),
                            daemon=True,
                        ).start()

            def _on_space(event):
                if event.event_type == keyboard.KEY_DOWN:
                    _on_press(event)
                elif event.event_type == keyboard.KEY_UP:
                    _on_release(event)

            self._ptt_resources.callback(keyboard.hook_key("space", _on_space, suppress=False))
            log.debug("[frontend] PTT инициализирован (Ctrl+Space)")
        except Exception as e:
            self._stop_ptt()
            log.debug(f"[frontend] PTT недоступен: {e}")

    def _stop_ptt(self) -> None:
        self._ptt_recording = False
        self._ptt_started = False
        try:
            self._ptt_resources.close()
        except Exception as exc:
            log.debug(f"[frontend] Ошибка отключения микрофона: {exc}")

    def _send_ptt_audio(self, frames: list, rate: int) -> None:
        """Упаковывает записанные фреймы в WAV и шлёт на backend."""
        try:
            import base64
            import io
            import wave
            import numpy as np

            audio = np.concatenate(frames).astype(np.int16)
            rms = float(np.sqrt(np.mean(audio.astype(np.float32) ** 2) / (32767 ** 2)))
            if rms < 0.003:
                log.debug("[frontend] PTT — слишком тихо, пропускаем")
                return

            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(rate)
                wf.writeframes(audio.tobytes())

            wav_b64 = base64.b64encode(buf.getvalue()).decode()
            dur = round(len(audio) / rate, 2)
            self._ws.send({"type": "audio_ptt", "wav_b64": wav_b64, "duration_sec": dur})
            log.debug(f"[frontend] PTT отправлено: {dur}s, rms={rms:.4f}")
        except Exception as e:
            log.debug(f"[frontend] _send_ptt_audio ошибка: {e}")

    # ── Window context polling ────────────────────────────────────────────────

    def _poll_context(self) -> None:
        """Опрашивает активное окно каждые 10 сек и шлёт context_update на backend."""
        try:
            from core.window_utils import get_foreground_info, get_window_minutes
            title, exe = get_foreground_info()
            minutes = get_window_minutes(title, exe)
            self._ws.send({
                "type": "context_update",
                "title": title,
                "exe": exe,
                "minutes": minutes,
            })
        except Exception as e:
            log.debug(f"[frontend] _poll_context ошибка: {e}")
        self.root.after(10_000, self._poll_context)

    # ── Overrides для BlinkStretchMixin ────────────────────────────────────────

    # BlinkStretchMixin использует self.root.after() — это работает т.к.
    # мы в Tkinter-режиме и self.root — настоящий tk.Tk()
    # Единственный override: after_cancel

    # ── Run ────────────────────────────────────────────────────────────────────

    def run(self) -> None:
        if self._ws:
            self._ws.start()
        try:
            self.root.mainloop()
        finally:
            self._stop_ptt()
            self._player.stop()
            if self._ws:
                self._ws.stop()


class _DirectBridge:
    """Мост для прямой связи Frontend <-> Backend без WebSocket."""

    def __init__(self, frontend: FrontendApp, backend: Any) -> None:
        self.frontend = frontend
        self.backend = backend

    def start(self) -> None:
        # Привязываем коллбеки бэкенда к фронтенду
        self.backend.on_message = self.frontend._on_ws_message_raw
        self.backend.on_binary = self.frontend._on_ws_binary
        # Имитируем подключение
        self.frontend._on_ws_connected()
        # Синхронизируем начальное состояние
        state = {
            "type": "state_sync",
            "away": getattr(self.backend, "_away", False),
            "sleeping": getattr(self.backend, "_sleeping", False),
            "pomo_running": getattr(self.backend, "_pomo_running", False),
            "pomo_phase": getattr(self.backend, "_pomo_phase", "idle"),
            "pomo_remaining": getattr(self.backend, "_pomo_remaining", 0),
            "emotion": getattr(self.backend, "_current_emotion", "neutral"),
            "shy": getattr(self.backend, "_current_shy", "not shy"),
        }
        self.frontend._on_ws_message_raw(state)
        # Отправляем зоны касания
        zones = getattr(self.backend, "_mod_touch_zones", [])
        if zones:
            self.frontend._on_ws_message_raw({
                "type": "touch_zones",
                "zones": [
                    {"id": i, "y_start": y_start, "y_end": y_end}
                    for i, (y_start, y_end, _) in enumerate(zones)
                ]
            })
        # Отправляем capabilities
        self.frontend._on_ws_message_raw({
            "type": "capabilities",
            "hooks": self.backend.get_frontend_capabilities()
        })

    def stop(self) -> None:
        try:
            if self.frontend._animator:
                self.frontend._animator.stop()
            self.frontend._life.close()
        except tk.TclError:
            pass  # Tk уже закрыл окно
        self.backend.on_message = None
        self.backend.on_binary = None

    def send(self, msg: dict) -> None:
        """Отправляет сообщение от фронтенда бэкенду."""
        msg_type = msg.get("type")
        log.debug(f"[bridge] отправка: {msg_type}")

        if msg_type == "save_position":
            self.backend.overlay_position = msg["position"]
            self.backend._save_preferences()
        elif msg_type == "click":
            self.backend._on_click_from_ws()
        elif msg_type == "right_click":
            # Имитируем сбор меню
            from core.mods_loader import FakeMenu
            fake_menu = FakeMenu()
            # Встроенные пункты (упрощённо)
            import time
            quiet = self.backend._quiet_until > time.monotonic()
            from ui.vision import preview
            from ui import journal, topics, projects
            built_in = [
                {"label": "💬 Написать Юки", "action_id": "_chat"},
                {"label": "🔊 Включить голос" if self.backend.muted else "🔇 Только текст",
                 "action_id": "_voice"},
                {"label": "🌸 Мой день и эмоции", "action_id": "_journal"},
                {"label": "✦ Дневник проектов", "action_id": "_projects"},
                {"label": "📖 О чём мы говорили", "action_id": "_topics"},
                {"label": "👁 Показать область экрана…", "action_id": "_vision"},
                {"label": "Отключить автоснимки беседы" if self.backend.auto_vision
                 else "Включить автоснимки беседы", "action_id": "_auto_vision"},
                {"label": "📻 Выключить эфир" if self.backend.radio.enabled else "📻 Включить Юки Radio",
                 "action_id": "_radio"},
                {"label": "🎧 Что играет?", "action_id": "_track"},
                {"label": "💬 Вернуть реплики" if quiet else "🤫 Пауза реплик на 30 минут",
                 "action_id": "_quiet"},
                {"type": "separator"},
                {"label": "💤 Отошёл / Вернулся", "action_id": "_builtin_away_toggle"},
                *self._pomo_menu(),
                {"type": "separator"},
                {"label": "🔧 Менеджер модов", "action_id": "_builtin_mods_manager"},
            ]
            self._menu_callbacks = {
                "_voice": self.backend._toggle_voice,
                "_chat": self.backend._open_user_dialogue,
                "_journal": lambda: journal.show(self.frontend.root),
                "_projects": lambda: projects.show(self.frontend.root, self.backend),
                "_topics": lambda: topics.show(self.frontend.root, self.backend),
                "_exit": self.frontend.root.destroy,
                "_vision": lambda: self.frontend.root.after(
                    250, lambda: preview(self.frontend.root, self.backend._vision_comment)),
                "_auto_vision": self.backend._toggle_vision,
                "_radio": self.backend._toggle_radio,
                "_track": lambda: self.backend._radio_announce(manual=True),
                "_quiet": self.backend._toggle_quiet,
                "_builtin_away_toggle": lambda: self._builtin_action("_builtin_away_toggle"),
                "_custom_pomo": self._custom_pomo,
                "_builtin_pomo_start": lambda: self._builtin_action("_builtin_pomo_start"),
                "_builtin_pomo_pause": lambda: self._builtin_action("_builtin_pomo_pause"),
                "_builtin_pomo_stop": lambda: self._builtin_action("_builtin_pomo_stop"),
                "_builtin_mods_manager": lambda: self.backend.open_mods_manager(),
            }
            hook_registry = getattr(self.backend, "_hook_registry", None)
            if hook_registry:
                hook_registry.fire("right_click_menu", menu=fake_menu)
                self._menu_callbacks.update(fake_menu.get_callbacks())

            items = built_in + fake_menu.get_items() + [
                {"type": "separator"}, {"label": "Закрыть Юки", "action_id": "_exit"},
            ]
            self.frontend._on_ws_message_raw({"type": "menu_items", "items": items})
        elif msg_type == "menu_action":
            action_id = msg.get("action_id")
            cb = getattr(self, "_menu_callbacks", {}).get(action_id)
            if cb:
                cb()
        elif msg_type == "touch":
            self.backend._trigger_touch_from_ws(msg.get("zone", ""), msg.get("ticks", 1))
        elif msg_type == "dialogue_submit":
            self.backend._on_dialogue_submit_text(msg.get("text", ""))
        elif msg_type == "dialogue_cancel":
            if hasattr(self.backend, "_dialogue_cancel"):
                self.backend._dialogue_cancel()
        elif msg_type == "speak_end":
            sid = msg.get("speak_id")
            self.backend.root.after(0, lambda: self.backend._on_speak_end(sid))
        elif msg_type == "audio_ptt":
            self.backend._on_audio_ptt(msg.get("wav_b64"), msg.get("duration_sec", 0))
        elif msg_type == "context_update":
            self.backend._on_context_update(msg.get("title"), msg.get("exe"), msg.get("minutes", 0))
        elif msg_type == "hover_enter":
            self.backend._on_hover_enter_from_ws()
        elif msg_type == "hover_leave":
            self.backend._on_hover_leave_from_ws()
        elif msg_type == "summon":
            pass # В монолите не нужно

    def _pomo_menu(self):
        if not self.backend._pomo_running:
            return [
                {"label": "🍅 Помодоро · 25 мин", "action_id": "_builtin_pomo_start"},
                {"label": "Свой интервал…", "action_id": "_custom_pomo"},
            ]
        items = []
        if self.backend._pomo_remaining:
            label = "▶ Продолжить" if self.backend._pomo_paused else "⏸ Пауза"
            items.append({"label": label, "action_id": "_builtin_pomo_pause"})
        items.append({"label": "⏹ Завершить помодоро", "action_id": "_builtin_pomo_stop"})
        return items

    def _custom_pomo(self):
        from tkinter.simpledialog import askinteger
        minutes = askinteger("Юки · Помодоро", "Сколько минут работаем до перерыва?",
                             parent=self.frontend.root, initialvalue=25, minvalue=1, maxvalue=180)
        if minutes:
            self.backend._start_pomo(minutes)

    def _builtin_action(self, action_id: str) -> None:
        if action_id == "_builtin_away_toggle":
            if getattr(self.backend, "_away", False):
                self.backend._set_back()
            else:
                self.backend._set_away("menu")
        elif action_id == "_builtin_pomo_start":
            self.backend._start_pomo()
        elif action_id == "_builtin_pomo_pause":
            self.backend._pomo_pause_toggle()
        elif action_id == "_builtin_pomo_stop":
            self.backend._pomo_stop()


def run_frontend(backend_app: Optional[Any] = None, windowed: bool = False) -> None:
    """Entry point для запуска фронтенда."""
    app = FrontendApp(backend_app=backend_app, windowed=windowed)
    app.run()
