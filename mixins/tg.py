from __future__ import annotations

import base64

from services import tg_bot
from services.llm import generate_phrase
from services import obsidian
from services import weather
from config import SHY_EMOTIONS


class TgMixin:
    def _on_tg_message(self, text: str, chat_id: int) -> None:
        """Входящее сообщение из Telegram -- отвечаем через LLM."""
        self.root.after(0, lambda: self._handle_tg_message(text))

    def _handle_tg_message(self, text: str) -> None:
        if self._sleeping:
            self._sleeping_tg_messages.append(text)
            return
        self._hook_registry.fire("tg_message", text=text)
        if self._pomo_running and self._pomo_phase == "work" and not self._pomo_paused:
            return
        if self._llm_busy:
            tg_bot.send_message("...")
            return
        self._llm_busy = True
        wf = self._build_workflow_context()
        tg_bot.add_to_history("user", text)
        history = tg_bot.get_tg_history()[:-1]  # без последнего -- он идёт в user_message

        ctx_override = self._process_message_side_effects(text)

        # запоминаем что Саша написал в TG
        if len(text) > 3:
            self._record_observation(f"Саша написал в Telegram: «{text[:120]}»")

        def _cb(phrase, emotion, _t2, _e2):
            self._llm_busy = False
            result = phrase or "Угу."
            clean = result.replace("\n", " ")
            tg_bot.add_to_history("assistant", clean)
            tg_bot.send_message(clean, emotion=emotion or "neutral")

        generate_phrase(ctx_override or "dialogue_reply", _cb,
                        user_message=text,
                        music_track=wf["track_str"],
                        window_title=wf["window_title"],
                        window_exe=wf["window_exe"],
                        window_minutes=wf["window_minutes"],
                        workflow_context=wf["text"],
                        chat_history=history,
                        weather=wf.get("weather", ""),
                        vault_notes=obsidian.get_recent_notes(3))

    def _on_tg_photo(self, photo_bytes: bytes, chat_id: int) -> None:
        """Входящая картинка/мем из Telegram — Юки реагирует."""
        self.root.after(0, lambda: self._handle_tg_photo(photo_bytes))

    def _handle_tg_photo(self, photo_bytes: bytes) -> None:
        if self._sleeping:
            return
        if self._llm_busy:
            tg_bot.send_message("...")
            return
        self._llm_busy = True
        b64 = base64.b64encode(photo_bytes).decode()
        wf = self._build_workflow_context()
        history = tg_bot.get_tg_history()

        def _cb(phrase, emotion, _t2, _e2):
            self._llm_busy = False
            result = phrase or "Хм."
            clean = result.replace("\n", " ")
            tg_bot.add_to_history("assistant", clean)
            tg_bot.send_message(clean, emotion=emotion or "neutral")

        generate_phrase("tg_meme", _cb,
                        user_message="[картинка]",
                        image_b64=b64,
                        chat_history=history,
                        music_track=wf["track_str"],
                        weather=wf.get("weather", ""))
