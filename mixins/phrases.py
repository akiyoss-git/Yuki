from __future__ import annotations

import random
from typing import Optional
from datetime import datetime

from services import music
from services import weather
from services import tg_bot
from services import tts
from services import morning_greetings as morning_service
from core import screenshot
from services.llm import generate_phrase
from core.window_utils import get_foreground_info, detect_context, get_window_minutes
from core import log
from config import (
    SHY_EMOTIONS, VERY_SHY_CHANCE,
    CONTEXT_PHRASES,
    PHRASE_INTERVAL_MIN, PHRASE_INTERVAL_MAX,
    TWO_PHRASE_CHANCE, PRAISE_CHANCE, MUSIC_COMMENT_CHANCE,
    WEATHER_COMMENT_CHANCE,
    EMOTION_DURATION_MS,
    DIALOGUE_INIT_CHANCE,
    SCREENSHOT_CHANCE, SCREENSHOT_CONTEXTS,
)


class PhrasesMixin:
    def _schedule_phrase(self) -> None:
        delay = random.randint(PHRASE_INTERVAL_MIN, PHRASE_INTERVAL_MAX)
        self.root.after(delay, self._auto_phrase)

    def _auto_phrase(self) -> None:
        try:
            if self._away or self._poke_level >= 3:
                return
            # Хуки модов — если любой вернул True, Юки молчит в этот цикл
            if any(self._hook_registry.fire("periodic")):
                return
            # Диалог -- Юки иногда сама начинает разговор (только если не идёт помодоро)
            if (not self._pomo_running
                    and not self._dialogue_active
                    and not self._dialogue_sulking
                    and random.random() < DIALOGUE_INIT_CHANCE):
                self._initiate_dialogue()
            else:
                self._pick_and_show()
        except Exception as e:
            from core import log
            log.debug(f"[auto phrase] ошибка: {e}")
        finally:
            self._schedule_phrase()

    def _pick_and_show(self) -> None:
        title, exe    = get_foreground_info()
        context       = detect_context(title, exe)
        window_minutes = get_window_minutes(title, exe)
        log.debug(f"[auto phrase] title={title!r} exe={exe!r} context={context} mins={window_minutes}")

        if context == "watching" and self._pomo_running:
            context = "distracted"
        if context == "distracted" and not self._pomo_running:
            context = "idle"
        if context == "working" and random.random() < PRAISE_CHANCE:
            context = "praise"
        if context not in CONTEXT_PHRASES:
            context = "idle"

        # Если Юки обижена после диалога -- только холодные/раздражённые фразы
        if self._dialogue_sulking:
            context = "idle"

        # Проверяем текущий трек
        track     = music.get_current_track()
        track_str = ""
        if track:
            artist, song = track
            track_str = f"{artist} — {song}" if artist else song
            # Если музыка играет фоном (не в фокусе), иногда переключаем контекст на "music"
            if context != "music" and random.random() < MUSIC_COMMENT_CHANCE:
                if not self._music_mod_handled:
                    context = "music"
                else:
                    self._music_mod_handled = False  # сбрасываем после одного пропуска
            log.debug(f"[music] playing: {track_str!r}")

        ctx  = context
        two  = random.random() < TWO_PHRASE_CHANCE
        self._llm_busy = True

        def _on_llm(text, emotion, text2, emotion2):
            self._llm_busy = False
            if text is None:
                self.root.after(0, lambda: self._show_from_context(ctx))
            else:
                self.root.after(0, lambda: self._show_phrase(
                    text, emotion or "neutral", text2=text2, emotion2=emotion2
                ))
                # запись наблюдения
                parts = [f"активность: {ctx}"]
                if title:
                    parts.append(f"окно: «{title[:60]}»")
                if track_str:
                    parts.append(f"музыка: {track_str}")
                self._record_observation(", ".join(parts))

        w_str  = weather.weather_str() if random.random() < WEATHER_COMMENT_CHANCE else ""
        screen = ""
        if ctx in SCREENSHOT_CONTEXTS and random.random() < SCREENSHOT_CHANCE:
            screen = screenshot.capture()
            if screen:
                log.debug(f"[screenshot] захвачен для контекста {ctx!r}")
        generate_phrase(ctx, _on_llm, two_phrases=two,
                        window_title=title, window_exe=exe,
                        music_track=track_str,
                        window_minutes=window_minutes,
                        weather=w_str,
                        image_b64=screen)

    def _show_from_context(self, context: str) -> None:
        text, emotion = random.choice(CONTEXT_PHRASES.get(context, CONTEXT_PHRASES["idle"]))
        self._show_phrase(text, emotion)

    def _show_phrase(self, text: str, emotion: str, shy_level: str = "not shy",
                     text2: Optional[str] = None, emotion2: Optional[str] = None,
                     speak: bool = False) -> None:
        self._cancel_emotion_reset()
        shy = "shy" if emotion in SHY_EMOTIONS else shy_level
        if emotion in SHY_EMOTIONS and random.random() < VERY_SHY_CHANCE:
            shy = "very shy"
        self._set_emotion(emotion, shy)
        if emotion in self._SQUINT_EMOTIONS:
            self.root.after(350, lambda: self._do_blink(self._SQUINT_MS))

        def _on_tts_start():
            self.root.after(0, lambda: self.bubble.show(text))

        def _on_tts_done():
            if self._emotion_job:
                self.root.after_cancel(self._emotion_job)
                self._emotion_job = None

            def _show_next():
                self.bubble.cancel_hide()
                self.bubble.hide()
                if text2 and emotion2:
                    self._show_second(text2, emotion2)
                    tts.speak(text2, emotion=emotion2,
                              on_start=lambda: self.root.after(0, lambda: self.bubble.show(text2)))
                else:
                    self._set_emotion("neutral", "not shy")

            # Держим первую фразу видимой ещё 2с после окончания TTS
            self._emotion_job = self.root.after(2000, _show_next)

        if speak:
            self.bubble.cancel_hide()
            tts.speak(text,
                      on_start=lambda: self.root.after(0, _on_tts_start),
                      on_done=lambda: self.root.after(0, _on_tts_done),
                      emotion=emotion)
        else:
            # Авто-фразы: синхронизируем пузырь с аудио
            tts.speak(text, emotion=emotion,
                      on_start=lambda: self.root.after(0, _on_tts_start),
                      on_done=lambda: self.root.after(0, _on_tts_done))

    def _show_second(self, text: str, emotion: str) -> None:
        shy = "shy" if emotion in SHY_EMOTIONS else "not shy"
        self._set_emotion(emotion, shy)
        self.bubble.show(text)
        self._emotion_job = self.root.after(
            EMOTION_DURATION_MS, lambda: self._set_emotion("neutral", "not shy")
        )

    def _startup_greeting(self) -> None:
        self._llm_busy = True

        def _cb(text, emotion, *_):
            self._llm_busy = False
            em  = emotion or "neutral"
            shy = "shy" if em in SHY_EMOTIONS else "not shy"
            phrase = text if text else "Снова ты."
            self.root.after(0, lambda: self._show_phrase(phrase, em, shy))
            # Утреннее сообщение в TG через сервис
            morning_service.send_if_morning()

        generate_phrase("startup", _cb)
