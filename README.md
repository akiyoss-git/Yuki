# Yuki — Персональный AI-маскот

**Версия:** 0.5.0  
**Платформа:** Windows 10/11  
**Python:** 3.13

---

## Описание

Yuki — персональный AI-маскот на рабочем столе.

- Говорит (TTS через внешний TTS-сервер, аудио стримится на frontend; fallback на pyttsx3)
- Слушает (STT через Gemini API, PTT Ctrl+Space на frontend)
- Наблюдает за активными приложениями и треком
- Общается в Telegram
- Помнит пользователя через LightRAG (граф-память)
- Управляет Яндекс Умным домом
- Поддерживает моды (горячая перезагрузка, Plug & Play)
- Capability negotiation — frontend активирует только нужные каналы

---

## Архитектура

```
BACKEND (мозг)              FRONTEND (тело)
──────────────────          ─────────────────���────
LLM (генерация фраз)        Рендеринг спрайта
STT (Gemini API)            Воспроизведение TTS-аудио
TTS (генерация)             Микрофон + PTT Ctrl+Space
Память (LightRAG)           Активное окно (ctypes)
Telegram бот                Анимация (blink/stretch)
Мод-система (YMP)           Пузырь с текстом
```

Backend и frontend общаются через WebSocket (порт 7532):
- JSON-сообщения — команды и события
- Binary frames — float32 PCM аудио (TTS стриминг)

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

Заполнить `yuki.conf`:

```toml
[api]
llm_key    = "sk-..."
tg_token   = "..."

[memory]
backend              = lightrag
lightrag_model       = qwen3:8b
lightrag_query_model = qwen2.5:1.5b

[ears]
headless = true   # PTT работает на frontend, не на backend
```

### 3. Запустить

**Вариант A — раздельно (рекомендуется):**

```bash
# Терминал 1 — backend (можно на сервере)
python backend.py --port 7532

# Терминал 2 — frontend (на рабочей машине)
python frontend.py ws://localhost:7532/ws
```

**Вариант B — в одном процессе:**

```bash
python app_combined.py
```

---

## Структура проекта

```
my-personal-alt-girl/
├── backend.py              # Headless backend entry point
├── frontend.py             # Tkinter frontend entry point
├── app_combined.py         # Backend + frontend в одном процессе
├── config.py               # Конфигурация (читает yuki.conf)
├── yuki.conf.example       # Пример конфига
│
├── server/                 # Backend
│   ├── app.py              # FastAPI + WSConnectionManager
│   ├── backend_app.py      # BackendApp (вся логика без GUI)
│   ├── scheduler.py        # BackendScheduler (asyncio)
│   └── ws_protocol.py      # Константы WS-сообщений
│
├── client/                 # Frontend
│   ├── frontend_app.py     # FrontendApp (Tkinter + PTT + аудиоплеер)
│   └── ws_client.py        # WSClient (авто-реконнект, binary frames)
│
├── mixins/                 # Миксины логики (используются в BackendApp)
│   ├── dialogue.py         # Диалог с LLM
│   ├── periodic.py         # Периодические фразы
│   ├── pomo.py             # Помодоро
│   ├── away.py             # Режим "ушёл"
│   └── ...
│
├── services/
│   ├── lightrag_memory.py  # LightRAG граф-память
│   ├── llm.py              # Генерация фраз + работа с памятью
│   ├── tts_client.py       # TTS клиент (circuit breaker + pyttsx3 fallback)
│   ├── stt.py              # STT через Gemini API
│   ├── tg_bot.py           # Telegram
│   ├── music.py            # SMTC (Яндекс Музыка и др.)
│   └── ...
│
├── tests/                  # Unit-тесты (pytest)
│   ├── test_tts_client.py  # Circuit breaker, speak_stream_ws, pyttsx3 fallback
│   ├── test_backend_speak.py # _speak_via_ws, pending speak timeout, flush
│   ├── test_ws_manager.py  # WSConnectionManager
│   └── test_config_defaults.py
│
├── mods/                   # Моды (горячая загрузка)
│   ├── ears.py             # PTT / STT (headless-aware)
│   ├── commands.py         # Медиа, громкость, помодоро
│   ├── anime.py            # Аниме
│   ├── yandex_smart_home.py
│   └── ...
│
├── core/
│   ├── mods_loader.py      # HookRegistry + ModAPI + FakeMenu
│   ├── window_utils.py     # Определение активного окна (ctypes)
│   └── ...
│
└── docs/                   # Документация
    ├── BACKEND_FRONTEND.md
    ├── YMP_PROTOCOL.md
    └── ...
```

---

## Управление

- **ПКМ по Юки** — контекстное меню (Away, Помодоро, Моды)
- **Ctrl+Space** — PTT голосовая команда (запись на frontend → STT на backend)
- **Клик по спрайту** — реакция / диалог
- **Мышь над спрайтом** — зоны касания (голова, лицо, плечи, грудь)

---

## Память

Юки использует два уровня памяти:

- **LightRAG** (`services/lightrag_memory.py`) — семантический граф знаний о пользователе. Запись через `qwen3:8b`, запросы через `qwen2.5:1.5b`.
- **JSON-файлы** (`services/obsidian.py`) — оперативные данные: relationship, mood, напоминания.

```bash
# Миграция из старого формата Obsidian
python scripts/migrate_to_lightrag.py
```

---

## Моды

Каждый мод — `.py` файл в `mods/` с функцией `setup(api)`:

```python
def setup(api):
    @api.on("open", "steam")
    def on_steam(app):
        api.show_phrase("Стим?", "smug")

    @api.on("right_click_menu")
    def on_menu(menu):
        menu.add_command(label="Моя команда", command=my_fn)
```

Моды работают в обоих режимах (backend + frontend, combined) без изменений.

При подключении фронтенда бэкенд автоматически сообщает какие события ему нужны — frontend включает только нужные каналы (`hover`, PTT, `context_update`). При hot-reload мода capabilities пересчитываются и рассылаются без реконнекта.

Подробнее: [`docs/YMP_PROTOCOL.md`](docs/YMP_PROTOCOL.md)

---

## Документация

| Файл | Описание |
|------|----------|
| [`docs/BACKEND_FRONTEND.md`](docs/BACKEND_FRONTEND.md) | Архитектура, WS-протокол, поток данных PTT |
| [`docs/YMP_PROTOCOL.md`](docs/YMP_PROTOCOL.md) | Создание модов (YMP API) |
| [`docs/ENV_SETUP.md`](docs/ENV_SETUP.md) | Настройка конфига и ключей |
| [`docs/DEPENDENCIES.md`](docs/DEPENDENCIES.md) | Зависимости |
| [`docs/HOTSWAP_MODULES.md`](docs/HOTSWAP_MODULES.md) | Hot Swap система |
| [`docs/PLUGPLAY.md`](docs/PLUGPLAY.md) | Plug & Play моды |
| [`docs/SESSION_SUMMARY.md`](docs/SESSION_SUMMARY.md) | История изменений по сессиям |

---

## Надёжность TTS

Если TTS-сервер (порт 8080) недоступен:

1. **Circuit breaker** — после 3 подряд ошибок запросы пропускаются на 30с
2. **pyttsx3 fallback** — аудио воспроизводится локально через Windows SAPI
3. Текстовый пузырь на frontend показывается в любом случае
4. Логика (эмоции, следующая фраза) продолжается без задержек

```bash
pip install pyttsx3   # для fallback
```

---

## Лицензия

Личное использование — свободно.
