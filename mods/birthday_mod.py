# --- YMP-METADATA ---
# name: Birthday Mod
# version: 1.0.0
# requires:
# description: Дни рождения для Юки — добавление и уведомления о днях рождения
# --- END-METADATA ---

"""
Birthday Mod — модуль дней рождений для Юки.

Возможности:
- Добавление дней рождений через диалог
- Просмотр предстоящих дней рождений
- Автоматические поздравления в день рождения

Использование:
    "у Паши день рождения 3 мая"
    "у меня др 15 марта"
    "какие дни рождения скоро?"
"""

from services import birthdays as birthday_service


def setup(api):
    """Инициализация модуля дней рождений."""
    
    # Устанавливаем callback на день рождения
    birthday_service.set_callback(lambda b: api.root.after(
        0, lambda: _on_birthday(api, b)
    ))
    
    @api.on("startup")
    def on_startup():
        # Проверяем дни рождения при старте (только если сегодня чей-то ДР)
        today = birthday_service.get_today()
        if today:
            names = ", ".join(b.name for b in today)
            api.show_phrase(f"Сегодня дни рождения: {names}", "happy")
    
    @api.on("tg_message")
    def on_tg_message(text: str):
        """Обработка команд в Telegram."""
        lower = text.lower()
        
        # "какие дни рождения скоро?"
        if any(phrase in lower for phrase in ["дни рождения", "дни рожденья", "кто скоро"]):
            status = birthday_service.get_service().get_status_text()
            api.send_tg(status, emotion="neutral")
            return True
        
        # "добавь день рождения"
        if "добавь день рождения" in lower or "запомни день рождения" in lower:
            # Пытаемся распарсить текст
            result = birthday_service.get_service().parse_from_text(text)
            if result:
                name, month, day = result
                if name:
                    birthday_service.add(name, month, day)
                    api.send_tg(f"Запомнила: {name} — {day}.{month:02d}", emotion="pleased")
                else:
                    api.send_tg("Напиши имя: 'у Паши др 3 мая'", emotion="deadpan")
            else:
                api.send_tg("Например: 'у Паши др 3 мая' или 'у меня др 15 марта'", emotion="deadpan")
            return True
        
        # "удали день рождения X"
        if "удали день рождения" in lower:
            match = re.search(r"удали день рождения\s+(\w+)", lower)
            if match:
                name = match.group(1)
                if birthday_service.get_service().remove(name):
                    api.send_tg(f"Удалила день рождения {name}", emotion="neutral")
                else:
                    api.send_tg(f"Не нашла день рождения {name}", emotion="deadpan")
            return True
    
    @api.register_action("add_birthday")
    def add_birthday(name: str, month: int, day: int):
        """
        Добавить день рождения.
        
        Args:
            name: Имя
            month: Месяц (1-12)
            day: День (1-31)
        """
        return birthday_service.add(name, month, day)
    
    @api.register_action("get_today_birthdays")
    def get_today_birthdays():
        """Получить сегодняшние дни рождения."""
        return birthday_service.get_today()


def _on_birthday(api, birthday):
    """Срабатывание дня рождения."""
    # Отправляем поздравление в Telegram
    api.send_tg(f"🎂 У {birthday.name} день рождения!", emotion="happy")
    
    # Показываем фразу если Юки не спит
    if not api.is_away:
        api.show_phrase(f"С днём рождения, {birthday.name}!", "happy")
