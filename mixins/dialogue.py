from __future__ import annotations

import random
from datetime import datetime
from typing import Optional

import services.llm as _llm_mod
from config import (
    DIALOGUE_SULK_MAX_MS,
    DIALOGUE_SULK_MIN_MS,
    DIALOGUE_TIMEOUT_MS,
    SCREENSHOT_CHANCE_DIALOGUE,
    SHY_EMOTIONS,
    SPRITE_HEIGHT,
    WIN_BUBBLE_H,
)
from core import log, screenshot
from core.intent_classifier import classify as classify_intent
from services import birthdays as birthday_service
from services import obsidian, tg_bot
from config import MEMORY_BACKEND
from services.llm import generate_phrase, update_memory, update_relationship

_PRAISE_WORDS = (
    "молодец",
    "умница",
    "спасибо",
    "хорошо сказала",
    "классно",
    "отлично",
    "круто",
)
_RUDE_WORDS = ("дура", "тупая", "заткнись", "идиотка", "бесишь")

_SESSION_TIMEOUT_MIN_MS = 15 * 60_000
_SESSION_TIMEOUT_MAX_MS = 20 * 60_000
_SUMMARIZE_THRESHOLD = 4  # >4 сообщений (2+ обмена) → саммари


class DialogueMixin:
    _TASK_KW = ("задача", "нужно сделать", "надо сделать", "todo")
    _IDEA_KW = ("идея", "идейка", "придумал", "придумала", "а что если", "что если")

    def _process_message_side_effects(self, text: str) -> str:
        """Детектирует напоминания, задачи и идеи. Возвращает override-контекст или ''."""
        lower = text.lower()
        if "напомни" in lower:

            def _on_parsed(delay, rtext):
                if delay:
                    self.root.after(
                        0, lambda: self._schedule_reminder(delay, rtext or text)
                    )
                else:
                    obsidian.add_task(text, context=lower)

            _llm_mod.parse_reminder(text, _on_parsed)
        elif "день рождения" in lower:

            def _on_bday(name, month, day):
                if name:
                    # Используем новый сервис
                    birthday_service.add(name, month, day)
                    # Если сегодня -- поздравить сразу
                    now = datetime.now()
                    if month == now.month and day == now.day:
                        self.root.after(0, self._check_birthdays)

            _llm_mod.parse_birthday(text, _on_bday)
            # Если это день рождения самого Саши -- используем специальный контекст
            if any(w in lower for w in ("у меня", "мой", "моё", "mine", "my")):
                return "birthday_self"
        elif any(k in lower for k in self._IDEA_KW):
            obsidian.add_idea(text, context=lower)
        elif any(k in lower for k in self._TASK_KW):
            obsidian.add_task(text, context=lower)
        return ""

    def _dialogue_show_entry(self) -> None:
        """Показывает поле ввода для диалога."""
        entry_y = WIN_BUBBLE_H + SPRITE_HEIGHT - 28
        self._entry.place(x=8, y=entry_y, width=self.win_w - 16, height=22)
        self._entry_var.set("")
        self._entry.focus_set()

    def _dialogue_hide_entry(self) -> None:
        self._entry.place_forget()
        self._entry_var.set("")
        self.root.focus_set()

    def _initiate_dialogue(self) -> None:
        """Юки сама начинает разговор."""
        if self._dialogue_active or self._dialogue_sulking or self._llm_busy:
            return
        self._llm_busy = True
        wf = self._build_workflow_context()
        history = list(self._dialogue_history)

        def _cb(text, emotion, _t2, _e2):
            self._llm_busy = False
            phrase = text or "Эй. Ты тут?"
            em = emotion or "curious"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            self.root.after(0, lambda: self._start_dialogue(phrase, em, shy))
            # Сохраняем фразу в историю сессии
            self._dialogue_history.append(
                {"role": "assistant", "content": phrase.replace("\n", " ")}
            )
            self._dialogue_msg_count += 1
            self._reset_dialogue_session()

        generate_phrase(
            "dialogue_init",
            _cb,
            chat_history=history,
            music_track=wf["track_str"],
            window_title=wf["window_title"],
            window_exe=wf["window_exe"],
            window_minutes=wf["window_minutes"],
            workflow_context=wf["text"],
        )

    def _start_dialogue(self, text: str, emotion: str, shy: str) -> None:
        self._dialogue_active = True
        self._show_phrase(text, emotion, shy)
        self._dialogue_show_entry()
        # таймаут -- если нет ответа
        self._dialogue_timeout_job = self.root.after(
            DIALOGUE_TIMEOUT_MS, self._dialogue_timeout
        )

    def _dialogue_timeout(self) -> None:
        """Нет ответа -- Юки обижается."""
        self._dialogue_active = False
        self._dialogue_timeout_job = None
        self._dialogue_hide_entry()
        self._dialogue_sulking = True

        sulk_ms = random.randint(DIALOGUE_SULK_MIN_MS, DIALOGUE_SULK_MAX_MS)
        self._dialogue_sulk_job = self.root.after(sulk_ms, self._dialogue_end_sulk)

        self._llm_busy = True

        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            phrase = text or "Ясно."
            em = emotion or "annoyed"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            self.root.after(0, lambda: self._show_phrase(phrase, em, shy))

        generate_phrase("dialogue_ignored", _cb)

    def _dialogue_end_sulk(self) -> None:
        self._dialogue_sulking = False
        self._dialogue_sulk_job = None

    def _dialogue_cancel(self) -> None:
        """Отмена диалога без ответа."""
        if not self._dialogue_active:
            return
        if self._dialogue_timeout_job:
            self.root.after_cancel(self._dialogue_timeout_job)
            self._dialogue_timeout_job = None
        self._dialogue_active = False
        self._dialogue_hide_entry()

    def _on_dialogue_submit(self, _event) -> None:
        """Пользователь ответил."""
        msg = self._entry_var.get().strip()
        if not msg:
            return
        if self._dialogue_timeout_job:
            self.root.after_cancel(self._dialogue_timeout_job)
            self._dialogue_timeout_job = None
        self._dialogue_active = False
        self._dialogue_hide_entry()

        if self._llm_busy:
            return
        self._llm_busy = True
        wf = self._build_workflow_context()
        ctx_override = self._process_message_side_effects(msg)

        if len(msg) > 3:
            self._record_observation(f"Саша написал Юки: «{msg[:120]}»")

        # Хук message — если мод обработал, Юки молчит
        if any(self._hook_registry.fire("message", text=msg)):
            self._llm_busy = False
            return

        # Обновляем уровень отношений
        update_relationship("message")
        msg_lower = msg.lower()
        if any(w in msg_lower for w in _PRAISE_WORDS):
            update_relationship("praise")
        if any(w in msg_lower for w in _RUDE_WORDS):
            update_relationship("rude")

        # Добавляем сообщение Саши в историю сессии
        self._dialogue_history.append({"role": "user", "content": msg})
        self._dialogue_msg_count += 1
        history_snapshot = list(
            self._dialogue_history[:-1]
        )  # без текущего user-сообщения

        # Скриншот с шансом 30% — чтобы Юки могла видеть экран во время диалога
        screen = ""
        if random.random() < SCREENSHOT_CHANCE_DIALOGUE:
            screen = screenshot.capture()

        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            phrase = text or "Угу."
            em = emotion or "neutral"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            self.root.after(
                0, lambda: self._show_phrase(phrase, em, shy, text2=t2, emotion2=e2)
            )
            # Сохраняем ответ Юки в историю
            full = phrase
            if t2:
                full += " " + t2
            self._dialogue_history.append(
                {"role": "assistant", "content": full.replace("\n", " ")}
            )
            self._dialogue_msg_count += 1
            self._reset_dialogue_session()

        generate_phrase(
            ctx_override or "dialogue_reply",
            _cb,
            user_message=msg,
            chat_history=history_snapshot,
            music_track=wf["track_str"],
            window_title=wf["window_title"],
            window_exe=wf["window_exe"],
            window_minutes=wf["window_minutes"],
            workflow_context=wf["text"],
            weather=wf.get("weather", ""),
            vault_notes=obsidian.get_recent_notes(3),
            image_b64=screen,
        )

    def _receive_voice_message(self, msg: str) -> None:
        """Голосовое сообщение от мода — обрабатывается как обычный ввод или команда."""
        if not msg or self._llm_busy or self._sleeping:
            return

        # Классифицируем намерение
        intent_result = classify_intent(msg)
        intent = intent_result["intent"]
        entities = intent_result.get("entities", {})
        confidence = intent_result.get("confidence", 0.5)

        log.debug(
            f"[intent] {msg!r} → {intent} (conf={confidence:.2f}, entities={entities})"
        )

        # Обработка команд
        if intent == "play_anime" and confidence > 0.6:
            title = entities.get("title", "")
            self._handle_play_anime(title)
            return

        if intent == "play_music" and confidence > 0.6:
            artist = entities.get("artist", "")
            self._handle_play_music(artist)
            return

        if intent == "control" and confidence > 0.6:
            action = entities.get("action", "")
            # Только реальные медиа-команды — умный дом идёт через fire("message")
            _MEDIA_ACTIONS = {"louder", "quieter", "pause", "next", "stop"}
            if action in _MEDIA_ACTIONS:
                self._handle_control(action)
                return
            # Нет чёткого action — пускаем через моды (умный дом и т.д.)

        if intent == "weather" and confidence > 0.6:
            self._handle_weather()
            return

        if intent == "set_reminder" and confidence > 0.6:
            text = entities.get("text", msg)
            self._handle_reminder(text)
            return

        # Если не команда — обычный диалог (включая вопросы)
        self._llm_busy = True
        wf = self._build_workflow_context()
        ctx_override = self._process_message_side_effects(msg)

        if len(msg) > 3:
            self._record_observation(f"Саша сказал Юки: «{msg[:120]}»")

        if any(self._hook_registry.fire("message", text=msg)):
            self._llm_busy = False
            return

        # Обновляем уровень отношений
        update_relationship("message")
        msg_lower = msg.lower()
        if any(w in msg_lower for w in _PRAISE_WORDS):
            update_relationship("praise")
        if any(w in msg_lower for w in _RUDE_WORDS):
            update_relationship("rude")

        self._dialogue_history.append({"role": "user", "content": msg})
        self._dialogue_msg_count += 1
        history_snapshot = list(self._dialogue_history[:-1])

        # Скриншот с шансом 30%
        screen = ""
        if random.random() < SCREENSHOT_CHANCE_DIALOGUE:
            screen = screenshot.capture()

        def _cb(text, emotion, t2, e2):
            self._llm_busy = False
            phrase = text or "Угу."
            em = emotion or "neutral"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            self.root.after(
                0, lambda: self._show_phrase(phrase, em, shy, text2=t2, emotion2=e2)
            )
            full = phrase
            if t2:
                full += " " + t2
            self._dialogue_history.append(
                {"role": "assistant", "content": full.replace("\n", " ")}
            )
            self._dialogue_msg_count += 1
            self._reset_dialogue_session()

        generate_phrase(
            ctx_override or "dialogue_reply",
            _cb,
            user_message=msg,
            chat_history=history_snapshot,
            music_track=wf["track_str"],
            window_title=wf["window_title"],
            window_exe=wf["window_exe"],
            window_minutes=wf["window_minutes"],
            workflow_context=wf["text"],
            weather=wf.get("weather", ""),
            vault_notes=obsidian.get_recent_notes(3),
            image_b64=screen,
        )

    # -----------------------------------------------------------------------
    # Intent handlers
    # -----------------------------------------------------------------------

    def _handle_play_anime(self, title: str) -> None:
        """Обработка команды 'включи аниме'."""
        self._llm_busy = True

        # Пытаемся найти мод anime
        try:
            from mods import anime as anime_mod

            # Если "случайное" или пустое — запускаем случайное
            if not title or "случайн" in title.lower() or "рандом" in title.lower():
                anime_mod.play_random()
            else:
                anime_mod.search_and_play(title)
        except (ImportError, AttributeError) as e:
            log.debug(f"[intent] anime mod error: {e}")
            self._show_phrase("Аниме мод не найден.", "annoyed")

        self._llm_busy = False

    def _handle_play_music(self, artist: str) -> None:
        """Обработка команды 'включи музыку'."""
        self._llm_busy = True

        # Музыкальный сервис — только мониторинг, не управление
        # Открываем Яндекс.Музыку в браузере
        try:
            import subprocess

            url = (
                f"https://music.yandex.ru/search?text={artist}"
                if artist
                else "https://music.yandex.ru"
            )
            subprocess.Popen(["start", url], shell=True)
            self._show_phrase(f"Включаю музыку.", "pleased" if artist else "neutral")
        except Exception as e:
            log.debug(f"[intent] music open error: {e}")
            self.show_phrase("Не удалось открыть музыку.", "annoyed")

        self._llm_busy = False

    def _handle_control(self, action: str) -> None:
        """Обработка команд управления (громкость, пауза)."""
        self._llm_busy = True

        # Управление громкостью системы
        try:
            import ctypes
            import time

            # Простое управление громкостью через клавиши
            if action == "louder":
                ctypes.windll.user32.keybd_event(0xAF, 0, 0, 0)  # VK_VOLUME_UP
                ctypes.windll.user32.keybd_event(0xAF, 0, 2, 0)
                self._show_phrase("Громче.", "neutral")
            elif action == "quieter":
                ctypes.windll.user32.keybd_event(0xAE, 0, 0, 0)  # VK_VOLUME_DOWN
                ctypes.windll.user32.keybd_event(0xAE, 0, 2, 0)
                self._show_phrase("Тише.", "neutral")
            elif action == "pause":
                ctypes.windll.user32.keybd_event(0xB3, 0, 0, 0)  # VK_MEDIA_PLAY_PAUSE
                ctypes.windll.user32.keybd_event(0xB3, 0, 2, 0)
                self._show_phrase("Пауза.", "neutral")
            elif action == "next":
                ctypes.windll.user32.keybd_event(0xB0, 0, 0, 0)  # VK_MEDIA_NEXT_TRACK
                ctypes.windll.user32.keybd_event(0xB0, 0, 2, 0)
                self._show_phrase("Дальше.", "neutral")
        except Exception as e:
            log.debug(f"[intent] control error: {e}")

        self._llm_busy = False

    def _handle_weather(self) -> None:
        """Обработка запроса погоды."""
        self._llm_busy = True

        try:
            from config import WEATHER_CITY
            from services import weather as weather_service

            # Запрашиваем погоду если ещё нет
            if not weather_service.get_weather():
                weather_service._poll(WEATHER_CITY)

            w = weather_service.get_weather()
            if w:
                self._show_phrase(f"{w['temp']}°C, {w['desc']}", "neutral")
            else:
                self._show_phrase("Не удалось узнать погоду.", "deadpan")
        except Exception as e:
            log.debug(f"[intent] weather error: {e}")
            self._show_phrase("Не удалось узнать погоду.", "deadpan")

        self._llm_busy = False

    def _handle_reminder(self, text: str) -> None:
        """Обработка напоминания."""
        self._llm_busy = True

        try:
            from services.reminders import ReminderService

            # Создаём сервис и планируем на 5 минут
            reminders = ReminderService()
            reminders.schedule(5, text)
            self._show_phrase("Напомню через 5 минут.", "pleased")
        except Exception as e:
            log.debug(f"[intent] reminder error: {e}")
            self._show_phrase("Не удалось поставить напоминание.", "annoyed")

        self._llm_busy = False

    def _open_user_dialogue(self) -> None:
        """Пользователь сам открывает диалог с Юки (Ctrl+Alt+Y)."""
        if self._away:
            return
        # Если помодоро идёт в рабочей фазе -- ругается и не открывает
        if self._pomo_running and not self._pomo_paused and self._pomo_phase == "work":
            if self._llm_busy:
                return
            self._llm_busy = True
            wf = self._build_workflow_context()

            def _cb(text, emotion, t2, e2):
                self._llm_busy = False
                phrase = text or "Помодоро идёт. Потом."
                em = emotion or "angry"
                shy = "shy" if em in SHY_EMOTIONS else "not shy"
                self.root.after(0, lambda: self._show_phrase(phrase, em, shy))

            generate_phrase("dialogue_during_pomo", _cb, workflow_context=wf["text"])
            return

        if self._dialogue_active:
            self._entry.focus_set()
            return
        self._dialogue_active = True
        self._dialogue_show_entry()
        self._dialogue_timeout_job = self.root.after(
            DIALOGUE_TIMEOUT_MS, self._dialogue_timeout
        )

    # -- dialogue session history ----------------------------------------------

    def _reset_dialogue_session(self) -> None:
        """Сбрасывает/продлевает таймер сессии диалога на 15-20 минут."""
        if self._dialogue_session_job:
            self.root.after_cancel(self._dialogue_session_job)
        timeout_ms = random.randint(_SESSION_TIMEOUT_MIN_MS, _SESSION_TIMEOUT_MAX_MS)
        self._dialogue_session_job = self.root.after(
            timeout_ms, self._clear_dialogue_session
        )
        log.debug(f"[dialogue] сессия продлена, сообщений: {self._dialogue_msg_count}")

    def _clear_dialogue_session(self) -> None:
        """Вызывается когда диалог давно не продолжался — очищает историю."""
        self._dialogue_session_job = None
        count = self._dialogue_msg_count
        log.debug(f"[dialogue] сессия истекла, {count} сообщений")
        if count > _SUMMARIZE_THRESHOLD:
            self._summarize_dialogue()
        self._dialogue_history.clear()
        self._dialogue_msg_count = 0
        # Flush буфера LightRAG — диалог закончился, можно спокойно вставлять
        if MEMORY_BACKEND == "lightrag":
            from services import lightrag_memory
            lightrag_memory.flush_pending()

    def _summarize_dialogue(self) -> None:
        """Записывает ключевые моменты разговора в память Юки."""
        if not self._dialogue_history:
            return
        lines = []
        for m in self._dialogue_history:
            who = "Юки" if m["role"] == "assistant" else "Саша"
            lines.append(f"{who}: {m['content']}")
        conversation = "\n".join(lines)
        update_memory([f"Разговор с Юки:\n{conversation[:800]}"])
        log.debug("[dialogue] разговор записан в память")
