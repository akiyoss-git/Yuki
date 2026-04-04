# Yuki Mod Protocol (YMP)

**Статус:** работает
**Версия:** 1.1
**Дата:** 04.04.2026

---

## Описание

YMP — протокол создания модулей Юки. Каждый мод — файл `.py` в папке `mods/` с функцией `setup(api)`.

---

## Быстрый старт

### Базовый мод

```python
# mods/my_mod.py
def setup(api):
    @api.on("startup")
    def on_startup():
        api.show_phrase("Мод загружен!", "happy")

    @api.on("hover")
    def on_hover():
        api.show_phrase("Не подглядывай!", "smug")
```

### Фильтр по подстроке

```python
def setup(api):
    @api.on("open", "steam")       # только когда "steam" в имени приложения
    def on_steam(app):
        api.show_phrase("Стим?", "smug")

    @api.on("music", "radiohead")  # только когда "radiohead" в треке
    def on_rh(title, artist):
        api.show_phrase(f"О, {title}.", "pleased")
```

### Реакция на сообщение (stop-on-True)

```python
def setup(api):
    @api.on("message")
    def on_msg(text):
        if "включи свет" in text.lower():
            # ... управление освещением ...
            api.show_phrase("Включила!", "happy")
            return True   # остановить обработку — Юки не будет отвечать через LLM
```

---

## API

### Хуки

```python
# Подписаться без фильтра
@api.on("open")
def handler(app): ...

# Подписаться с фильтром (подстрока, case-insensitive)
@api.on("open", "steam")
def handler(app): ...
```

### Встроенные хуки

| Хук | Аргументы | Возврат | Описание |
|-----|-----------|---------|----------|
| `startup` | `()` | — | Запуск приложения |
| `periodic` | `()` | `bool` | Каждый цикл фраз; True подавляет фразу |
| `hover` | `()` | — | Мышь наведена на спрайт |
| `open` | `(app: str)` | — | Новое приложение в фокусе |
| `close` | `(app: str)` | — | Приложение потеряло фокус |
| `music` | `(title, artist)` | — | Новый трек |
| `watch` | `(title)` | — | Новое видео/аниме |
| `right_click_menu` | `(menu)` | — | Контекстное меню |
| `tg_message` | `(text)` | — | Сообщение из Telegram |
| `message` | `(text)` | `bool` | Сообщение в диалоге; True подавляет ответ LLM |

**Stop-on-True:** `fire()` останавливает обработку на первом обработчике, вернувшем `True`. Используй это для перехвата команд в `message`.

### Отображение

```python
api.show_phrase("Текст", "happy")     # показать фразу с эмоцией
api.set_emotion("smug", "not shy")    # сменить эмоцию
```

Эмоции: `neutral`, `happy`, `smug`, `annoyed`, `pleased`, `sad`, `angry`.

### Коммуникация

```python
api.send_tg("Текст")                  # отправить в Telegram пользователю
api.send_message("Текст")             # ввести сообщение в диалог Юки
```

### Управление состоянием

```python
api.go_sleep()                        # перевести в режим сна
api.set_recording(True/False)         # показать иконку записи
```

### Свойства (read-only)

```python
api.is_away          # bool — режим отсутствия
api.is_pomo_running  # bool — помодоро активен
api.is_busy          # bool — LLM занят
api.current_emotion  # str — текущая эмоция
api.current_app      # str — активное приложение
api.current_music    # str — текущий трек
api.root             # tkinter root (для продвинутого использования)
api.canvas           # tkinter canvas
```

### Планирование

```python
api.schedule(1000, fn)   # запустить fn через 1000 мс на tkinter-потоке
```

### Touch zones

```python
def setup(api):
    def on_ear(ticks):
        if ticks == 1:
            api.show_phrase("Не трогай уши.", "annoyed")
    api.register_touch_zone(0, 70, on_ear)  # y_start, y_end от верха спрайта
```

---

## YMP расширения (кастомные хуки, источники, действия)

### Кастомный хук

```python
def setup(api):
    api.register_hook("game_event", arg_types=(str, dict))

    @api.on("game_event", "achievement")
    def on_achievement(event_type, data):
        api.show_phrase(f"Достижение: {data['name']}!", "happy")
```

### Источники данных

```python
from core.ymp_sources import WebhookSource, PollingSource

# Webhook
def setup(api):
    api.create_source("webhook", WebhookSource(port=8765))

    @api.on("webhook_request")
    def on_request(method, path, body):
        if path == "/notify":
            api.show_phrase(body.get("message", ""), "pleased")

# Polling
class MySource(PollingSource):
    def poll(self):
        return {"data": "value"}

    def on_data(self, data):
        self.trigger("my_event", data)

def setup(api):
    api.create_source("poller", MySource(interval=60))
```

### Действия

```python
def setup(api):
    @api.register_action("send_notification")
    def send_notification(title: str, message: str):
        api.show_phrase(f"{title}: {message}", "neutral")

    # Вызов из другого места
    api.call_action("send_notification", "Заголовок", "Текст")
```

### Контекст

```python
api.set_context("player_name", "Саша")
name = api.get_context("player_name", "Неизвестно")
```

---

## Метаданные мода (YMP-METADATA)

```python
# --- YMP-METADATA ---
# name: My Mod
# version: 1.0
# requires: requests>=2.28.0
# --- END-METADATA ---

def setup(api):
    ...
```

Если зависимости не установлены — мод пропускается с предупреждением.

---

## Пример: Яндекс Умный дом

```python
# mods/yandex_smart_home.py (фрагмент)
def setup(api):
    @api.on("message")
    def on_message(text):
        t = text.lower()
        if "включи свет" in t:
            _turn_on_lights()
            api.show_phrase("Включила свет.", "happy")
            return True
        if "выключи свет" in t:
            _turn_off_lights()
            api.show_phrase("Выключила.", "neutral")
            return True
```

---

## Ссылки

- [YUKI_MODULAR_ARCHITECTURE.md](YUKI_MODULAR_ARCHITECTURE.md) — архитектура
- [HOTSWAP_MODULES.md](HOTSWAP_MODULES.md) — Hot Swap
- [PLUGPLAY.md](PLUGPLAY.md) — Plug & Play
