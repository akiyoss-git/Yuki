"""
Polling Mod — пример polling источника для Юки.

Опрашивает API каждые 30 секунд и реагирует на изменения.

Пример: мониторинг времени и погоды.
"""

from core.ymp_sources import PollingSource
from datetime import datetime


class TimeSource(PollingSource):
    """Источник времени — проверяет каждый час."""
    
    def __init__(self):
        super().__init__(interval=60.0, name="TimeSource")
        self._last_hour = None
    
    def poll(self):
        now = datetime.now()
        return {
            "hour": now.hour,
            "minute": now.minute,
            "day_part": self._get_day_part(now.hour),
        }
    
    def _get_day_part(self, hour: int) -> str:
        if 0 <= hour < 6:
            return "ночь"
        elif 6 <= hour < 12:
            return "утро"
        elif 12 <= hour < 18:
            return "день"
        else:
            return "вечер"
    
    def on_data(self, data):
        # Реагируем на смену часа
        if data["hour"] != self._last_hour:
            self._last_hour = data["hour"]
            
            if data["hour"] == 9:
                self.trigger("morning_greeting", data)
            elif data["hour"] == 23:
                self.trigger("night_warning", data)
            elif data["hour"] == 3:
                self.trigger("late_night", data)


def setup(api):
    # Регистрируем кастомные хуки
    api.register_hook("morning_greeting", arg_types=(dict,))
    api.register_hook("night_warning", arg_types=(dict,))
    api.register_hook("late_night", arg_types=(dict,))
    
    # Создаём источник
    time_source = TimeSource()
    api.create_source("time", time_source)
    
    # Подписываемся на события
    @api.on("morning_greeting")
    def on_morning(data):
        api.show_phrase("Доброе утро. Надеюсь, выспался?", "pleased")
    
    @api.on("night_warning")
    def on_night(data):
        api.show_phrase("Уже 23:00. Пора спать.", "annoyed")
    
    @api.on("late_night")
    def on_late_night(data):
        api.show_phrase("3 часа ночи? Серьёзно?", "angry")
