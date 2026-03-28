"""
Birthdays — сервис дней рождений для Юки.

Возможности:
- Хранение дней рождений в .birthdays.json
- Проверка сегодняшних дней рождений
- Парсинг дней рождений из текста (LLM)
- Интеграция с Telegram

Использование:
    from services.birthdays import BirthdayService
    
    birthdays = BirthdayService()
    birthdays.add("Саша", 3, 15)  # 15 марта
    today = birthdays.get_today()  # у кого сегодня ДР
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core import log

# Путь к хранилищу дней рождений
from config import MEMORY_DIR as VAULT
BIRTHDAYS_FILE = VAULT / ".birthdays.json"


class Birthday:
    """Один день рождения."""
    
    def __init__(
        self,
        name: str,
        month: int,
        day: int,
        added: str = None,
    ):
        self.name = name
        self.month = month
        self.day = day
        self.added = added or datetime.now().strftime("%Y-%m-%d")
    
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "month": self.month,
            "day": self.day,
            "added": self.added,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "Birthday":
        return cls(
            name=data["name"],
            month=data["month"],
            day=data["day"],
            added=data.get("added"),
        )
    
    @property
    def date_str(self) -> str:
        """Дата в формате '15 марта'."""
        months_ru = {
            1: "января", 2: "февраля", 3: "марта", 4: "апреля",
            5: "мая", 6: "июня", 7: "июля", 8: "августа",
            9: "сентября", 10: "октября", 11: "ноября", 12: "декабря"
        }
        month_name = months_ru.get(self.month, "месяца")
        return f"{self.day} {month_name}"
    
    def is_today(self) -> bool:
        """Проверяет сегодня ли день рождения."""
        now = datetime.now()
        return now.month == self.month and now.day == self.day
    
    def days_until(self) -> int:
        """Дней до следующего дня рождения."""
        now = datetime.now()
        this_year_bday = datetime(now.year, self.month, self.day)
        
        if this_year_bday < now:
            # В этом году уже было, считаем на следующий год
            this_year_bday = datetime(now.year + 1, self.month, self.day)
        
        return (this_year_bday - now).days
    
    def __str__(self) -> str:
        if self.is_today():
            return f"🎂 {self.name} — сегодня!"
        else:
            days = self.days_until()
            return f"{self.name} — {self.date_str} (через {days} дн.)"


class BirthdayService:
    """
    Сервис управления днями рождениями.
    
    Атрибуты:
        on_birthday: Callback когда у кого-то день рождения
                     on_birthday(birthday: Birthday) -> None
    """
    
    def __init__(self):
        self._birthdays: List[Birthday] = []
        self.on_birthday: Optional[Callable[[Birthday], None]] = None
        self._load()
    
    def _load(self) -> None:
        """Загружает дни рождения из файла."""
        self._birthdays = []

        if not BIRTHDAYS_FILE.exists():
            return

        try:
            data = json.loads(BIRTHDAYS_FILE.read_text(encoding="utf-8"))
            
            # Поддержка старого формата (просто список)
            if isinstance(data, list):
                birthdays_list = data
            else:
                # Новый формат: {"birthdays": [...]}
                birthdays_list = data.get("birthdays", [])
            
            for item in birthdays_list:
                self._birthdays.append(Birthday.from_dict(item))
            
            log.debug(f"[birthdays] загружено {len(self._birthdays)} дней рождений")
        except Exception as e:
            log.debug(f"[birthdays] ошибка загрузки: {e}")
    
    def _save(self) -> None:
        """Сохраняет дни рождения в файл."""
        try:
            data = {
                "updated": datetime.now().isoformat(),
                "birthdays": [b.to_dict() for b in self._birthdays],
            }
            BIRTHDAYS_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as e:
            log.debug(f"[birthdays] ошибка сохранения: {e}")
    
    def add(self, name: str, month: int, day: int) -> Birthday:
        """
        Добавляет день рождения.
        
        Args:
            name: Имя человека
            month: Месяц (1-12)
            day: День (1-31)
        
        Returns:
            Добавленный день рождения
        """
        # Проверяем есть ли уже такой человек
        for b in self._birthdays:
            if b.name.lower() == name.lower():
                # Обновляем существующий
                b.month = month
                b.day = day
                self._save()
                log.debug(f"[birthdays] обновлён: {name} — {day}.{month:02d}")
                return b
        
        # Добавляем новый
        birthday = Birthday(name=name, month=month, day=day)
        self._birthdays.append(birthday)
        self._save()
        log.debug(f"[birthdays] добавлен: {name} — {day}.{month:02d}")
        return birthday
    
    def remove(self, name: str) -> bool:
        """
        Удаляет день рождения по имени.
        
        Args:
            name: Имя человека
        
        Returns:
            True если найдено и удалено
        """
        for i, b in enumerate(self._birthdays):
            if b.name.lower() == name.lower():
                self._birthdays.pop(i)
                self._save()
                log.debug(f"[birthdays] удалён: {name}")
                return True
        return False
    
    def get(self, name: str) -> Optional[Birthday]:
        """
        Ищет день рождения по имени.
        
        Args:
            name: Имя человека
        
        Returns:
            День рождения или None
        """
        for b in self._birthdays:
            if b.name.lower() == name.lower():
                return b
        return None
    
    def get_today(self) -> List[Birthday]:
        """
        Возвращает дни рождения у которых сегодня.
        
        Returns:
            Список именинников
        """
        return [b for b in self._birthdays if b.is_today()]
    
    def get_upcoming(self, days: int = 7) -> List[Birthday]:
        """
        Возвращает предстоящие дни рождения.
        
        Args:
            days: За сколько дней вперёд
        
        Returns:
            Список предстоящих дней рождений
        """
        upcoming = []
        
        for b in self._birthdays:
            if b.days_until() <= days:
                upcoming.append(b)
        
        return sorted(upcoming, key=lambda x: x.days_until())
    
    def get_all(self) -> List[Birthday]:
        """Возвращает все дни рождения."""
        return list(self._birthdays)
    
    def check(self) -> List[Birthday]:
        """
        Проверяет сегодняшние дни рождения.
        
        Returns:
            Список именинников
        """
        today = self.get_today()
        
        for b in today:
            if self.on_birthday:
                try:
                    self.on_birthday(b)
                except Exception as e:
                    log.debug(f"[birthdays] ошибка callback: {e}")
        
        if today:
            log.debug(f"[birthdays] сегодня дни рождения: {[b.name for b in today]}")
        
        return today
    
    def parse_from_text(self, text: str) -> Optional[Tuple[str, int, int]]:
        """
        Пытается извлечь день рождения из текста.
        
        Примеры:
            "у меня др 15 марта" → ("Саша", 3, 15)
            "у Паши ДР 3 мая" → ("Паша", 5, 3)
            "день рождения 20 января" → (None, 1, 20)
        
        Args:
            text: Текст для парсинга
        
        Returns:
            (name, month, day) или None
        """
        text_lower = text.lower()
        
        # Месяцы
        months = {
            "январ": 1, "феврал": 2, "март": 3, "марта": 3,
            "апрел": 4, "мая": 5, "май": 5,
            "июн": 6, "июл": 7, "август": 8,
            "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12
        }
        
        # Имя (если "у меня" → Саша)
        name = None
        if any(phrase in text_lower for phrase in ["у меня", "мой др", "моё др", "mine", "my"]):
            name = "Саша"
        
        # Ищем день и месяц
        # Паттерн: "15 марта", "3 мая", "20.01" и т.д.
        
        # Паттерн 1: "15 марта"
        for month_name, month_num in months.items():
            if month_name in text_lower:
                # Ищем число перед месяцем
                pattern = rf"(\d{{1,2}})\s*{month_name}"
                match = re.search(pattern, text_lower)
                if match:
                    day = int(match.group(1))
                    if 1 <= day <= 31:
                        return (name, month_num, day)
        
        # Паттерн 2: "15.03", "15/03", "15.03.2000"
        date_pattern = r"(\d{1,2})[.\-/](\d{1,2})"
        match = re.search(date_pattern, text)
        if match:
            day = int(match.group(1))
            month = int(match.group(2))
            if 1 <= day <= 31 and 1 <= month <= 12:
                return (name, month, day)
        
        return None
    
    def get_status_text(self) -> str:
        """
        Возвращает текстовый статус дней рождений.
        
        Returns:
            Строка со статусом
        """
        today = self.get_today()
        upcoming = self.get_upcoming(7)
        
        lines = []
        
        if today:
            lines.append(f"🎂 Сегодня: {', '.join(b.name for b in today)}!")
        
        if upcoming:
            lines.append(f"📅 Предстоящие:")
            for b in upcoming[:5]:  # Показываем до 5
                if not b.is_today():
                    lines.append(f"   {b.name} — {b.date_str} ({b.days_until()} дн.)")
        
        if not lines:
            return "Нет предстоящих дней рождений"
        
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_service: Optional[BirthdayService] = None


def get_service() -> BirthdayService:
    """Возвращает глобальный сервис дней рождений."""
    global _service
    if _service is None:
        _service = BirthdayService()
    return _service


def add(name: str, month: int, day: int) -> Birthday:
    """Добавляет день рождения."""
    return get_service().add(name, month, day)


def get_today() -> List[Birthday]:
    """Возвращает сегодняшние дни рождения."""
    return get_service().get_today()


def check() -> List[Birthday]:
    """Проверяет сегодняшние дни рождения."""
    return get_service().check()


def set_callback(callback: Callable[[Birthday], None]) -> None:
    """
    Устанавливает callback при дне рождения.
    
    Args:
        callback: Функция on_birthday(birthday: Birthday) -> None
    """
    get_service().on_birthday = callback
