from __future__ import annotations

import random

from services.llm import generate_phrase
from config import SHY_EMOTIONS, POKE_RESET_MS, POKE_SULK_MIN_MS, POKE_SULK_MAX_MS


class PokeMixin:
    def _poke_reset(self) -> None:
        """Сброс poke-состояния после паузы."""
        self._poke_level     = 0
        self._poke_reset_job = None

    def _poke_end_sulk(self) -> None:
        """Конец молчания -- возвращаемся в норму."""
        self._poke_level    = 0
        self._poke_sulk_job = None
        self._set_emotion("neutral", "not shy")

    def _accept_apology(self) -> None:
        """50% -- прощает нехотя, 50% -- отказывает и продолжает дуться."""
        if self._poke_level != 3:
            return
        self._llm_busy = True
        forgives = random.random() < 0.5

        if forgives:
            if self._poke_sulk_job:
                self.root.after_cancel(self._poke_sulk_job)
                self._poke_sulk_job = None
            self._poke_level = 0

            def _cb(text, emotion, t2, e2):
                self._llm_busy = False
                em  = emotion or "annoyed"
                shy = "shy" if em in SHY_EMOTIONS else "not shy"
                phrase = text if text else "Ладно. Забыли."
                self.root.after(0, lambda: self._show_phrase(phrase, em, shy))
                cooldown = random.randint(4 * 60_000, 7 * 60_000)
                self.root.after(cooldown, lambda: self._set_emotion("neutral", "not shy"))

            generate_phrase("apology", _cb)

        else:
            # не прощает -- annoyed на секунду, потом обратно в deadpan
            def _cb(text, emotion, t2, e2):
                self._llm_busy = False
                em     = emotion or "annoyed"
                phrase = text if text else "Нет."
                self.root.after(0, lambda: self._show_reject(phrase, em))

            generate_phrase("apology_reject", _cb)

    def _show_reject(self, text: str, emotion: str) -> None:
        """Показывает отказ и возвращается в deadpan."""
        self._show_phrase(text, emotion, "very shy")
        self.root.after(4_000, lambda: self._set_emotion("deadpan", "very shy"))

    def _cancel_poke_reset(self) -> None:
        if self._poke_reset_job:
            self.root.after_cancel(self._poke_reset_job)
            self._poke_reset_job = None

    def _handle_poke(self) -> None:
        """Логика тыканий."""
        if self._poke_level == 3:
            return   # молчит, игнорирует

        if self._poke_level == 0:
            # первый тык -> shy + LLM poke_1
            self._poke_level = 1
            self._cancel_poke_reset()
            self._poke_reset_job = self.root.after(POKE_RESET_MS, self._poke_reset)
            self._llm_busy = True

            def _cb(text, emotion, t2, e2):
                self._llm_busy = False
                shy_lv = "shy"
                em = emotion or "surprised"
                if text is None:
                    self.root.after(0, lambda: self._show_phrase("Эй.", em, shy_lv))
                else:
                    self.root.after(0, lambda: self._show_phrase(text, em, shy_lv))

            generate_phrase("poke_1", _cb)

        elif self._poke_level == 1:
            # второй тык -> very shy + LLM poke_2
            self._poke_level = 2
            self._cancel_poke_reset()
            self._poke_reset_job = self.root.after(POKE_RESET_MS, self._poke_reset)
            self._llm_busy = True

            def _cb(text, emotion, t2, e2):
                self._llm_busy = False
                shy_lv = "very shy"
                em = emotion or "annoyed"
                if text is None:
                    self.root.after(0, lambda: self._show_phrase("Хватит!", em, shy_lv))
                else:
                    self.root.after(0, lambda: self._show_phrase(text, em, shy_lv))

            generate_phrase("poke_2", _cb)

        elif self._poke_level == 2:
            # третий тык -> sulking: very shy/deadpan, молчит 3-4 мин
            self._poke_level = 3
            self._cancel_poke_reset()
            self.bubble.hide(cancel=True)
            self._cancel_emotion_reset()
            self._set_emotion("deadpan", "very shy")
            sulk_ms = random.randint(POKE_SULK_MIN_MS, POKE_SULK_MAX_MS)
            self._poke_sulk_job = self.root.after(sulk_ms, self._poke_end_sulk)
