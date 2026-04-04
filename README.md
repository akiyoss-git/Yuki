# Yuki — Персональный AI-маскот

**Версия:** 0.3.0
**Платформа:** Windows 10/11
**Python:** 3.13

---

## Описание

Yuki — персональный AI-маскот на рабочем столе.

- Говорит (TTS через SAPI / внешний TTS-сервер)
- Слушает (STT через Gemini, PTT Ctrl+Space)
- Наблюдает за активными приложениями и треком
- Общается в Telegram
- Помнит пользователя через LightRAG (граф-память)
- Управляет Яндекс Умным домом
- Поддерживает моды

---

## Быстрый старт

### 1. Клонировать и установить зависимости

```bash
git clone ...
cd my-personal-alt-girl
pip install -r requirements.txt
```

### 2. Настроить конфиг

```bash
copy yuki.conf.example yuki.conf
```

Открыть `yuki.conf` и заполнить:

```toml
[api]
llm_key = "sk-..."
tg_token = "..."
tg_chat_id = 123456789

[memory]
backend = lightrag
lightrag_model = qwen3:8b
lightrag_query_model = qwen2.5:1.5b
```

### 3. Запустить

```bash
python app.py
```

---

## Структура проекта

```
my-personal-alt-girl/
├── app.py                    # Точка входа
├── config.py                 # Конфигурация (читает yuki.conf)
├── yuki.conf.example         # Пример конфига
├── core/
│   ├── mods_loader.py        # HookRegistry + ModAPI
│   ├── intent_classifier.py  # Классификатор намерений
│   └── context_classifier.py
├── services/
│   ├── lightrag_memory.py    # LightRAG граф-память
│   ├── llm.py                # Генерация фраз, системный промпт
│   ├── tts.py                # TTS (клиент)
│   ├── tg_bot.py             # Telegram
│   ├── music.py              # SMTC (Яндекс Музыка и др.)
│   └── reminders.py          # Напоминания
├── mods/
│   ├── commands.py           # Медиа, громкость, помодоро
│   ├── youtube.py            # YouTube
│   ├── anime.py              # Аниме
│   ├── yandex_smart_home.py  # Яндекс Умный дом
│   ├── ears.py               # PTT STT (Ctrl+Space)
│   └── ...
├── mixins/
│   ├── dialogue.py           # Диалог
│   └── periodic.py           # Периодические задачи
├── scripts/
│   └── migrate_to_lightrag.py  # Миграция памяти из Obsidian
└── memory/Yuki/lightrag/     # LightRAG граф (в .gitignore)
```

---

## Управление

- **ПКМ по Юки** — контекстное меню
- **Ctrl+Space** — голосовая команда (PTT)
- **Клик** — диалог

---

## Память

Юки использует два уровня памяти:

- **LightRAG** (`services/lightrag_memory.py`) — семантический граф знаний о пользователе. Запись через `qwen3:8b`, запросы через `qwen2.5:1.5b` (naive-режим).
- **JSON-файлы** (`services/obsidian.py`) — оперативные данные: relationship, mood, напоминания.

### Миграция из Obsidian

```bash
python scripts/migrate_to_lightrag.py
```

---

## Яндекс Умный дом

Токен хранится в `mods/.yandex_smart_home.json` (в .gitignore).
Настройка: запусти `mods/get_yandex_token.ps1`.

---

## Моды

Каждый мод — это `.py` файл в `mods/` с функцией `setup(api)`:

```python
def setup(api):
    @api.on("open", "steam")
    def on_steam(app):
        api.show_phrase("Стим?", "smug")
```

Подробнее: `docs/YMP_PROTOCOL.md`

---

## Документация

| Файл | Описание |
|------|----------|
| `docs/YMP_PROTOCOL.md` | Создание модов (YMP API) |
| `docs/ENV_SETUP.md` | Настройка конфига и ключей |
| `docs/DEPENDENCIES.md` | Зависимости |
| `docs/YUKI_MODULAR_ARCHITECTURE.md` | Архитектура |
| `docs/HOTSWAP_MODULES.md` | Hot Swap система |
| `docs/PLUGPLAY.md` | Plug & Play моды |

---

## Лицензия

Личное использование — свободно.
