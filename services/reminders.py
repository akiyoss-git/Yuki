"""
Reminders — сервис напоминаний для Юки.

Возможности:
- Планирование напоминаний по времени
- Хранение в .reminders.json
- Проверка сработавших напоминаний
- Интеграция с Telegram

Использование:
    from services.reminders import ReminderService
    
    reminders = ReminderService()
    reminders.schedule(30, "Выпить воду")  # через 30 минут
    reminders.check()  # проверить сработавшие
"""

import json
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional

from core import log

# Путь к хранилищу напоминаний
from config import MEMORY_DIR as VAULT
REMINDERS_FILE = VAULT / ".reminders.json"


class Reminder:
    """Одно напоминание."""
    
    def __init__(
        self,
        text: str,
        fire_at: float,
        reminder_id: str = None,
        created: float = None,
        fired: bool = False,
    ):
        self.id = reminder_id or str(uuid.uuid4())[:8]
        self.text = text
        self.fire_at = fire_at  # timestamp когда должно сработать
        self.created = created or time.time()
        self.fired = fired  # было ли уже выполнено
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "fire_at": self.fire_at,
            "created": self.created,
            "fired": self.fired,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "Reminder":
        return cls(
            text=data["text"],
            fire_at=data["fire_at"],
            reminder_id=data.get("id"),
            created=data.get("created"),
            fired=data.get("fired", False),
        )
    
    def is_due(self) -> bool:
        """Проверяет наступило ли время напоминания."""
        return time.time() >= self.fire_at
    
    def time_until_due(self) -> float:
        """Время до срабатывания в секундах."""
        return max(0, self.fire_at - time.time())
    
    def __str__(self) -> str:
        delta = self.time_until_due()
        if delta < 60:
            when = f"через {int(delta)} сек"
        elif delta < 3600:
            when = f"через {int(delta / 60)} мин"
        else:
            when = f"через {int(delta / 3600)} ч"
        return f"[{self.id}] {when}: {self.text}"


class ReminderService:
    """
    Сервис управления напоминаниями.
    
    Атрибуты:
        on_reminder: Callback при срабатывании напоминания
                     on_reminder(reminder: Reminder) -> None
    """
    
    def __init__(self):
        self._reminders: List[Reminder] = []
        self.on_reminder: Optional[Callable[[Reminder], None]] = None
        self._load()
    
    def _load(self) -> None:
        """Загружает напоминания из файла."""
        self._reminders = []

        if not REMINDERS_FILE.exists():
            return

        try:
            data = json.loads(REMINDERS_FILE.read_text(encoding="utf-8"))
            
            # Поддержка старого формата (просто список)
            if isinstance(data, list):
                reminders_list = data
            else:
                # Новый формат: {"reminders": [...]}
                reminders_list = data.get("reminders", [])
            
            for item in reminders_list:
                self._reminders.append(Reminder.from_dict(item))
            log.debug(f"[reminders] загружено {len(self._reminders)} напоминаний")
        except Exception as e:
            log.debug(f"[reminders] ошибка загрузки: {e}")
    
    def _save(self) -> None:
        """Сохраняет напоминания в файл."""
        try:
            data = {
                "updated": datetime.now().isoformat(),
                "reminders": [r.to_dict() for r in self._reminders],
            }
            REMINDERS_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as e:
            log.debug(f"[reminders] ошибка сохранения: {e}")
    
    def schedule(self, delay_minutes: int, text: str) -> Reminder:
        """
        Планирует напоминание.
        
        Args:
            delay_minutes: Через сколько минут
            text: Текст напоминания
        
        Returns:
            Созданное напоминание
        """
        fire_at = time.time() + (delay_minutes * 60)
        reminder = Reminder(text=text, fire_at=fire_at)
        self._reminders.append(reminder)
        self._save()
        log.debug(f"[reminders] запланировано: {reminder}")
        return reminder
    
    def schedule_at(self, dt: datetime, text: str) -> Reminder:
        """
        Планирует напоминание на конкретное время.
        
        Args:
            dt: Дата и время когда напомнить
            text: Текст напоминания
        
        Returns:
            Созданное напоминание
        """
        fire_at = dt.timestamp()
        reminder = Reminder(text=text, fire_at=fire_at)
        self._reminders.append(reminder)
        self._save()
        log.debug(f"[reminders] запланировано на {dt}: {reminder}")
        return reminder
    
    def check(self) -> List[Reminder]:
        """
        Проверяет сработавшие напоминания.
        
        Returns:
            Список напоминаний которые должны сработать
        """
        due = []
        
        for reminder in self._reminders:
            if not reminder.fired and reminder.is_due():
                reminder.fired = True
                due.append(reminder)
                
                if self.on_reminder:
                    try:
                        self.on_reminder(reminder)
                    except Exception as e:
                        log.debug(f"[reminders] ошибка callback: {e}")
        
        if due:
            self._save()
            log.debug(f"[reminders] сработало {len(due)} напоминаний")
        
        return due
    
    def get_pending(self) -> List[Reminder]:
        """
        Возвращает ожидающие напоминания.
        
        Returns:
            Список напоминаний которые ещё не сработали
        """
        return [r for r in self._reminders if not r.fired]
    
    def get_all(self) -> List[Reminder]:
        """Возвращает все напоминания."""
        return list(self._reminders)
    
    def cancel(self, reminder_id: str) -> bool:
        """
        Отменяет напоминание по ID.
        
        Args:
            reminder_id: ID напоминания
        
        Returns:
            True если найдено и отменено
        """
        for i, r in enumerate(self._reminders):
            if r.id == reminder_id:
                self._reminders.pop(i)
                self._save()
                log.debug(f"[reminders] отменено: {reminder_id}")
                return True
        return False
    
    def cancel_all(self) -> int:
        """
        Отменяет все напоминания.
        
        Returns:
            Количество отменённых напоминаний
        """
        count = len(self._reminders)
        self._reminders.clear()
        self._save()
        log.debug(f"[reminders] отменено {count} напоминаний")
        return count
    
    def cleanup(self) -> int:
        """
        Удаляет выполненные напоминания старше 1 дня.
        
        Returns:
            Количество удалённых напоминаний
        """
        cutoff = time.time() - (24 * 3600)
        original = len(self._reminders)
        
        self._reminders = [
            r for r in self._reminders
            if not r.fired or r.fire_at > cutoff
        ]
        
        removed = original - len(self._reminders)
        if removed > 0:
            self._save()
            log.debug(f"[reminders] удалено {removed} старых напоминаний")
        
        return removed
    
    def get_status_text(self) -> str:
        """
        Возвращает текстовый статус напоминаний.
        
        Returns:
            Строка со статусом
        """
        pending = self.get_pending()
        
        if not pending:
            return "Нет ожидающих напоминаний"
        
        lines = [f"📌 Напоминаний: {len(pending)}"]
        
        for r in sorted(pending, key=lambda x: x.fire_at):
            delta = r.time_until_due()
            if delta < 60:
                when = f"через {int(delta)}с"
            elif delta < 3600:
                when = f"через {int(delta / 60)}м"
            else:
                when = f"через {int(delta / 3600)}ч"
            
            lines.append(f"  {when}: {r.text}")
        
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_service: Optional[ReminderService] = None


def get_service() -> ReminderService:
    """Возвращает глобальный сервис напоминаний."""
    global _service
    if _service is None:
        _service = ReminderService()
    return _service


def schedule(delay_minutes: int, text: str) -> Reminder:
    """
    Планирует напоминание.
    
    Args:
        delay_minutes: Через сколько минут
        text: Текст напоминания
    
    Returns:
        Созданное напоминание
    """
    return get_service().schedule(delay_minutes, text)


def check() -> List[Reminder]:
    """
    Проверяет сработавшие напоминания.
    
    Returns:
        Список сработавших напоминаний
    """
    return get_service().check()


def set_callback(callback: Callable[[Reminder], None]) -> None:
    """
    Устанавливает callback при срабатывании напоминания.
    
    Args:
        callback: Функция on_reminder(reminder: Reminder) -> None
    """
    get_service().on_reminder = callback
