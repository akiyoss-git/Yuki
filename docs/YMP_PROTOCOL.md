# 🧩 Yuki Mod Protocol (YMP)

**Статус:** ✅ Работает  
**Версия:** 1.0  
**Дата:** 27.03.2026

---

## 📋 Описание

YMP — универсальный протокол для создания модулей Юки с поддержкой:

- **Кастомных хуков** — создавай свои события
- **Источников данных** — webhook, WebSocket, polling, file watch, clipboard
- **Действий (Actions)** — функции которые могут вызывать модули
- **Контекста** — общее хранилище данных для модулей
- **Фильтров** — substring, regex, function filters
- **Приоритетов** — контролируй порядок выполнения

---

## 🚀 Быстрый старт

### 1. Базовый модуль

```python
# mods/my_mod.py
def setup(api):
    @api.on("startup")
    def on_startup():
        api.show_phrase("Модуль загружен!", "happy")
    
    @api.on("hover")
    def on_hover():
        api.show_phrase("Не подглядывай!", "smug")
```

### 2. Модуль с кастомным хуком

```python
# mods/custom_hook.py
def setup(api):
    # Регистрируем кастомный хук
    api.register_hook("game_event", arg_types=(str, dict))
    
    # Подписываемся на хук
    @api.on("game_event", "achievement")  # фильтр по первому аргументу
    def on_achievement(event_type, data):
        api.show_phrase(f"Достижение: {data['name']}!", "happy")
    
    # Триггерим хук (например, из другого места)
    api.call_action("trigger_achievement", {"name": "Первая кровь"})
```

### 3. Модуль с вебхуком

```python
# mods/webhook_mod.py
from core.ymp_sources import WebhookSource

def setup(api):
    # Создаём webhook на порту 8765
    webhook = WebhookSource(port=8765)
    api.create_source("webhook", webhook)
    
    # Подписка на события
    @api.on("webhook_request")
    def on_request(method, path, body):
        if path == "/notify":
            api.show_phrase(body.get("message", ""), "pleased")
```

### 4. Модуль с polling

```python
# mods/weather_poller.py
from core.ymp_sources import PollingSource
import requests

class WeatherSource(PollingSource):
    def poll(self):
        response = requests.get("https://api.weather.com/...")
        return {"temp": response.json()["temp"]}
    
    def on_data(self, data):
        if data["temp"] < -10:
            self.trigger("cold_weather", data["temp"])

def setup(api):
    api.create_source("weather", WeatherSource(interval=30))
    
    @api.on("cold_weather")
    def on_cold(temp):
        api.show_phrase(f"На улице {temp}°! Сиди дома.", "annoyed")
```

---

## 📚 API

### Регистрация хуков

```python
# Базовый хук
api.register_hook("my_hook")

# С типизацией
api.register_hook("user_action", arg_types=(str, int))

# С описанием и приоритетом
api.register_hook(
    "important_event",
    arg_types=(str,),
    description="Важное событие",
    priority=10,  # Выполнится раньше обычных
)
```

### Подписка на хуки

```python
# Без фильтра
@api.on("my_hook")
def handler(arg1, arg2):
    pass

# С фильтром по подстроке
@api.on("my_hook", "substring")  # filter_val в arg1
def handler(arg1, arg2):
    pass

# С кастомным фильтром
filter = api.create_regex_filter(r"^start.*")
api.register_handler("my_hook", handler, filters=[filter])
```

### Источники

```python
from core.ymp_sources import (
    WebhookSource,
    WebSocketSource,
    FileWatchSource,
    ClipboardSource,
    SystemEventSource,
    PollingSource,
)

# Webhook
api.create_source("webhook", WebhookSource(port=8765))

# WebSocket
api.create_source("ws", WebSocketSource("ws://localhost:8765"))

# File watch
api.create_source("watcher", FileWatchSource(["mods/"]))

# Clipboard
api.create_source("clipboard", ClipboardSource(poll_interval=1.0))

# System events
api.create_source("system", SystemEventSource())

# Polling
class MySource(PollingSource):
    def poll(self):
        return {"data": "value"}
    
    def on_data(self, data):
        self.trigger("my_event", data)

api.create_source("poller", MySource(interval=60))
```

### Действия (Actions)

```python
# Регистрация действия
@api.register_action("send_notification")
def send_notification(title: str, message: str):
    api.show_phrase(f"{title}: {message}", "neutral")

# Вызов действия
api.call_action("send_notification", "Заголовок", "Текст")

# Проверка наличия
if api.has_action("send_notification"):
    api.call_action(...)
```

### Контекст

```python
# Установка значения
api.set_context("player_name", "Саша")
api.set_context("game_score", 100)

# Получение
name = api.get_context("player_name", "Неизвестно")
score = api.get_context("game_score", 0)

# Проверка
if api.get_context("is_admin", False):
    ...

# Удаление
api.delete_context("temp_data")

# Контекст модуля
with api.module_context("my_mod") as ctx:
    ctx.on_cleanup(lambda: print("Модуль выгружается"))
    ctx.set_data("key", "value")  # Сохраняется в mod.my_mod.key
    value = ctx.get_data("key")
```

### Фильтры

```python
# Substring фильтр
@api.on("open", "steam")  # app содержит "steam"
def on_steam(app):
    ...

# Regex фильтр
filter = api.create_regex_filter(r"^Lineage.*")
api.register_handler("open", on_lineage, filters=[filter])

# Function фильтр
def is_game_app(app):
    return app in ["l2.exe", "hearthstone.exe"]

filter = api.create_function_filter(is_game_app)
api.register_handler("open", on_game, filters=[filter])
```

---

## 🎯 Встроенные хуки

| Хук | Аргументы | Описание |
|-----|-----------|----------|
| `startup` | `()` | При запуске приложения |
| `periodic` | `()` → `bool` | Каждый цикл фраз |
| `hover` | `()` | Мышь наведена на спрайт |
| `open` | `(app: str)` | Новое приложение в фокусе |
| `close` | `(app: str)` | Приложение потеряло фокус |
| `music` | `(title, artist)` | Новый трек |
| `watch` | `(title)` | Новое видео/аниме |
| `right_click_menu` | `(menu)` | Контекстное меню |
| `tg_message` | `(text)` | Сообщение из Telegram |
| `message` | `(text)` → `bool` | Сообщение в диалоге |

---

## 🔌 Источники данных

### WebhookSource

HTTP webhook для внешних событий.

```python
WebhookSource(port=8765, host="localhost")
```

**Хуки:**
- `webhook_request(method, path, body)`

### WebSocketSource

WebSocket клиент.

```python
WebSocketSource(url="ws://localhost:8765/events")
```

**Хуки:**
- `websocket_message(data)`

### FileWatchSource

Мониторинг файлов.

```python
FileWatchSource(paths=["mods/", "config/"])
```

**Хуки:**
- `file_created(path)`
- `file_modified(path)`
- `file_deleted(path)`
- `file_moved(src_path, dest_path)`

### ClipboardSource

Буфер обмена.

```python
ClipboardSource(poll_interval=1.0)
```

**Хуки:**
- `clipboard_change(text)`

### SystemEventSource

Системные события Windows.

```python
SystemEventSource()
```

**Хуки:**
- `focus_change(app_name, title)`

### PollingSource

Базовый класс для polling источников.

```python
class MySource(PollingSource):
    def poll(self):
        return data
    
    def on_data(self, data):
        self.trigger("my_event", data)

MySource(interval=60.0)
```

---

## 📊 Схема работы

```
┌──────────────────────────────────────────────────────────────┐
│ Модуль: setup(api)                                           │
│   → register_hook("game_event")                              │
│   → create_source("game", GameSource())                      │
│   → on("game_event") → handler                               │
│   → register_action("unlock", handler)                       │
└──────────────────────────────────────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────────┐
│ YMP Registry                                                 │
│   hooks: {"game_event": YMPHook, ...}                        │
│   handlers: {"game_event": [(priority, handler, filters)]}   │
│   sources: {"game": GameSource(), ...}                       │
│   actions: {"unlock": YMPAction, ...}                        │
│   context: {"key": value, ...}                               │
└──────────────────────────────────────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────────┐
│ Источник: GameSource                                         │
│   → poll() → data                                            │
│   → on_data(data)                                            │
│   → trigger("game_event", "achievement", {...})              │
└──────────────────────────────────────────────────────────────┘
                           ↓
┌──────────────────────────────────────────────────────────────┐
│ Обработчики с фильтрами                                      │
│   → handler1("achievement", {...})  ← фильтр "achievement"   │
│   → handler2("achievement", {...})  ← без фильтра            │
│   → handler3(...) skipped  ← фильтр не прошёл                │
└──────────────────────────────────────────────────────────────┘
```

---

## 🛠️ Troubleshooting

### "Хук не вызывается"

1. Проверь регистрацию: `api.register_hook("name")`
2. Проверь подписку: `@api.on("name")`
3. Проверь типы аргументов: `arg_types=(str, int)`
4. Проверь фильтры: возможно фильтр не проходит

### "Источник не работает"

1. Проверь `source.start()` вызван
2. Проверь зависимости (например, `websocket-client`)
3. Смотри логи: `debug.log → [ymp.*]`

### "Действие не вызывается"

1. Проверь регистрацию: `api.register_action("name", handler)`
2. Проверь наличие: `api.has_action("name")`
3. Проверь типы аргументов

---

## 📝 Примеры модулей

См. `mods/examples/` за примерами:

- `basic_mod.py` — базовый модуль
- `webhook_mod.py` — webhook сервер
- `websocket_mod.py` — WebSocket клиент
- `polling_mod.py` — polling источник
- `custom_hook.py` — кастомные хуки
- `actions_mod.py` — действия

---

## 🔗 Ссылки

- [HOTSWAP_MODULES.md](HOTSWAP_MODULES.md) — Hot Swap система
- [PLUGPLAY.md](mods/PLUGPLAY.md) — Plug & Play
- [SESSION_SUMMARY.md](SESSION_SUMMARY.md) — Итоги сессии

---

*Теги: #ymp #протокол #модули #api #hooks #sources*
