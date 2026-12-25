from __future__ import annotations

import uuid
import time
from datetime import datetime

from services import obsidian
from services import music
from services import weather
from services import tg_bot
from services import reminders as reminder_service
from services import birthdays as birthday_service
from services import diary as diary_service
from services.llm import generate_phrase, generate_diary
from core import log
from config import SHY_EMOTIONS, DIARY_HOUR, WATCH_POLL_MS, WATCH_ASK_MIN_TICKS, GAME_EXES
from core.window_utils import get_foreground_info, detect_context

_APP_POLL_MS = 5_000   # интервал поллинга смены foreground-приложения


def _clean_watch_title(title: str) -> str:
    """Убирает суффиксы плеера/сайта из заголовка окна."""
    for suffix in (
        " - vlc media player", " - mpv", " - mpc-hc", " - mpc-hc64",
        " - mpc-be", " - mpc-be64", " - potplayer", " - wmplayer",
    ):
        if title.endswith(suffix):
            return title[:-len(suffix)].strip()
    if " | netflix" in title:
        return title.split(" | netflix")[0].strip()
    if " | кинопоиск" in title or " | kinopoisk" in title:
        return title.split(" | ")[0].strip()
    if title.endswith(" - youtube"):
        return title[:-len(" - youtube")].strip()
    if " | " in title:
        return title.split(" | ")[0].strip()
    return title


class PeriodicMixin:
    def _start_app_polling(self) -> None:
        self.root.after(_APP_POLL_MS, self._app_poll)

    def _app_poll(self) -> None:
        _, exe = get_foreground_info()
        if exe != self._current_fg_exe:
            old = self._current_fg_exe
            self._current_fg_exe = exe
            if old:
                self._hook_registry.fire("close", app=old)
            if exe:
                self._hook_registry.fire("open", app=exe)
        self.root.after(_APP_POLL_MS, self._app_poll)

    def _on_music_tick(self, track) -> None:
        if not track:
            self._current_music_track = ""
            self._music_mod_handled = False
            return
        artist, title = track
        ticks = obsidian.record_music_tick(artist, title)
        self.radio.observe(track, ticks)
        name = f"{artist} — {title}" if artist else title
        if name != self._current_music_track:
            self._current_music_track = name
            results = self._hook_registry.fire("music", title=title, artist=artist)
            self._music_mod_handled = any(r is True for r in results)
            if self.radio.enabled and not self._music_mod_handled:
                self.root.after(0, self._radio_announce)

    def _radio_announce(self, manual=False):
        if not self._current_music_track:
            if manual:
                self.bubble.show("Сейчас не слышу музыки. Проверь, запущен ли трек.")
            return
        if self._llm_busy or self._pending_speak or self._dialogue_active:
            return
        now = time.monotonic()
        if not manual and (self._away or self._sleeping or self._pomo_running
                           or self._quiet_until > now or self._music_mod_handled
                           or self._dialogue_sulking or self._poke_level >= 3):
            return
        line = self.radio.announce(now, manual)
        if line:
            self._show_phrase(*line)

    def _toggle_radio(self):
        self.radio.enabled = not self.radio.enabled
        self._save_preferences()
        if self.radio.enabled:
            self.bubble.show("Юки в эфире! Подключусь на следующей смене трека.")
        else:
            self.bubble.show("Эфир закончен. Оставляю тебя с музыкой.")

    def _toggle_quiet(self):
        now = time.monotonic()
        if self._quiet_until > now:
            self._quiet_until = 0
            self.bubble.show("Я снова на связи.")
        else:
            self._quiet_until = now + 30 * 60
            self.bubble.show("Полчаса без моих комментариев. Если что, я тут.")

    def _on_music_milestone(self, artist: str, title: str, score: int) -> None:
        """Milestone просто логируется — фраза придёт сама в следующей авто-фразе."""
        log.debug(f"[music milestone] {artist} — {title}: {score}★")

    def _schedule_reminder(self, delay_minutes: int, reminder_text: str) -> None:
        """Планирует напоминание через сервис reminders."""
        reminder = reminder_service.schedule(delay_minutes, reminder_text)
        
        # Планируем срабатывание в tkinter
        delay_ms = delay_minutes * 60 * 1000
        self.root.after(delay_ms, lambda: self._fire_reminder(reminder.id, reminder_text))
        log.debug(f"[reminder] через {delay_minutes} мин: {reminder_text[:40]!r}")

    def _fire_reminder(self, rid: str, text: str) -> None:
        """Срабатывание напоминания — отправка в Telegram."""
        tg_bot.send_message(f"Напоминание: {text}", emotion="neutral")
        log.debug(f"[reminder] отправлено: {text[:40]!r}")

    def _load_pending_reminders(self) -> None:
        """Загружает отложенные напоминания из ReminderService."""
        # Планируем уже сохранённые напоминания через tkinter after
        now = time.time()
        pending = reminder_service.get_service().get_pending()
        for r in pending:
            delay_sec = r.fire_at - now
            if delay_sec <= 5:
                self.root.after(2000, lambda rem=r: self._fire_reminder(rem.id, rem.text))
            else:
                delay_ms = int(delay_sec * 1000)
                self.root.after(delay_ms, lambda rem=r: self._fire_reminder(rem.id, rem.text))

        # Callback для новых напоминаний добавленных в рантайме
        reminder_service.set_callback(lambda r: self.root.after(
            0, lambda: tg_bot.send_message(f"Напоминание: {r.text}", emotion="neutral")
        ))

        log.debug(f"[reminder] загружено: {len(pending)} шт.")

    def _check_birthdays(self) -> None:
        """Проверяет дни рождения через сервис birthdays."""
        today = datetime.now().strftime("%Y-%m-%d")
        marker = obsidian.VAULT / f".bday_sent_{today}.txt"
        
        if not marker.exists():
            # Используем новый сервис
            today_birthdays = birthday_service.get_today()
            
            for b in today_birthdays:
                ctx = "birthday_self" if b.name.lower() == "саша" else "dialogue_reply"
                msg = f"сегодня день рождения у {b.name}" if b.name.lower() != "саша" else "сегодня у Саши день рождения"
                
                def _cb(phrase, emotion, _t2, _e2, birthday=b):
                    result = phrase or f"С днём рождения, {birthday.name}."
                    tg_bot.send_message(result.replace("\n", " "), emotion=emotion or "pleased")
                
                generate_phrase(ctx, _cb, user_message=msg)
            
            if today_birthdays:
                marker.write_text(today)
                log.debug(f"[birthdays] отправлены поздравления: {[b.name for b in today_birthdays]}")
        
        # Перепроверяем в полночь
        now = datetime.now()
        secs = (23 - now.hour) * 3600 + (59 - now.minute) * 60 + (60 - now.second) + 30
        self.root.after(secs * 1000, self._check_birthdays)

    def _schedule_diary_check(self) -> None:
        """Запускает сервис дневника."""
        diary_service.start(self)

    # -- watch polling ---------------------------------------------------------

    def _start_watch_polling(self) -> None:
        self.root.after(WATCH_POLL_MS, self._watch_poll)

    def _watch_poll(self) -> None:
        title, exe = get_foreground_info()
        ctx        = detect_context(title, exe)
        log.debug(f"[watch poll] ctx={ctx} title={title[:60]!r}")

        is_game = exe in GAME_EXES

        if ctx == "watching":
            clean = _clean_watch_title(title)
            if clean != self._watch_current_title:
                self._end_watch_session()
                self._watch_current_title  = clean
                self._watch_session_ticks  = 0
                if clean:
                    results = self._hook_registry.fire("watch", title=clean)
                    self._watch_mod_handled = any(r is True for r in results)
            if obsidian.record_watch_tick(clean):
                log.debug(f"[watch] ★ {clean[:50]}")
            self._watch_session_ticks += 1
            log.debug(f"[watch] playing: {clean[:60]!r} (tick {self._watch_session_ticks})")
        else:
            self._end_watch_session()

        if is_game:
            game = title or exe
            if game != self._playing_current_title:
                self._end_play_session()
                self._playing_current_title = game
                self._playing_session_ticks = 0
            if obsidian.record_play_tick(game):
                log.debug(f"[playing] ★ {game[:50]}")
            self._playing_session_ticks += 1
            log.debug(f"[playing] current: {game[:60]!r} (tick {self._playing_session_ticks})")
        else:
            self._end_play_session()

        self.root.after(WATCH_POLL_MS, self._watch_poll)

    def _end_watch_session(self) -> None:
        if not self._watch_current_title:
            return
        ticks = self._watch_session_ticks
        title = self._watch_current_title
        self._watch_current_title = ""
        self._watch_session_ticks = 0
        if ticks < WATCH_ASK_MIN_TICKS or self._away or self._llm_busy:
            return
        if self._watch_mod_handled:
            self._watch_mod_handled = False
            return
        log.debug(f"[watch] сессия окончена ({ticks} тиков): {title[:50]!r}")
        self._llm_busy = True
        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            if text:
                self.root.after(0, lambda: self._show_phrase(
                    text, emotion or "sleepy", text2=t2, emotion2=e2,
                ))
            else:
                self.root.after(0, lambda: self._show_from_context("watching_done"))
        generate_phrase("watching_done", _cb, window_title=title)

    def _end_play_session(self) -> None:
        if not self._playing_current_title:
            return
        ticks = self._playing_session_ticks
        title = self._playing_current_title
        self._playing_current_title = ""
        self._playing_session_ticks = 0
        if ticks < WATCH_ASK_MIN_TICKS or self._away or self._llm_busy:
            return
        log.debug(f"[playing] сессия окончена ({ticks} тиков): {title[:50]!r}")
        self._llm_busy = True
        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            if text:
                self.root.after(0, lambda: self._show_phrase(
                    text, emotion or "sleepy", text2=t2, emotion2=e2,
                ))
            else:
                self.root.after(0, lambda: self._show_from_context("playing_done"))
        generate_phrase("playing_done", _cb, window_title=title)
