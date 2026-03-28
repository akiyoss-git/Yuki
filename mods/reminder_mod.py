# --- YMP-METADATA ---
# name: Reminder Mod
# version: 1.0.0
# requires: 
# description: Напоминания для Юки — установка напоминаний через диалог
# --- END-METADATA ---

"""
Reminder Mod — модуль напоминаний для Юки.

Возможности:
- Установка напоминаний через диалог
- Просмотр ожидающих напоминаний
- Отмена напоминаний

Использование:
    "напомни через 30 минут выпить воду"
    "какие у меня напоминания?"
    "отмени напоминание о воде"
"""

import re
from services import reminders as reminder_service


def setup(api):
    """Инициализация модуля напоминаний."""
    
    # Устанавливаем callback на срабатывание напоминания
    reminder_service.set_callback(lambda r: api.root.after(
        0, lambda: _on_reminder_fired(api, r)
    ))
    
    @api.on("startup")
    def on_startup():
        pass  # silent init
    
    @api.on("tg_message")
    def on_tg_message(text: str):
        """Обработка команд в Telegram."""
        lower = text.lower()
        
        # "какие напоминания?"
        if any(phrase in lower for phrase in ["какие напоминания", "мои напоминания", "список напоминаний"]):
            status = reminder_service.get_service().get_status_text()
            api.send_tg(status, emotion="neutral")
            return True
        
        # "очисти напоминания"
        if "очисти напоминания" in lower or "удали все напоминания" in lower:
            count = reminder_service.get_service().cancel_all()
            api.send_tg(f"Удалено {count} напоминаний", emotion="pleased")
            return True
    
    @api.register_action("set_reminder")
    def set_reminder(minutes: int, text: str):
        """
        Установить напоминание.
        
        Args:
            minutes: Через сколько минут
            text: Текст напоминания
        """
        reminder = reminder_service.schedule(minutes, text)
        return reminder


def _on_reminder_fired(api, reminder):
    """Срабатывание напоминания."""
    # Отправляем в Telegram
    api.send_tg(f"⏰ Напоминание: {reminder.text}", emotion="neutral")
    
    # Показываем фразу если Юки не спит
    if not api.is_away:
        api.show_phrase(f"Напоминание: {reminder.text}", "neutral")
