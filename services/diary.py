"""
Diary — сервис дневника Юки.

Возможности:
- Автоматическая проверка нужно ли писать дневник
- Генерация записи через LLM
- Сохранение в Obsidian vault с перекрёстными ссылками

Использование:
    from services.diary import DiaryService
    
    diary = DiaryService(app)  # app нужен для root.after
    diary.start()  # запуск почасовой проверки
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from core import log
from services import obsidian
from services import music
from services import weather
from services import memory_links
from services.llm import generate_diary as llm_generate_diary

# Путь к хранилищу дневника
VAULT = Path(__file__).parent.parent / "memory" / "Yuki"
DIARY_DIR = VAULT / "Дневник"


class DiaryService:
    """
    Сервис управления дневником.
    
    Атрибуты:
        app: Приложение (нужен для root.after)
        on_diary_written: Callback после записи дневника
    """
    
    def __init__(self, app: Any):
        self.app = app
        self.on_diary_written: Optional[Callable[[str], None]] = None
        self._check_job: Optional[str] = None
    
    def _diary_written_today(self) -> bool:
        """Проверяет написан ли дневник за сегодня."""
        today = datetime.now().strftime("%Y-%m-%d")
        diary_file = DIARY_DIR / f"{today}.md"
        return diary_file.exists()
    
    def _write_diary(self) -> None:
        """Пишет дневник за сегодня."""
        track = music.get_current_track()
        track_str = f"{track[0]} — {track[1]}" if track else ""
        
        def _cb(text):
            if text:
                # Извлекаем ссылки из текста
                links = re.findall(r"\[\[([^\]]+)\]\]", text)
                
                # Очищаем текст от блока ссылок
                lines = text.split("\n")
                clean_lines = []
                in_links = False
                
                for line in lines:
                    if line.startswith("**Связанные разделы:**"):
                        in_links = True
                        continue
                    if in_links and line.startswith("- [["):
                        continue
                    if in_links and line.strip() == "":
                        in_links = False
                        continue
                    clean_lines.append(line)
                
                clean_text = "\n".join(clean_lines).strip()
                
                # Записываем с ссылками
                obsidian.write_diary(clean_text, links=links if links else None)
                
                log.debug(f"[diary] дневник за {datetime.now().strftime('%Y-%m-%d')} написан")
                
                if self.on_diary_written:
                    self.on_diary_written(clean_text)
        
        llm_generate_diary(
            pomo_sessions=self.app._pomo_today if hasattr(self.app, '_pomo_today') else 0,
            music_track=track_str,
            weather=weather.weather_str(),
            callback=_cb,
        )
    
    def _check_diary(self) -> None:
        """Проверяет нужно ли писать дневник."""
        from config import DIARY_HOUR
        
        if datetime.now().hour == DIARY_HOUR and not self._diary_written_today():
            log.debug("[diary] время писать дневник")
            self._write_diary()
        else:
            # Планируем следующую проверку через час
            self._schedule_check()
    
    def _schedule_check(self) -> None:
        """Планирует следующую проверку через час."""
        if self._check_job:
            self.app.root.after_cancel(self._check_job)
        self._check_job = self.app.root.after(60 * 60_000, self._check_diary)
    
    def start(self) -> None:
        """Запускает сервис дневника."""
        log.debug("[diary] сервис запущен")
        self._check_diary()  # Первая проверка сразу
    
    def stop(self) -> None:
        """Останавливает сервис дневника."""
        if self._check_job:
            self.app.root.after_cancel(self._check_job)
            self._check_job = None
        log.debug("[diary] сервис остановлен")


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_service: Optional[DiaryService] = None


def init(app: Any) -> DiaryService:
    """Инициализирует глобальный сервис дневника."""
    global _service
    _service = DiaryService(app)
    return _service


def get_service() -> Optional[DiaryService]:
    """Возвращает глобальный сервис дневника."""
    return _service


def start(app: Any) -> None:
    """Запускает сервис дневника."""
    service = init(app)
    service.start()


def check() -> None:
    """Проверяет нужно ли писать дневник."""
    if _service:
        _service._check_diary()
