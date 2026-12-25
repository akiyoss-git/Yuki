from __future__ import annotations

import random
import math
import time

from services import obsidian
from services.llm import generate_phrase
from core.window_utils import get_foreground_info, detect_context
from core import log
from config import (
    POMODORO_WORK_SEC, POMODORO_BREAK_SEC, POMODORO_LONG_SEC, POMODORO_LONG_EVERY,
    GAME_CHECK_MIN, GAME_CHECK_MAX,
    TIMER_WORK_COLOR, TIMER_BREAK_COLOR,
    POMODORO_PHRASES, GAMING_DURING_WORK,
)


class PomoMixin:
    def _pomo_start_work(self) -> None:
        project = self.continuity.projects.current()
        self._pomo_project = project["id"] if project else None
        self._pomo_phase     = "work"
        self._pomo_remaining = self._work_seconds
        text, emotion = POMODORO_PHRASES["work_start"]
        self._show_phrase(text, emotion)
        self._begin_countdown()
        self._schedule_game_check()

    def _pomo_start_break(self) -> None:
        long = (self._pomo_sessions % POMODORO_LONG_EVERY == 0)
        self._pomo_phase     = "long_break" if long else "break"
        self._pomo_remaining = POMODORO_LONG_SEC if long else POMODORO_BREAK_SEC
        key  = "long_start" if long else "break_start"
        text, emotion = POMODORO_PHRASES[key]
        self._show_phrase(text, emotion, "shy")
        self._cancel_game_check()
        self._begin_countdown()

    def _begin_countdown(self):
        self._pomo_deadline = time.monotonic() + self._pomo_remaining
        self._update_timer_label()
        self._schedule_pomo(1000, self._pomo_tick)

    def _schedule_pomo(self, delay, callback):
        generation = self._pomo_generation

        def run():
            if self._pomo_running and generation == self._pomo_generation:
                callback()

        self._pomo_tick_job = self._sched.after(delay, run)

    def _pomo_tick(self) -> None:
        if not self._pomo_running or self._pomo_paused:
            return
        left = self._pomo_deadline - time.monotonic()
        self._pomo_remaining = max(0, math.ceil(left))
        self._update_timer_label()
        if self._pomo_remaining:
            delay = max(1, math.ceil((left - self._pomo_remaining + 1) * 1000))
            self._schedule_pomo(delay, self._pomo_tick)
            return
        if self._pomo_phase == "work":
            self._cancel_game_check()
            self._pomo_sessions += 1
            self._pomo_today += 1
            obsidian.save_pomo_today(self._pomo_today)
            self.continuity.focus_completed(self._work_seconds // 60, self._pomo_project)
            self._show_phrase(*POMODORO_PHRASES["work_end"])
            self._schedule_pomo(5500, self._pomo_start_break)
        else:
            self._show_phrase(*POMODORO_PHRASES["break_end"])
            self._schedule_pomo(5500, self._pomo_start_work)

    def _update_timer_label(self) -> None:
        if not self._pomo_running:
            self.canvas.itemconfigure(self._timer_item, text="")
            self.canvas.itemconfigure(self._timer_bg, state="hidden")
            return
        mins = self._pomo_remaining // 60
        secs = self._pomo_remaining % 60
        if self._pomo_phase == "work":
            icon, color = ("🍅", TIMER_WORK_COLOR)
        else:
            icon, color = ("☕", TIMER_BREAK_COLOR)
        pause_mark = " ⏸" if self._pomo_paused else ""
        self.canvas.itemconfigure(self._timer_bg, state="normal")
        self.canvas.itemconfigure(
            self._timer_item,
            text=f"{icon} {mins:02d}:{secs:02d}{pause_mark}",
            fill=color,
        )

    def _pomo_pause_toggle(self) -> None:
        if not self._pomo_running or not self._pomo_remaining:
            return
        self._pomo_generation += 1
        self._pomo_paused = not self._pomo_paused
        if self._pomo_paused:
            self._sched.cancel(self._pomo_tick_job)
            self._pomo_tick_job = None
            self._cancel_game_check()
            self._pomo_left = max(0, self._pomo_deadline - time.monotonic())
            self._update_timer_label()
        else:
            self._pomo_deadline = time.monotonic() + self._pomo_left
            if self._pomo_phase == "work":
                self._schedule_game_check()
            self._pomo_tick()

    def _pomo_stop(self) -> None:
        self._pomo_generation += 1
        self._pomo_running = False
        self._pomo_paused = False
        if self._pomo_tick_job:
            self._sched.cancel(self._pomo_tick_job)
            self._pomo_tick_job = None
        self._cancel_game_check()
        self._pomo_phase = "idle"
        self._pomo_sessions = self._pomo_remaining = 0
        self._update_timer_label()

    def _schedule_game_check(self) -> None:
        delay = random.randint(GAME_CHECK_MIN, GAME_CHECK_MAX)
        self._game_check_job = self._sched.after(delay, self._check_gaming)

    def _cancel_game_check(self) -> None:
        if self._game_check_job:
            self._sched.cancel(self._game_check_job)
            self._game_check_job = None

    def _check_gaming(self) -> None:
        if not self._pomo_running or self._pomo_paused or self._pomo_phase != "work":
            return
        title, exe = get_foreground_info()
        context    = detect_context(title, exe)
        log.debug(f"[pomo check] title={title!r} exe={exe!r} context={context}")
        if context == "distracted":
            def _on_llm(text, emotion, text2, emotion2):
                if text is None:
                    t, e = random.choice(GAMING_DURING_WORK)
                    self._sched.after(0, lambda: self._show_phrase(t, e))
                else:
                    self._sched.after(0, lambda: self._show_phrase(text, emotion or "angry"))
            generate_phrase("distracted", _on_llm,
                            window_title=title, window_exe=exe)
        self._schedule_game_check()
