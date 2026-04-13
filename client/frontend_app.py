"""
FrontendApp — тонкий Tkinter-клиент для Yuki.

Получает события от backend'а через WebSocket и рендерит UI.
Отправляет действия пользователя (тач, клик, диалог) обратно на backend.

Запуск:
  python frontend.py ws://host:7532/ws

  Или через app_combined.py (backend + frontend в одном процессе).

Для Android: аналогичный клиент на нативном Android реализует тот же WS-протокол.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import logging
import queue
import threading
import tkinter as tk
from typing import Optional

from client.ws_client import WSClient
from config import (
    TRANSPARENT, SPRITE_HEIGHT, WIN_BUBBLE_H,
    TOUCH_ZONE_HEAD, TOUCH_ZONE_FACE, TOUCH_ZONE_SHOULDERS, TOUCH_ZONE_CHEST,
    TOUCH_TICK_MS, DEBUG_TOUCH_ZONES,
)
from ui import sprites
from ui.bubble import SpeechBubble
from mixins.blink_stretch import BlinkStretchMixin

log = logging.getLogger("yuki.frontend")


# ---------------------------------------------------------------------------
# _AudioPlayer — стримит float32 PCM в sounddevice.OutputStream
# ---------------------------------------------------------------------------

class _AudioPlayer:
    """Принимает float32 PCM chunks и воспроизводит их в реальном времени."""

    def __init__(self) -> None:
        self._q: queue.Queue = queue.Queue(maxsize=300)
        self._stream = None
        self._active = False

    def start(self, sample_rate: int = 24000) -> None:
        """Запускает sounddevice.OutputStream с callback-буфером."""
        self.stop()
        self._active = True
        try:
            import sounddevice as sd
            import numpy as np

            def _cb(outdata, frames, t, status):
                try:
                    chunk = self._q.get_nowait()
                    n = len(chunk)
                    if n >= frames:
                        outdata[:, 0] = chunk[:frames]
                    else:
                        outdata[:n, 0] = chunk
                        outdata[n:, 0] = 0.0
                except queue.Empty:
                    outdata[:] = 0.0

            self._stream = sd.OutputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                callback=_cb,
            )
            self._stream.start()
        except Exception as e:
            log.debug(f"[audio] OutputStream ошибка: {e}")
            self._active = False

    def push(self, data: bytes) -> None:
        """Принимает float32 bytes (из WS binary frame) и кладёт в очередь."""
        if not self._active:
            return
        if len(data) % 4 != 0:
            log.warning(f"[audio] невалидный PCM-чанк: {len(data)} байт (не кратно 4), пропускаем")
            return
        try:
            import numpy as np
            chunk = np.frombuffer(data, dtype=np.float32)
            # Делим на небольшие блоки чтобы не переполнять очередь
            block = 2048
            for i in range(0, len(chunk), block):
                try:
                    self._q.put_nowait(chunk[i:i + block])
                except queue.Full:
                    pass  # дропаем если отстаём
        except Exception as e:
            log.debug(f"[audio] push ошибка: {e}")

    def stop(self) -> None:
        """Останавливает воспроизведение и очищает буфер."""
        self._active = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        # Очищаем очередь
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break


class FrontendApp(BlinkStretchMixin):
    """
    Tkinter-фронтенд Юки, управляемый через WebSocket.

    Рендерит спрайт и bubble, обрабатывает мышь/тач,
    форвардит события на backend.
    """

    def __init__(self, ws_url: str = "ws://localhost:7532/ws") -> None:
        self._ws_url = ws_url
        self._mod_touch_zones: list = []  # получаем от backend
        self._right_click_x: int = 0
        self._right_click_y: int = 0

        # Tkinter setup
        self.root = tk.Tk()
        self.root.title("Yuki")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-transparentcolor", TRANSPARENT)
        self.root.configure(bg=TRANSPARENT)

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

        # Позиционирование окна
        try:
            work_area = ctypes.wintypes.RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work_area), 0)
            x = work_area.right - total_w - 10
            y = work_area.bottom - win_h
        except Exception:
            log.warning("[frontend] не удалось получить рабочую область экрана, используем fallback")
            x = self.root.winfo_screenwidth() - total_w - 10
            y = self.root.winfo_screenheight() - win_h - 40
        self.root.geometry(f"{total_w}x{win_h}+{x}+{y}")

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
        self._player = _AudioPlayer()
        self._current_speak_id: Optional[str] = None

        # PTT state
        self._ptt_recording = False
        self._ptt_buf: list = []

        # Состояния, используемые BlinkStretchMixin
        self._away: bool = False
        self._llm_busy: bool = False

        # Capability negotiation — заполняется при получении capabilities от backend
        self._active_hooks: set[str] = set()
        self._ptt_started = False       # PTT запускаем только один раз
        self._context_started = False   # context polling запускаем только один раз

        # Presence — активный рендерер или standby
        self._is_active_renderer = True  # до первого capabilities считаем себя активными

        # Disconnect overlay
        self._disconnect_overlay_id: Optional[int] = None

        # WS клиент
        self._animation_started = False  # защита от дублирования при реконнекте

        self._ws = WSClient(
            ws_url,
            on_message=self._on_ws_message_raw,
            on_connect=self._on_ws_connected,
            on_disconnect=self._on_ws_disconnected,
            on_binary=self._on_ws_binary,
        )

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
        try:
            self._dispatch_ws_inner(msg)
        except Exception:
            log.exception(f"[frontend] ошибка обработки сообщения type={msg.get('type')!r}")

    def _dispatch_ws_inner(self, msg: dict) -> None:
        msg_type = msg.get("type")

        if msg_type == "show_phrase":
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
            self._current_speak_id = speak_id
            self._player.stop()
            self._player.start(sample_rate)
            if text:
                self.bubble.show(text)
            self._set_emotion_local(emotion, shy)

        elif msg_type == "speak_end":
            speak_id = msg.get("speak_id", "")
            if speak_id and speak_id == self._current_speak_id:
                # Ждём немного чтобы буфер доиграл, затем сообщаем backend
                def _ack():
                    self._ws.send({"type": "speak_end", "speak_id": speak_id})
                self.root.after(300, _ack)

        elif msg_type == "speak_cancel":
            self._player.stop()
            if self._current_speak_id:
                sid = self._current_speak_id
                self._ws.send({"type": "speak_end", "speak_id": sid})
            self._current_speak_id = None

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
        self._set_emotion_local(emotion, shy)

        sleeping = msg.get("sleeping", False)
        self._handle_sleep_mode(sleeping)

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
            self._set_emotion_local("sleepy", "not shy")
        else:
            self._set_emotion_local("neutral", "not shy")

    def _handle_mic_state(self, recording: bool) -> None:
        """Показывает/скрывает индикатор записи микрофона."""
        state = "normal" if recording else "hidden"
        self.canvas.itemconfigure(self._mic_dot, state=state)
        self.canvas.itemconfigure(self._mic_label, state=state)

    def _handle_balance_update(self, value: float) -> None:
        """Логирует обновление баланса (без UI — личный проект)."""
        log.debug(f"[frontend] баланс обновлён: {value:.2f} руб.")

    # ── Sprite / animation ─────────────────────────────────────────────────────

    def _set_emotion_local(self, emotion: str, shy_level: str) -> None:
        """Устанавливает эмоцию локально (рендерит спрайт)."""
        new_hands = self._pick_pose(emotion)
        if not self._stretching:
            self._crossfade(emotion, shy_level, new_hands)
        else:
            self._current_emotion = emotion
            self._current_shy = shy_level
            self._current_hands = new_hands

    # ── Menu ───────────────────────────────────────────────────────────────────

    def _show_tk_menu(self, items: list) -> None:
        """Создаёт и показывает tk.Menu из полученного списка items."""
        menu = tk.Menu(self.root, tearoff=0)

        # Пункт "Позвать Юки" — всегда виден; в standby это основное действие
        if self._is_active_renderer:
            menu.add_command(label="📍 Юки здесь (активна)", state="disabled")
        else:
            menu.add_command(label="📍 Позвать Юки сюда", command=self._send_summon)
        menu.add_separator()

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

    def _on_click(self, event: tk.Event) -> None:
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
        if text:
            self._ws.send({"type": "dialogue_submit", "text": text})
        self._hide_dialogue_entry()

    def _on_dialogue_cancel(self) -> None:
        self._ws.send({"type": "dialogue_cancel"})
        self._hide_dialogue_entry()

    # ── WS connection callbacks ────────────────────────────────────────────────

    def _on_ws_binary(self, data: bytes) -> None:
        """Принимаем PCM-чанк в фоновом потоке — кладём в плеер (thread-safe)."""
        self._player.push(data)

    # ── Presence (summon / standby) ───────────────────────────────────────────

    def _enter_standby(self) -> None:
        """Юку позвали на другой клиент — уходим в standby: сворачиваем, глушим аудио."""
        log.debug("[frontend] dismissed → standby")
        self._is_active_renderer = False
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
        self.root.after(0, self._hide_disconnect_overlay)
        # blink + stretch запускаем только один раз (не дублируем при реконнекте)
        if not self._animation_started:
            self._animation_started = True
            self.root.after(3000, self._schedule_blink)
            self.root.after(10_000, self._schedule_stretch)
            # PTT и context_update стартуют в _apply_capabilities после получения capabilities

    def _on_ws_disconnected(self) -> None:
        log.debug("[frontend] отключён от backend — ожидание реконнекта")
        self._player.stop()
        self.root.after(0, self._show_disconnect_overlay)

    def _show_disconnect_overlay(self) -> None:
        if self._disconnect_overlay_id is not None:
            return
        cx = self.win_w // 2
        cy = WIN_BUBBLE_H + SPRITE_HEIGHT // 2
        self._disconnect_overlay_id = self.canvas.create_text(
            cx, cy,
            text="переподключение...",
            fill="#aaaaaa",
            font=("Segoe UI", 9),
            tags="disconnect_overlay",
        )

    def _hide_disconnect_overlay(self) -> None:
        self.canvas.delete("disconnect_overlay")
        self._disconnect_overlay_id = None

    # ── PTT (push-to-talk) ────────────────────────────────────────────────────

    def _start_ptt(self) -> None:
        """Инициализирует PTT: Ctrl+Space → запись → send audio_ptt."""
        try:
            import keyboard
            import sounddevice as sd
            import numpy as np

            _RATE = 16000
            _buf: list = []
            _stream_ref: list = [None]

            def _sd_callback(indata, frames, t, status):
                if self._ptt_recording:
                    _buf.append((indata[:, 0] * 32767).astype(np.int16).copy())

            stream = sd.InputStream(
                samplerate=_RATE, channels=1,
                dtype="float32", callback=_sd_callback,
            )
            stream.start()
            _stream_ref[0] = stream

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

            keyboard.on_press_key("space", _on_press, suppress=False)
            keyboard.on_release_key("space", _on_release, suppress=False)
            log.debug("[frontend] PTT инициализирован (Ctrl+Space)")
        except Exception as e:
            log.debug(f"[frontend] PTT недоступен: {e}")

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
            chunk_sec = 0.08
            dur = round(len(frames) * chunk_sec, 2)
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
        self._ws.start()
        self.root.mainloop()
        self._ws.stop()


def run_frontend(ws_url: str = "ws://localhost:7532/ws") -> None:
    """Entry point для запуска фронтенда."""
    app = FrontendApp(ws_url=ws_url)
    app.run()
