# Backend / Frontend Split — Архитектура Юки

**Реализовано:** 12.04.2026 → **Расширено:** 13.04.2026  
**Последнее обновление:** 13.04.2026 (TTS fallback, capability negotiation, тесты)  
**Статус:** ✅ Полностью реализовано

---

## Зачем

Исходная Юки — монолит `mascot.py`. Всё в одном процессе: LLM, Telegram, моды, YMP, рендеринг спрайта, TTS, микрофон.

**Цели разделения:**
- Backend = **«мозг»**: LLM, память, STT (Gemini API), TTS-генерация
- Frontend = **«тело и органы чувств»**: рендеринг, микрофон, PTT, воспроизведение аудио, окно активного приложения
- Будущий Android-клиент (сейчас — Tkinter, завтра — Kotlin/Compose)
- Запуск headless (сервер без GUI)
- Сохранить мод-систему без переписывания модов

---

## Режимы запуска

### 1. Раздельный — `python backend.py` + `python frontend.py`

Backend и frontend как отдельные процессы. Могут быть на разных машинах.

```bash
# Терминал 1 (или сервер)
python backend.py --port 7532

# Терминал 2 (или клиентская машина)
python frontend.py ws://localhost:7532/ws
```

В `yuki.conf`:
```toml
[ears]
headless = true  # PTT на стороне frontend'а, не backend'а
```

### 2. Комбинированный — `python app_combined.py`

Backend запускается в фоновом потоке, frontend — в главном потоке Tkinter. Удобно для одной машины.

```bash
python app_combined.py           # порт 7532
python app_combined.py --port 8765
```

---

## Разделение ответственности

```
BACKEND (мозг)                          FRONTEND (тело и органы)
──────────────────────────────          ──────────────────────────────
LLM (генерация фраз)                    Рендеринг спрайта (Tkinter)
STT (транскрипция через Gemini API)     SpeechBubble (пузырь с текстом)
TTS (генерация аудио, port 8080)        sd.OutputStream (воспроизведение)
Память (Obsidian, LightRAG)             sd.InputStream (микрофон, PTT)
Telegram бот                            Ctrl+Space (PTT хоткей)
Помодоро, Away-режим                    ctypes (активное окно)
Мод-система (YMP, HookRegistry)         Анимация (BlinkStretchMixin)
Погода, Музыка-polling                  Таймер Помодоро (canvas)
                                        context_update → каждые 10с
```

---

## Архитектура

```
┌───────────────────────────────────────────────────────────────────┐
│                          BackendApp                               │
│                                                                   │
│  TgMixin + PhrasesMixin + AwayMixin + PokeMixin +                │
│  DialogueMixin + PomoMixin + PeriodicMixin +                      │
│  ModsManagerMixin + YMPIntegrationMixin                           │
│                                                                   │
│  self.root   = SchedulerProxy → BackendScheduler → asyncio       │
│  self.canvas = CanvasProxy    (no-op)                             │
│  self.bubble = BubbleProxy    → WS broadcast                      │
│                                                                   │
│  _speak_via_ws() → tts_client.speak_stream_ws()                  │
│    → HTTP POST /tts/stream (port 8080)                           │
│    → binary frames (float32 PCM) → WS → Frontend._AudioPlayer    │
│                                                                   │
│  _frontend_context: кэш активного окна от context_update         │
│  _pending_speak: speak_id → on_done (ждём подтверждения)         │
│                                                                   │
│  _on_audio_ptt() → stt.transcribe_file() → _receive_voice_msg()  │
└───────────────────────────┬───────────────────────────────────────┘
                            │ WebSocket (port 7532)
                            │ JSON text frames + binary frames
┌───────────────────────────▼───────────────────────────────────────┐
│                         FrontendApp                               │
│                                                                   │
│  BlinkStretchMixin (анимация спрайта)                             │
│  tk.Tk (реальный Tkinter), SpeechBubble                           │
│  WSClient (авто-реконнект, exponential backoff, on_binary)        │
│                                                                   │
│  _AudioPlayer (sd.OutputStream + Queue) — стримит PCM от backend │
│  _start_ptt() — Ctrl+Space + sd.InputStream → audio_ptt → WS    │
│  _poll_context() — ctypes foreground window → context_update     │
└───────────────────────────────────────────────────────────────────┘
```

---

## Поток данных: разговор через PTT

```
FRONTEND                              BACKEND
────────                              ───────
[Ctrl+Space нажат]
  sd.InputStream (16kHz mic) →
  накапливаем int16 chunks
[Ctrl+Space отпущен]
  → упаковываем в WAV (base64)
  ──── audio_ptt ─────────────→       stt.transcribe_file() (Gemini API)
                                        → LLM (generate_phrase)
                                        → Память (read/write)
                                        → tts_client.speak_stream_ws()
                                           → POST /tts/stream (8080)
                ←── speak_start ────  {speak_id, emotion, text, sample_rate}
  bubble.show(text)
  _AudioPlayer.start(sample_rate)
  set_emotion_local(emotion)
                ←── [binary] ────     float32 PCM chunk 1
                ←── [binary] ────     float32 PCM chunk 2  ...
  аудио играет...
                ←── speak_end ────    {speak_id}
  root.after(300ms)
  → _ws.send({type: speak_end})
  ──── speak_end ─────────────→       _on_speak_end() → on_done callback
                                        → _set_emotion("neutral")

[каждые 10с]
  get_foreground_info() [ctypes]
  ──── context_update ─────────→      _frontend_context = {title, exe, minutes}
                                        _build_workflow_context() использует кэш
```

---

## Новые файлы

| Файл | Описание |
|------|----------|
| `server/__init__.py` | Пакет сервера |
| `server/scheduler.py` | `BackendScheduler` + `SchedulerProxy` — asyncio-планировщик |
| `server/ws_protocol.py` | Константы типов WS-сообщений (20 типов) |
| `server/app.py` | FastAPI + `WSConnectionManager`, endpoint `/ws`, REST `/api/*` |
| `server/backend_app.py` | `BackendApp` без Tkinter (`CanvasProxy`, `BubbleProxy`) |
| `client/__init__.py` | Пакет клиента |
| `client/ws_client.py` | WS-клиент с авто-реконнектом, exponential backoff, `on_binary` |
| `client/frontend_app.py` | `FrontendApp` — Tkinter + PTT + аудиоплеер |
| `backend.py` | Headless entry point |
| `frontend.py` | Frontend entry point |
| `app_combined.py` | Combined entry point |

## Изменённые файлы

| Файл | Что изменилось |
|------|----------------|
| `mixins/pomo.py` | `root.after` → `_sched.after` |
| `core/mods_loader.py` | `FakeMenu`, `ModAPI.schedule()` через `_sched` |
| `services/plugplay.py` | `root.after` → `_sched.after` |
| `services/tts_client.py` | Добавлен `speak_stream_ws()` — стрим PCM через callback |
| `config.py` | Добавлен `EARS_HEADLESS` флаг |
| `mods/ears.py` | Поддержка headless-режима (PTT на фронтенде) |

---

## WebSocket протокол

Порт: **7532** (настраивается через `--port`).  
На одном соединении: JSON text frames + binary frames (float32 PCM аудио).

### Backend → Frontend (JSON)

| Тип | Поля | Описание |
|-----|------|----------|
| `capabilities` | `hooks: [str]` | Список активных событий (обновляется при reload модов) |
| `speak_start` | `speak_id`, `emotion`, `shy`, `text`, `sample_rate` | Начало TTS-стрима; далее binary frames |
| `speak_end` | `speak_id` | Backend закончил отправлять PCM |
| `speak_cancel` | — | Прервать воспроизведение |
| `show_phrase` | `text`, `emotion`, `shy` | Показать фразу + эмоцию (bubble) |
| `show_phrase2` | `text2`, `emotion2` | Вторая фраза (после паузы) |
| `bubble_hide` | — | Скрыть пузырь |
| `set_emotion` | `emotion`, `shy` | Сменить эмоцию без фразы |
| `timer_update` | `text`, `visible` | Обновить таймер Помодоро |
| `sleep_mode` | `sleeping` | Режим сна |
| `mic_state` | `recording` | Индикатор микрофона |
| `state_sync` | `emotion`, `shy`, `away`, `sleeping`, `pomo_running`, ... | Полная синхронизация при подключении |
| `touch_zones` | `zones: [{id, y_start, y_end}]` | Зоны касания от модов |
| `menu_items` | `items: [{type, label, action_id}]` | Контекстное меню (ПКМ) |
| `dialogue_open` | — | Открыть поле ввода диалога |
| `dialogue_close` | — | Закрыть поле ввода |
| `balance_update` | `value` | Обновление баланса API |
| `pong` | — | Ответ на ping |

### Backend → Frontend (binary)

Сырые байты `float32` PCM (mono, sample_rate из `speak_start`).  
Frontend кладёт в `_AudioPlayer.push()` → `sd.OutputStream` callback.

### Frontend → Backend (JSON)

| Тип | Поля | Описание |
|-----|------|----------|
| `speak_end` | `speak_id` | Frontend закончил воспроизведение → триггер on_done |
| `audio_ptt` | `wav_b64`, `duration_sec` | WAV 16kHz mono int16 base64 → STT |
| `context_update` | `title`, `exe`, `minutes` | Активное окно (каждые 10с) |
| `touch` | `zone`, `ticks` | Касание зоны (head/face/shoulders/chest/mod:N) |
| `click` | — | Клик по спрайту |
| `right_click` | — | Правый клик (запрос меню) |
| `hover_enter` | — | Мышь вошла |
| `hover_leave` | — | Мышь вышла |
| `mic_state` | `recording` | PTT состояние (от frontend) |
| `dialogue_submit` | `text` | Отправить сообщение в диалоге |
| `dialogue_cancel` | — | Отмена диалога |
| `menu_action` | `action_id` | Выбор пункта меню |
| `ping` | — | Keepalive |

---

## Ключевые решения

### SchedulerProxy как `self.root`

```python
# BackendApp.__init__:
self._sched_impl = BackendScheduler(root=None)   # asyncio внутри
self.root = SchedulerProxy(self._sched_impl)     # root.after() работает!
```

Все 12 миксинов вызывают `self.root.after(ms, fn)` — это продолжает работать через asyncio **без изменений в миксинах**.

### TTS аудио через WS binary frames

```
BackendApp._speak_via_ws(text, emotion, shy, on_done)
  → _ws_broadcast(speak_start)
  → threading.Thread(_stream)
       → tts_client.speak_stream_ws(on_chunk=ws_hub.broadcast_binary_sync)
            → HTTP /tts/stream (port 8080)
            → for chunk: on_chunk(bytes)   # float32 PCM
  → frontend._AudioPlayer.push(chunk)     # queue → sd.OutputStream
  → _ws_broadcast(speak_end)
  → frontend.send(speak_end)              # подтверждение
  → _on_speak_end(speak_id) → on_done()
```

Если фронтенд не подключён — `on_done()` срабатывает через 200мс, логика не зависает.

**Graceful degradation TTS:**
- Circuit breaker: после 3 ошибок подряд — пауза 30с, запросы к серверу не делаются
- pyttsx3 fallback: при любом сбое XTTS аудио воспроизводится локально (Windows SAPI)
- Pending speak timeout: если frontend не подтвердил `speak_end` за 65с → `on_done()` стреляет сам
- Flush при дисконнекте: все pending speaks сбрасываются когда последний клиент уходит

### PTT на frontend

Frontend записывает mic (sounddevice), Ctrl+Space → упаковывает в WAV base64 → `audio_ptt` → Backend `stt.transcribe_file()` (Gemini API). STT-ключ остаётся на backend.

### Window context на frontend

Frontend опрашивает `ctypes.windll.user32` каждые 10с → `context_update`. Backend кэширует в `_frontend_context`, использует в `_build_workflow_context()` (fallback на локальные ctypes если фронтенд не подключён).

### Capability negotiation

При подключении frontend получает `capabilities` — список событий которые бэкенд хочет слать:

```json
{ "type": "capabilities", "hooks": ["click", "touch", "dialogue", "context_update", "ptt", "hover"] }
```

Frontend активирует каналы по списку:
- `hover` — только если есть мод с `@api.on("hover")`
- `ptt` — только если `EARS_HEADLESS = true`
- `context_update` — polling ctypes каждые 10с

При hot-reload мода или plug&play обнаружении нового файла бэкенд пересчитывает capabilities и рассылает обновление — без реконнекта.

```python
# BackendApp
def get_frontend_capabilities(self) -> list[str]: ...
def _broadcast_capabilities(self) -> None: ...
```

### FakeMenu для модов через сеть

Моды вызывают `menu.add_command(label=..., command=...)` на `FakeMenu`. Backend пересылает items по WS, frontend строит реальный `tk.Menu`. При выборе `menu_action` → backend вызывает сохранённый callback.

### Thread-safe scheduling

`_AsyncProxy.after()` безопасен из любого потока:
- Из asyncio-потока → `loop.call_later()` напрямую
- Из стороннего потока (TG, STT) → `loop.call_soon_threadsafe()` + `call_later` внутри loop
- Cancel-race закрыт: `_schedule_in_loop` отменяет handle если job уже удалён

---

## Настройка headless-режима (`yuki.conf`)

```toml
[ears]
headless = true   # PTT не запускается на backend, только на frontend
```

`EARS_HEADLESS = _conf.get("ears", {}).get("headless", False)` — читается в `config.py`.  
В монолите `mascot.py` — всегда `False` (PTT работает как раньше).

---

## Мод-система — совместимость

Существующие моды **не требуют изменений**. API ModAPI полностью совместим:

```python
# mods/my_mod.py — работает в монолите, backend и combined режимах
def setup(api):
    @api.on("startup")
    def on_startup():
        api.show_phrase("Привет!", "happy")

    @api.on("right_click_menu")
    def on_menu(menu):
        menu.add_command(label="Моя команда", command=my_fn)

    api.register_touch_zone(0, 70, on_tick)
    api.schedule(5000, my_periodic_fn)
```

---

## Установка зависимостей

```bash
# Обязательно для WS-режима
pip install fastapi uvicorn websocket-client

# Для аудио (frontend + backend)
pip install sounddevice numpy

# Для PTT на frontend
pip install keyboard

# Уже должно быть (TTS сервер)
pip install requests
```

---

## Тесты

```bash
pip install pytest
pytest tests/
```

40 unit-тестов (`tests/`):
- `test_tts_client.py` — circuit breaker, `speak_stream_ws`, pyttsx3 fallback
- `test_backend_speak.py` — `_speak_via_ws`, `_on_speak_end`, timeout, flush
- `test_ws_manager.py` — `WSConnectionManager`, binary broadcast, disconnect callback
- `test_config_defaults.py` — дефолтные значения конфига

---

## Android (будущее)

Любой клиент, реализующий WS-протокол выше, станет полноценным фронтендом. Достаточно:
1. Подключиться к `ws://host:7532/ws`
2. Получить `capabilities` — список событий которые нужно слать
3. Обрабатывать JSON (`speak_start`, `set_emotion`, ...) и binary (float32 PCM → AudioTrack)
4. Отправлять только те события что есть в `capabilities`

---

*Теги: #архитектура #backend #frontend #websocket #audio #ptt #android*
