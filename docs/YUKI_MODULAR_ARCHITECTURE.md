# Архитектура Юки

**Дата:** 04.04.2026
**Статус:** актуально

---

## Обзор

Юки — десктопный AI-маскот на Python/tkinter. Архитектура разделена на:

- **core/** — ядро: загрузчик модов, классификаторы, логирование
- **services/** — сервисы: LLM, память, TTS, Telegram, музыка
- **mods/** — моды: расширения функциональности
- **mixins/** — миксины: диалог, периодические задачи, меню

---

## Точка входа

```
app.py  →  YukiApp (tkinter)
            ├── load_mods()         # загружает mods/*.py
            ├── DialogueMixin       # диалог с LLM
            ├── PeriodicMixin       # цикл фраз
            └── ModsManagerMixin    # UI управления модами
```

---

## core/

### mods_loader.py

Центральный компонент системы модов.

**HookRegistry** — реестр хуков:
- `register(hook, fn)` — регистрация обработчика
- `fire(hook, *args)` — вызов хука. Останавливается на первом `True` (stop-on-True)

**ModAPI** — API для модов:
- `@api.on("hook")` — подписка на хук
- `api.show_phrase(text, emotion)` — показать фразу
- `api.send_tg(text)` — отправить в Telegram
- `api.send_message(text)` — ввести сообщение в диалог
- `api.schedule(ms, fn)` — отложенное выполнение

Встроенные хуки:

| Хук | Аргументы | Описание |
|-----|-----------|----------|
| `startup` | `()` | При запуске |
| `periodic` | `()` → bool | Каждый цикл; True подавляет фразу Юки |
| `hover` | `()` | Мышь на спрайте |
| `open` | `(app: str)` | Новое приложение в фокусе |
| `close` | `(app: str)` | Приложение потеряло фокус |
| `music` | `(title, artist)` | Новый трек |
| `watch` | `(title)` | Новое видео/аниме |
| `right_click_menu` | `(menu)` | Контекстное меню |
| `tg_message` | `(text)` | Сообщение из Telegram |
| `message` | `(text)` → bool | Сообщение в диалоге; True подавляет ответ Юки |

### intent_classifier.py

Классификатор намерений. Вызывается перед обработкой модами. Позволяет маршрутизировать команды к нужным модам без перебора всех хуков.

### context_classifier.py

Классификатор контекста. Определяет тип текущей активности пользователя.

---

## services/

### lightrag_memory.py

Граф-память на базе LightRAG. Хранит знания о пользователе (Саша).

- **Insert** (запись): `qwen3:8b` — извлечение сущностей и отношений
- **Query** (запрос): `qwen2.5:1.5b` — синтез ответа из графа
- **Режим**: naive (vector search)
- **Эмбеддинги**: `nomic-embed-text` (768 dim)
- **Хранилище**: `memory/Yuki/lightrag/` (в .gitignore)

Запросы к памяти выполняются per-message — для каждого сообщения запрашивается контекст из графа.

### llm.py

Генерация фраз Юки. Системный промпт включает:
- Текущую дату (чтобы Юки понимала "вчера", "неделю назад")
- Контекст из LightRAG
- Историю диалога

### tts.py / tts_client.py

TTS клиент. Поддерживает:
- `pyttsx3` (Windows SAPI, встроенный)
- Внешний TTS-сервер (streaming, через tts_client)

### obsidian.py

Оперативные данные в JSON-файлах: relationship score, mood, напоминания. Не является основной памятью — это быстрые данные для текущего состояния.

### music.py

Отслеживание текущего трека через SMTC (System Media Transport Controls). Приоритет — Яндекс Музыка.

### tg_bot.py

Telegram бот. Входящие сообщения → хук `tg_message`. Исходящие через `api.send_tg()`.

---

## mods/

Каждый мод — `.py` файл с `setup(api)`. Загружаются автоматически при старте.

| Мод | Назначение |
|-----|-----------|
| `commands.py` | Медиа-управление, громкость, помодоро |
| `youtube.py` | YouTube через Playwright |
| `anime.py` | Аниме через Playwright |
| `yandex_smart_home.py` | Управление устройствами Яндекс Умного дома |
| `ears.py` | PTT STT — запись по Ctrl+Space, транскрипция через Gemini |
| `cloud_list.py` | Облачные списки |
| `dreame_vacuum.py` | Управление роботом-пылесосом Dreame |

---

## mixins/

### dialogue.py

Обработка диалога: ввод → intent classifier → моды → LLM → TTS.

### periodic.py

Периодический цикл: каждые N минут Юки произносит фразу. Хук `periodic` позволяет модам перехватить цикл.

---

## Поток обработки сообщения

```
Ввод (клик / Ctrl+Space / Telegram)
    ↓
IntentClassifier — определяет тип намерения
    ↓
fire("message", text) — моды обрабатывают (stop-on-True)
    ↓
Если не обработано: LLM (с контекстом из LightRAG)
    ↓
TTS → пузырь + анимация
```

---

## Конфигурация

Читается из `yuki.conf` через `config.py`. Структура:

```toml
[api]        # LLM ключи, Telegram
[tts]        # TTS движок, скорость, громкость
[stt]        # STT движок
[memory]     # backend, LightRAG параметры
[app]        # язык
```

---

## Ссылки

- [YMP_PROTOCOL.md](YMP_PROTOCOL.md) — API для создания модов
- [ENV_SETUP.md](ENV_SETUP.md) — настройка конфига
- [DEPENDENCIES.md](DEPENDENCIES.md) — зависимости
