"""
Morning Greetings — сервис утренних приветствий Юки.

Возможности:
- Отправка доброго утра в Telegram (6-11 утра)
- Маркер отправленных приветствий (раз в день)
- Генерация фразы через LLM

Использование:
    from services.morning_greetings import MorningGreetings
    
    greetings = MorningGreetings(app)
    greetings.send_if_morning()  # отправить если утро
"""

from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from core import log
from services import tg_bot
from services.llm import generate_phrase

# Путь к маркеру отправленных приветствий
VAULT = Path(__file__).parent.parent / "memory" / "Yuki"
MARKER_FILE = VAULT / ".morning_sent.txt"


class MorningGreetings:
    """
    Сервис утренних приветствий.
    
    Атрибуты:
        app: Приложение (нужен для root.after)
    """
    
    def __init__(self, app: Any):
        self.app = app
        self._greet_job: Optional[str] = None
    
    def _is_morning(self) -> bool:
        """Проверяет сейчас ли утро (6-11 часов)."""
        h = datetime.now().hour
        return 6 <= h < 11
    
    def _already_sent_today(self) -> bool:
        """Проверяет отправлено ли уже приветствие сегодня."""
        if not MARKER_FILE.exists():
            return False
        
        today = datetime.now().strftime("%Y-%m-%d")
        return MARKER_FILE.read_text().strip() == today
    
    def _mark_as_sent(self) -> None:
        """Отмечает что приветствие отправлено."""
        today = datetime.now().strftime("%Y-%m-%d")
        try:
            MARKER_FILE.write_text(today)
        except Exception as e:
            log.debug(f"[morning] ошибка записи маркера: {e}")
    
    def _send_greeting(self) -> None:
        """Отправляет приветствие в Telegram."""
        def _cb(phrase, emotion, _t2, _e2):
            result = phrase or "Доброе утро."
            tg_bot.send_message(result.replace("\n", " "), emotion=emotion or "neutral")
            self._mark_as_sent()
            log.debug("[morning] приветствие отправлено")
        
        generate_phrase("morning_greet", _cb, weather=None)
    
    def send_if_morning(self) -> None:
        """Отправляет приветствие если утро и ещё не отправлено."""
        if self._is_morning() and not self._already_sent_today():
            log.debug("[morning] время для приветствия")
            # Небольшая задержка чтобы Юки успела загрузиться
            self._greet_job = self.app.root.after(2000, self._send_greeting)
        else:
            if not self._is_morning():
                log.debug("[morning] не время для приветствия")
            else:
                log.debug("[morning] уже отправлено сегодня")
    
    def schedule_reminder(self) -> None:
        """Планирует напоминание проверить утро."""
        # Проверяем каждый час
        if self._greet_job:
            self.app.root.after_cancel(self._greet_job)
        self._greet_job = self.app.root.after(60 * 60_000, self.send_if_morning)


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_service: Optional[MorningGreetings] = None


def init(app: Any) -> MorningGreetings:
    """Инициализирует глобальный сервис приветствий."""
    global _service
    _service = MorningGreetings(app)
    return _service


def get_service() -> Optional[MorningGreetings]:
    """Возвращает глобальный сервис приветствий."""
    return _service


def send_if_morning() -> None:
    """Отправляет приветствие если утро."""
    if _service:
        _service.send_if_morning()
