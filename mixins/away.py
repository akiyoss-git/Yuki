from __future__ import annotations

import random
import time
from datetime import datetime

from services import tg_bot
from services.llm import generate_phrase
from services import morning_greetings as morning_service
from core import log
from config import (
    SHY_EMOTIONS,
    TG_QUIET_START, TG_QUIET_END, TG_AWAY_NOTIFY_MIN,
    TG_IDLE_MIN_MS, TG_IDLE_MAX_MS,
    AWAY_SHORT_MIN, AWAY_MEDIUM_MIN, AWAY_LONG_MIN,
    BUBBLE_DURATION_MS,
    MORNING_GREET_MIN_MS, MORNING_GREET_MAX_MS,
)


class AwayMixin:
    def _tg_is_quiet_time(self) -> bool:
        h = datetime.now().hour
        if TG_QUIET_START == 0:
            return h < TG_QUIET_END
        return h >= TG_QUIET_START or h < TG_QUIET_END

    def _schedule_tg_away_notify(self) -> None:
        """Запускает таймер: если Саша не вернулся за TG_AWAY_NOTIFY_MIN -- написать."""
        if self._tg_notify_job:
            self.root.after_cancel(self._tg_notify_job)
        delay_ms = TG_AWAY_NOTIFY_MIN * 60_000
        self._tg_notify_job = self.root.after(delay_ms, self._tg_away_notify)

    def _cancel_tg_away_notify(self) -> None:
        if self._tg_notify_job:
            self.root.after_cancel(self._tg_notify_job)
            self._tg_notify_job = None

    def _tg_away_notify(self) -> None:
        """Юки пишет в Telegram если долго нет -- и не ночь."""
        self._tg_notify_job = None
        if not self._away or self._tg_is_quiet_time() or self._sleeping:
            return
        if self._llm_busy:
            return
        self._llm_busy = True

        def _cb(phrase, emotion, _t2, _e2):
            self._llm_busy = False
            result = phrase or "Ты там живой?"
            tg_bot.send_message(result.replace("\n", " "))

        generate_phrase("return_very_long", _cb)

    def _schedule_idle_tg(self) -> None:
        if self._idle_tg_job:
            self.root.after_cancel(self._idle_tg_job)
        delay = random.randint(TG_IDLE_MIN_MS, TG_IDLE_MAX_MS)
        self._idle_tg_job = self.root.after(delay, self._send_idle_tg)

    def _send_idle_tg(self) -> None:
        self._idle_tg_job = None
        if not self._away or self._tg_is_quiet_time() or self._sleeping or not tg_bot.get_chat_id():
            return
        def _cb(phrase, emotion, _t2, _e2):
            if phrase:
                tg_bot.send_message(phrase.replace("\n", " "), emotion=emotion or "neutral")
        generate_phrase("tg_idle", _cb)
        self._schedule_idle_tg()  # планируем следующее

    def _set_away(self, reason_context: str = "") -> None:
        if self._sleep_start_job:
            self.root.after_cancel(self._sleep_start_job)
            self._sleep_start_job = None
        self._away       = True
        self._away_since = time.monotonic()
        session = self._away_since
        self._schedule_tg_away_notify()
        self._schedule_idle_tg()
        if not reason_context:
            self.bubble.hide(cancel=True)
            self._set_emotion("neutral", "not shy")
            return
        self._llm_busy = True

        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            if session != self._away_since or not self._away:
                return
            em  = emotion or "deadpan"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            phrase = text if text else "Иди уже."
            self.root.after(0, lambda: self._show_phrase(phrase, em, shy))
            if reason_context == "away_sleep":
                from datetime import timedelta
                now = datetime.now()
                if self._tg_is_quiet_time():
                    sleep_delay = BUBBLE_DURATION_MS + 500
                else:
                    if TG_QUIET_START == 0:
                        quiet_start = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
                    else:
                        quiet_start = now.replace(hour=TG_QUIET_START, minute=0, second=0, microsecond=0)
                        if now >= quiet_start:
                            quiet_start += timedelta(days=1)
                    sleep_delay = int((quiet_start - now).total_seconds() * 1000)
                self._sleep_start_job = self.root.after(sleep_delay, self._enter_sleep_mode)

        generate_phrase(reason_context, _cb)

    def _set_back(self) -> None:
        self._cancel_tg_away_notify()
        if self._idle_tg_job:
            self.root.after_cancel(self._idle_tg_job)
            self._idle_tg_job = None
        if self._sleep_wakeup_job:
            self.root.after_cancel(self._sleep_wakeup_job)
            self._sleep_wakeup_job = None
        if self._morning_greet_job:
            self.root.after_cancel(self._morning_greet_job)
            self._morning_greet_job = None
        if self._sleep_start_job:
            self.root.after_cancel(self._sleep_start_job)
            self._sleep_start_job = None
        was_sleeping         = self._sleeping
        tg_messages          = list(self._sleeping_tg_messages)
        self._sleeping       = False
        if was_sleeping:
            self._current_emotion = "neutral"
            self._broadcast({"type": "sleep_mode", "sleeping": False})
        self._sleeping_tg_messages = []
        away_minutes = 0
        if self._away_since is not None:
            away_minutes = int((time.monotonic() - self._away_since) / 60)
            self._away_since = None

        self._away = False
        if self._llm_busy:
            return
        self._llm_busy = True

        tg_hint = ""
        if was_sleeping and self._tg_is_quiet_time():
            ctx = "woken_up_early"
            if tg_messages:
                msgs = ", ".join(f"«{m}»" for m in tg_messages[-5:])
                tg_hint = f"пока спала, Саша писал в телеграм: {msgs}"
        elif away_minutes < AWAY_SHORT_MIN:
            ctx = "return_short"
        elif away_minutes < AWAY_MEDIUM_MIN:
            ctx = "return_medium"
        elif away_minutes < AWAY_LONG_MIN:
            ctx = "return_long"
        else:
            ctx = "return_very_long"

        log.debug(f"[away] отсутствовал {away_minutes} мин -> контекст {ctx}")

        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            em  = emotion or "neutral"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            phrase = text if text else "А. Вернулся."
            self.root.after(0, lambda: self._show_phrase(phrase, em, shy))

        generate_phrase(ctx, _cb, user_message=tg_hint)

    # -- sleep mode ------------------------------------------------------------

    def _enter_sleep_mode(self) -> None:
        """Юки закрывает глаза — спрайт blink навсегда до пробуждения."""
        self._sleep_start_job = None
        if not self._away or self._sleeping:
            return
        self._sleeping = True
        self._current_emotion = "blink"
        self.bubble.hide(cancel=True)
        self._broadcast({"type": "sleep_mode", "sleeping": True})
        self._schedule_sleep_wakeup()
        log.debug("[sleep] Юки уснула")

    def _schedule_sleep_wakeup(self) -> None:
        """Планирует пробуждение в TG_QUIET_END часов."""
        from datetime import timedelta
        now  = datetime.now()
        wake = now.replace(hour=TG_QUIET_END, minute=0, second=0, microsecond=0)
        if now >= wake:
            wake += timedelta(days=1)
        ms = int((wake - now).total_seconds() * 1000)
        if self._sleep_wakeup_job:
            self.root.after_cancel(self._sleep_wakeup_job)
        self._sleep_wakeup_job = self.root.after(ms, self._exit_sleep_mode)
        log.debug(f"[sleep] просыпаюсь через {ms // 60000} мин")

    def _exit_sleep_mode(self) -> None:
        """Юки открывает глаза (автопробуждение по времени)."""
        if not self._sleeping:
            return
        self._sleeping = False
        self._sleeping_tg_messages = []
        self._sleep_wakeup_job = None
        self._current_emotion = "neutral"
        self._broadcast({"type": "sleep_mode", "sleeping": False})
        log.debug("[sleep] Юки проснулась")
        if self._away:
            # Сразу пишет в TG что проснулась
            if tg_bot.get_chat_id():
                def _cb_wake(phrase, emotion, _t2, _e2):
                    if phrase:
                        tg_bot.send_message(phrase.replace("\n", " "), emotion=emotion or "neutral")
                generate_phrase("wake_up_tg", _cb_wake)
            # Потом через 20-40 мин — доброе утро через сервис
            self._schedule_morning_greeting()

    def _schedule_morning_greeting(self) -> None:
        """Через 20-40 мин после пробуждения — написать доброе утро если не вернулся."""
        delay = random.randint(MORNING_GREET_MIN_MS, MORNING_GREET_MAX_MS)
        if self._morning_greet_job:
            self.root.after_cancel(self._morning_greet_job)
        # Используем сервис для отправки
        self._morning_greet_job = self.root.after(delay, morning_service.send_if_morning)
        log.debug(f"[sleep] утреннее приветствие через {delay // 60000} мин")

    def _send_morning_greeting(self) -> None:
        """Удалено — используется morning_service.send_if_morning()"""
        pass
