# 📝 Сессии изменений

---

# Сессия: 13.04.2026 — Тесты, TTS fallback, Capability negotiation

## Контекст

Три независимых улучшения после рефакторинга backend/frontend split.

## TTS graceful degradation

| Компонент | Что добавлено |
|-----------|---------------|
| `services/tts_client.py` | `_TTSCircuitBreaker` — после 3 ошибок подряд пауза 30с |
| `services/tts_client.py` | `_speak_pyttsx3()` — fallback на Windows SAPI при недоступности XTTS |
| `server/backend_app.py` | Pending speak timeout (65с) — `on_done` стреляет если frontend завис |
| `server/backend_app.py` | `_flush_pending_speaks()` — сброс всех pending при дисконнекте |
| `server/app.py` | `WSConnectionManager._on_all_disconnected` callback |

## Capability negotiation

Backend при подключении шлёт `capabilities` — список событий которые нужно слать.
Frontend активирует каналы только по этому списку.

| Компонент | Что добавлено |
|-----------|---------------|
| `server/backend_app.py` | `get_frontend_capabilities()`, `_broadcast_capabilities()` |
| `server/app.py` | `_build_capabilities()`, отправка при connect + после reload |
| `client/frontend_app.py` | `_active_hooks`, `_apply_capabilities()`, guard hover/ptt/context |
| `services/plugplay.py` | `_broadcast_capabilities()` после plug&play reload и изменения мода |

## Unit-тесты

40 тестов в `tests/`:
- `test_tts_client.py` — circuit breaker + speak_stream_ws + pyttsx3 fallback
- `test_backend_speak.py` — pending speak lifecycle
- `test_ws_manager.py` — WSConnectionManager
- `test_config_defaults.py` — конфиг дефолты

---

# Сессия: 13.04.2026 — Удаление монолита

## Контекст

Убран монолитный режим запуска. Единственная архитектура — backend + frontend через WebSocket.

## Удалённые файлы

| Файл | Причина |
|------|---------|
| `mascot.py` | Монолитный entry point — устарел |
| `app.py` | `MascotApp` — монолитный класс; вся логика теперь в `BackendApp` + `FrontendApp` |

## Изменённые файлы

| Файл | Что изменилось |
|------|----------------|
| `server/app.py` | Удалена функция `start_background()` (использовалась только в mascot.py); удалён `_server_thread`; обновлён docstring |
| `app_combined.py` | Убрана ссылка на `python mascot.py` из docstring |
| `backend.py` | Убран комментарий «как в mascot.py» |
| `docs/BACKEND_FRONTEND.md` | Убран раздел «Монолит (Phase 1)» |

## Итоговые точки входа

| Файл | Описание |
|------|----------|
| `backend.py` | Headless backend: `python backend.py --port 7532` |
| `frontend.py` | Tkinter frontend: `python frontend.py ws://host:7532/ws` |
| `app_combined.py` | Оба в одном процессе: `python app_combined.py` |

---

# Сессия: 13.04.2026 — Аудио-стриминг, PTT, Window Context

## Контекст

**Цель:** Переосмыслить разделение ответственности. TTS-аудио должно генерироваться на backend и стримиться на frontend. Микрофон (PTT) и определение активного окна — на frontend.

**Ключевой принцип:**
- Backend = мозг: LLM, STT (Gemini), TTS-генерация, память
- Frontend = тело и органы: mic, audio playback, window context, рендеринг

---

## 📁 Изменённые файлы

| Файл | Что изменилось |
|------|----------------|
| `server/ws_protocol.py` | +5 констант: `MSG_SPEAK_START/END/CANCEL`, `MSG_AUDIO_PTT`, `MSG_CONTEXT_UPDATE` |
| `services/tts_client.py` | Добавлен `speak_stream_ws(text, emotion, on_chunk, on_done)` |
| `server/app.py` | `broadcast_binary()`, `broadcast_binary_sync()`; обработчики `speak_end`, `audio_ptt`, `context_update` |
| `server/backend_app.py` | `_speak_via_ws()`, `_on_speak_end()`, `_on_audio_ptt()`, `_on_context_update()`, `_receive_voice_message()`; обновлены `_show_phrase()` и `_build_workflow_context()` |
| `client/ws_client.py` | Параметр `on_binary`, метод `send_binary()`, хандлер `on_data` для binary frames |
| `client/frontend_app.py` | Класс `_AudioPlayer`; `speak_start/end/cancel` в `_dispatch_ws()`; `_on_ws_binary()`; `_start_ptt()` + `_send_ptt_audio()`; `_poll_context()` |
| `mods/ears.py` | Headless mode: `EARS_HEADLESS` → не запускает mic/keyboard на backend |
| `config.py` | `EARS_HEADLESS: bool` — читается из `[ears] headless` в yuki.conf |

---

## 🔑 Ключевые архитектурные решения

### TTS аудио через WS binary frames

WebSocket поддерживает text и binary frames на одном соединении.

```
Backend._speak_via_ws()
  → _ws_broadcast(speak_start)           # JSON: {speak_id, emotion, text, sample_rate}
  → Thread: tts_client.speak_stream_ws()
       → POST /tts/stream (port 8080)
       → on_chunk(bytes) → ws_hub.broadcast_binary_sync(bytes)  # float32 PCM
  → _ws_broadcast(speak_end)             # JSON: {speak_id}

Frontend:
  on_binary(data) → _player.push(data)  # sounddevice.OutputStream
  speak_end → root.after(300ms) → ws.send(speak_end)  # подтверждение
  speak_end → backend._on_speak_end() → on_done()
```

### `speak_stream_ws()` в tts_client

Новая функция — та же логика что у `speak()`, но вместо `sd.OutputStream` вызывает `on_chunk(bytes)` для каждого HTTP-чанка из `/tts/stream`. Запускается в daemon thread.

### Fallback без фронтенда

Если `_ws_hub.connected_count == 0` — `on_done()` срабатывает через 200мс. Логика не зависает при запуске без фронтенда.

### PTT на frontend

`_start_ptt()` запускается при первом WS-коннекте (только один раз). `keyboard.on_press_key("space")` + `sd.InputStream` → накопление int16 → WAV base64 → `audio_ptt` → backend STT (Gemini API).

### Window context polling

`_poll_context()` — каждые 10с вызывает `core/window_utils.py` (ctypes) на frontend → `context_update`. Backend кэширует в `_frontend_context`, использует в `_build_workflow_context()` с fallback на локальный ctypes.

### Headless ears

`EARS_HEADLESS = _conf.get("ears", {}).get("headless", False)`. В headless → `setup()` не вешает `on_startup`, пункт меню = "🎙 PTT (на фронтенде)".

---

## 📡 Новые WS-типы

### Backend → Frontend

| Тип | Описание |
|-----|----------|
| `speak_start` | `{speak_id, emotion, shy, text, sample_rate}` — начало TTS |
| `speak_end` | `{speak_id}` — backend закончил отправлять PCM |
| `speak_cancel` | `{}` — прервать воспроизведение |

### Frontend → Backend

| Тип | Описание |
|-----|----------|
| `speak_end` | `{speak_id}` — frontend закончил воспроизведение |
| `audio_ptt` | `{wav_b64, duration_sec}` — WAV 16kHz mono int16 |
| `context_update` | `{title, exe, minutes}` — активное окно |

---

## ✅ Чек-лист

- [x] `services/tts_client.py` — `speak_stream_ws()`
- [x] `server/ws_protocol.py` — 5 новых констант
- [x] `server/app.py` — binary broadcast + 3 новых handler
- [x] `server/backend_app.py` — `_speak_via_ws`, `_on_speak_end`, `_on_audio_ptt`, `_on_context_update`
- [x] `client/ws_client.py` — `on_binary` + `send_binary`
- [x] `client/frontend_app.py` — `_AudioPlayer`, PTT, window polling, speak handlers
- [x] `mods/ears.py` — headless mode
- [x] `config.py` — `EARS_HEADLESS`
- [x] `docs/BACKEND_FRONTEND.md` — обновлена

---

# Сессия: 12.04.2026 — Backend/Frontend Split

## Контекст

**Цель:** Разделить монолитную Юки на headless backend (FastAPI/WS) и тонкие фронтенды (сейчас — Tkinter, в будущем — Android).  
**Ключевое требование:** Мод-система (YMP, HookRegistry, ModAPI) должна работать без изменений в обоих режимах.

---

## 📁 Новые файлы

| Файл | Описание |
|------|----------|
| `server/__init__.py` | Пакет |
| `server/scheduler.py` | `BackendScheduler` + `SchedulerProxy` — asyncio-планировщик, потокобезопасный |
| `server/ws_protocol.py` | Константы типов WS-сообщений |
| `server/app.py` | FastAPI + `WSConnectionManager` + WS endpoint + REST API |
| `server/backend_app.py` | `BackendApp` без Tkinter (`CanvasProxy`, `BubbleProxy`, `SchedulerProxy`) |
| `client/__init__.py` | Пакет |
| `client/ws_client.py` | WS-клиент с авто-реконнектом и exponential backoff (3→6→12→...→60s) |
| `client/frontend_app.py` | `FrontendApp` — тонкий Tkinter, управляется WS-сообщениями |
| `backend.py` | Headless entry point: `python backend.py --port 7532` |
| `frontend.py` | Frontend entry point: `python frontend.py ws://host:7532/ws` |
| `app_combined.py` | Combined: backend в потоке + frontend в main thread |
| `docs/BACKEND_FRONTEND.md` | Полная документация архитектуры |

---

## 🔧 Изменённые файлы

| Файл | Что изменилось |
|------|----------------|
| `mascot.py` | Phase 1: запускает WS-сервер в background thread |
| `app.py` | `self._sched`, override `_show_phrase`/`_set_emotion` с WS broadcast |
| `mixins/pomo.py` | `root.after` → `_sched.after` |
| `core/mods_loader.py` | `FakeMenu` класс; `ModAPI.schedule()`, `register_touch_zone` через `_sched` |
| `services/plugplay.py` | `root.after` → `_sched.after` (3 строки) |

---

## 🔑 Ключевые архитектурные решения

### SchedulerProxy как `self.root`

```python
self.root = SchedulerProxy(BackendScheduler(root=None))
```

Все 12 миксинов вызывают `self.root.after(ms, fn)` → работает через asyncio **без изменений в миксинах**. Элегантно и минимально инвазивно.

### Thread-safe `_AsyncProxy`

- Из asyncio-потока: `loop.call_later()` напрямую
- Из стороннего потока (TG, STT): `loop.call_soon_threadsafe()` → `call_later` внутри loop
- Cancel-race закрыт: если job отменён пока в очереди — handle немедленно отменяется в `_schedule_in_loop`

### FakeMenu для модов через сеть

Моды вызывают `menu.add_command(label=..., command=...)` на `FakeMenu` → backend пересылает items по WS → frontend строит реальный `tk.Menu` → `menu_action` → callback на backend.

---

## 🐛 Исправленные баги (3 раунда code review)

| # | Серьёзность | Проблема | Файл |
|---|-------------|---------|------|
| 1 | Critical | Deadlock в WS handler (`broadcast_sync` из asyncio loop) | `server/app.py` |
| 2 | Critical | `asyncio.Lock()` создавался вне event loop (Python 3.10+) | `server/app.py` |
| 3 | Critical | `_sync_lock` не существовал в `__init__` → `AttributeError` при первом подключении | `server/app.py` |
| 4 | Critical | Cancel-race в cross-thread scheduling: отменённый job всё равно срабатывал | `server/scheduler.py` |
| 5 | Critical | `threading.Timer` fallback хранил `None` вместо Timer → неотменяем | `server/scheduler.py` |
| 6 | Medium | `asyncio.get_event_loop()` deprecated в Python 3.12+ | `server/scheduler.py` |
| 7 | Medium | Timer callbacks выполнялись в случайном потоке вместо asyncio loop | `server/scheduler.py` |
| 8 | Medium | `BubbleProxy.show()` отправлял неверный тип сообщения | `server/backend_app.py` |
| 9 | Medium | `_trigger_touch_from_ws` игнорировал `ticks` параметр | `server/backend_app.py` |
| 10 | Medium | Duplicate blink/stretch timers при реконнекте | `client/frontend_app.py` |
| 11 | Medium | Backoff сбрасывался даже при мгновенном disconnect | `client/ws_client.py` |
| 12 | Low | `import random`, `_pending_menu_callbacks` — мёртвый код | `client/frontend_app.py` |
| 13 | Low | Позиция меню ПКМ была устаревшей (текущий курсор вместо позиции клика) | `client/frontend_app.py` |

---

## 📡 WS-протокол (15 типов сообщений Backend→Frontend, 8 Frontend→Backend)

Полная документация: [BACKEND_FRONTEND.md](BACKEND_FRONTEND.md)

---

## ✅ Чек-лист

- [x] `server/` — scheduler, ws_protocol, app, backend_app
- [x] `client/` — ws_client, frontend_app
- [x] `backend.py`, `frontend.py`, `app_combined.py`
- [x] `mascot.py` Phase 1 (монолит + WS сервер)
- [x] Все миксины работают без изменений
- [x] Мод-система (YMP, FakeMenu, touch zones) работает через сеть
- [x] `dialogue_open`/`dialogue_close`/`balance_update`/`mic_state` — все WS-сообщения обработаны
- [x] 3 раунда code review + все баги закрыты

---

# 📝 Сессия изменений: 27.03.2026

## Контекст сессии

**Участники:** Пользователь (Саша) + AI-ассистент  
**Цель:** Расширение функционала Юки (персонального AI-ассистента)  
**Ключевые задачи:**
1. Создание системы памяти с перекрёстными ссылками для Obsidian
2. Интеграция дневника, задач, идей с системой ссылок
3. Оптимизация расхода токенов через алгоритмический поиск

---

## 📁 Созданные файлы

### 1. `services/memory_links.py` (новый)
**Назначение:** Модуль для работы с перекрёстными ссылками, историей, поиском релевантности

**Функции:**
- `find_section_mentions(text)` → `list[str]` — поиск разделов по ключевым словам
- `get_relevant_sections(observations, top_n=3)` → `dict` — алгоритмический поиск релевантных разделов
- `get_history_for_context(hours=24)` → `list[dict]` — история изменений за N часов
- `save_history_entry(section, content, links, reason)` — сохранение в `.memory_history.json`
- `update_retroactive_links(new_content, new_links)` — ретроспективное обновление ссылок
- `get_section_file(section_name)` → `Path` — получение/создание файлов разделов
- `update_moc_timestamp()` — обновление даты в MOC

**Ключевые данные:**
```python
STATIC_SECTIONS = {
    "личное": "01 Личное",
    "работа": "02 Работа и технологии",
    "музыка": "03 Музыка",
    "аниме": "04 Аниме",
    "игры": "05 Игры",
    "здоровье": "06 Здоровье",
    "юки": "07 Отношение к Юки",
}
```

---

### 2. `memory/Yuki/00 MOC.md` (новый)
**Назначение:** Главный навигационный узел для Obsidian

**Структура:**
- 7 основных разделов (01-07)
- Динамические данные (Музыка, Видео, Игры, Дневник, Задачи, Идеи)
- История изменений (`.memory_history.json`)
- Шаблоны и документация (`_Шаблоны.md`, `_История изменений.md`)

---

### 3. `memory/Yuki/_Шаблоны.md` (новый)
**Назначение:** Документация форматов записей

**Содержание:**
- Формат дневника с ссылками
- Формат задач с ссылками
- Формат идей с ссылками
- Таблица маппинга ключевых слов → разделы
- Пример графа Obsidian

---

### 4. `memory/Yuki/_История изменений.md` (новый)
**Назначение:** Документация по истории изменений памяти

**Формат записи:**
```json
{
  "timestamp": "2026-03-27T14:30:00",
  "section": "03 Музыка.md",
  "content": "- Новый трек в рейтинге",
  "links": ["[[01 Личное]]"],
  "reason": "llm_auto"
}
```

---

### 5. `memory/Yuki/Память (старое).md` (новый)
**Назначение:** Архив оригинального содержимого `Память.md` до реструктуризации

---

### 6. `IDEAS_EXPANDED.md` (обновлён)
**Изменение:** Добавлен раздел "✅ Реализовано" с описанием системы памяти

---

## 🔧 Изменённые файлы

### 1. `services/llm.py`

#### Функция `update_memory()` — полностью переписана

**Было:**
- Загрузка всей памяти (~3000 символов)
- Простой промпт без структуры
- Запись в один файл `Память.md`

**Стало:**
```python
def update_memory(observations: list[str]) -> None:
    # 1. Алгоритмический поиск релевантных разделов (без LLM)
    relevant_context = memory_links.get_relevant_sections(observations, top_n=3)
    
    # 2. История за 24ч для проверки дубликатов
    recent_history = memory_links.get_history_for_context(hours=24)
    
    # 3. LLM генерирует JSON: {section, content, links, is_new_section}
    # 4. Запись в правильный раздел
    # 5. Сохранение в историю
    # 6. Ретроспективное обновление ссылок
```

**Экономия токенов:** Загрузка только топ-3 релевантных разделов вместо всей памяти.

---

#### Функция `generate_diary()` — обновлена

**Добавлено:**
- Загрузка релевантного контекста из памяти
- Генерация с [[ссылки]] на разделы
- Извлечение ссылок из ответа LLM
- Передача ссылок в `write_diary()`

**Промпт включает:**
- Список разделов для ссылок
- Контекст из памяти (топ-2 релевантных)
- Пример формата вывода

---

### 2. `services/obsidian.py`

#### Новые пути (добавлено):
```python
_MOC_FILE      = VAULT / "00 MOC.md"
_HISTORY_FILE  = VAULT / ".memory_history.json"
```

#### Функция `write_diary()` — обновлена
**Сигнатура:** `write_diary(text: str, links: list[str] = None)`

**Изменения:**
- Добавлен параметр `links`
- Форматирование с блоком "Связанные разделы:"
- Добавление мета-информации (время записи)

---

#### Функции `add_task()`, `add_idea()` — обновлены
**Сигнатура:** `add_task(text: str, context: str = None)`

**Изменения:**
- Добавлен параметр `context` для генерации ссылок
- Авто-генерация ссылок через `memory_links.find_section_mentions(context)`
- Форматирование с блоком "Связанные разделы:"

---

### 3. `config.py`

#### Добавлена конфигурация (в конец файла):
```python
MEMORY_SECTIONS = {
    "личное": "01 Личное",
    "работа": "02 Работа и технологии",
    "музыка": "03 Музыка",
    # ... и т.д.
}

MEMORY_MOC_PATH = Path(...) / "00 MOC.md"
MEMORY_HISTORY_PATH = Path(...) / ".memory_history.json"
```

---

### 4. `mixins/periodic.py`

#### Функция `_write_diary()` — обновлена

**Изменения:**
- Извлечение ссылок из сгенерированного текста (regex)
- Очистка текста от блока ссылок
- Вызов `obsidian.write_diary(clean_text, links=links)`

---

### 5. `mixins/dialogue.py`

#### Функция `_process_message_side_effects()` — обновлена

**Изменения:**
- Передача `context=lower` в `add_task()` и `add_idea()`
- Авто-генерация ссылок на основе ключевых слов

**Пример:**
```python
elif any(k in lower for k in self._TASK_KW):
    obsidian.add_task(text, context=lower)  # было: add_task(text)
```

---

### 6. `memory/Yuki/Память.md`

**Изменение:** Превращён в файл-перенаправление на `00 MOC.md`

**Содержание:**
- Краткая навигация по разделам
- Ссылка на `00 MOC` (полная версия)
- Ссылка на `Память (старое)` (архив)

---

### 7. `memory/Yuki/Дневник/*.md` (обновлены)

**Файлы:** `2026-03-24.md`, `2026-03-25.md`, `2026-03-26.md`

**Изменения:**
- Добавлен блок "Связанные разделы:" с [[ссылки]]
- Добавлена мета-информация `*записано Юки*`

**Пример:**
```markdown
# 2026-03-25

Шесть помодоро — неплохо для вторника...

---

**Связанные разделы:**
- [[03 Музыка]]
- [[02 Работа и технологии]]
- [[01 Личное]]

*записано Юки*
```

---

## 📊 Схема работы системы

```
┌─────────────────────────────────────────────────────────────────┐
│ 1. MascotApp._record_observation() → update_memory()           │
│                                                                 │
│ 2. memory_links.get_relevant_sections(observations, top_n=3)   │
│    - Алгоритмический поиск по ключевым словам (без LLM)        │
│    - Загружает только 3 релевантных раздела + MOC              │
│                                                                 │
│ 3. memory_links.get_history_for_context(hours=24)              │
│    - Берёт последние 24ч из .memory_history.json               │
│    - Для проверки на дубликаты                                 │
│                                                                 │
│ 4. LLM генерирует JSON: {section, content, links, is_new}      │
│                                                                 │
│ 5. memory_links.get_section_file(section)                      │
│    - Если статический → возвращает путь                        │
│    - Если новый → создаёт _{safe_name}.md                      │
│                                                                 │
│ 6. Запись в файл + проверка на дубликаты                       │
│                                                                 │
│ 7. memory_links.save_history_entry()                           │
│    - Сохраняет в .memory_history.json                          │
│                                                                 │
│ 8. memory_links.update_retroactive_links()                     │
│    - Добавляет обратные ссылки в старые записи                 │
│                                                                 │
│ 9. memory_links.update_moc_timestamp()                         │
│    - Обновляет дату в 00 MOC.md                                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 🗺️ Структура графа Obsidian

```
                    ┌─────────────┐
                    │  00 MOC     │ ← центр навигации
                    └──────┬──────┘
                           │
         ┌─────────────────┼─────────────────┐
         │                 │                 │
    ┌────▼────┐      ┌────▼────┐      ┌────▼────┐
    │01 Личное│      │03 Музыка│      │07 Отнош.│
    └────┬────┘      └────┬────┘      └────┬────┘
         │               │                 │
         │          ┌────▼────┐           │
         └─────────→│Дневник  │←──────────┘
                    │27.03.26 │
                    └─────────┘

Обратные ссылки:
- В старых записях → новые (ретроспективно)
- В новых записях → старые (через [[ссылки]])
```

---

## 💰 Экономия токенов

| Было | Стало |
|------|-------|
| Загрузка всей памяти (~3000 символов) | Загрузка топ-3 разделов (~1000 каждый) + MOC (~500) |
| Без проверки дубликатов | История за 24ч для проверки |
| Запись в один файл | Запись в правильные разделы |
| Без обратных ссылок | Ретроспективное обновление |

**Итого:** ~4000-4500 токенов на запрос (но более точные записи → меньше повторов → экономия в долгосроке).

---

## 🏷️ Маппинг ключевых слов → разделы

| Ключевые слова | Раздел |
|----------------|--------|
| личное, характер, быт | `[[01 Личное]]` |
| работа, код, программ, технологии | `[[02 Работа и технологии]]` |
| музыка, трек, песн, исполнитель | `[[03 Музыка]]` |
| аниме, сериал, фильм, смотрит | `[[04 Аниме]]` |
| игры, играет | `[[05 Игры]]` |
| здоровье, сон, лекарств, таблет | `[[06 Здоровье]]` |
| юки, отношени, чувств, ласков, прозвищ | `[[07 Отношение к Юки]]` |

---

## 📁 Итоговая структура `memory/Yuki/`

```
memory/Yuki/
├── 00 MOC.md                    # Главная навигация
├── 01 Личное.md                 # Разделы памяти
├── 02 Работа и технологии.md
├── 03 Музыка.md
├── 04 Аниме.md
├── 05 Игры.md
├── 06 Здоровье.md
├── 07 Отношение к Юки.md
├── Память.md                    # Перенаправление на 00 MOC
├── Память (старое).md           # Архив оригинала
├── _Шаблоны.md                  # Документация форматов
├── _История изменений.md        # Документация истории
├── .memory_history.json         # История изменений (авто)
├── .relationship.json           # Уровень отношений
├── .mood.json                   # Настроение Юки
├── Музыка.md                    # Авто-рейтинги
├── Видео.md                     # Авто-рейтинги
├── Игры.md                      # Авто-рейтинги
├── Дневник/
│   ├── 2026-03-24.md
│   ├── 2026-03-25.md
│   └── 2026-03-26.md
├── Задачи/                      # Авто-задачи
└── Идеи/                        # Авто-идеи
```

---

## ✅ Чек-лист реализованного

- [x] `services/memory_links.py` — модуль для ссылок, истории, поиска
- [x] `services/llm.py` — `update_memory()` с алгоритмическим поиском
- [x] `services/llm.py` — `generate_diary()` с генерацией ссылок
- [x] `services/obsidian.py` — `write_diary()` с ссылками
- [x] `services/obsidian.py` — `add_task()` с ссылками
- [x] `services/obsidian.py` — `add_idea()` с ссылками
- [x] `config.py` — конфигурация MEMORY_SECTIONS
- [x] `mixins/periodic.py` — `_write_diary()` с извлечением ссылок
- [x] `mixins/dialogue.py` — `_process_message_side_effects()` с контекстом
- [x] `memory/Yuki/00 MOC.md` — навигационный узел
- [x] `memory/Yuki/_Шаблоны.md` — документация
- [x] `memory/Yuki/_История изменений.md` — документация истории
- [x] `memory/Yuki/Память (старое).md` — архив
- [x] `memory/Yuki/Дневник/*.md` — обновлены форматы
- [x] `IDEAS_EXPANDED.md` — добавлен раздел "Реализовано"

---

## 🚀 Следующие шаги (для Claude)

1. **Протестировать** — запустить Юки, проверить запись в память
2. **Проверить граф** — открыть в Obsidian, убедиться что ссылки работают
3. **Мониторинг** — проверить `.memory_history.json` на корректность записей
4. **Оптимизация** — при необходимости настроить `top_n` для релевантности

---

*Создано: 27.03.2026*  
*Для: Claude Code*  
*Цель: Быстрый анализ изменений сессии*

---

## 🔥 Дополнительно: Hot Swap Модули

**Реализовано во второй части сессии:**

### Созданные файлы

1. **`services/mod_manager.py`** — менеджер для горячей перезагрузки модулей
2. **`mixins/mods_manager.py`** — UI окно управления модами
3. **`services/plugplay.py`** — Plug & Play для новых модулей (реакция Юки)
4. **`mods/xtts_voice.py`** — модуль для смены голосов XTTS v2
5. **`mods/voices/`** — папка для семплов голосов
6. **`HOTSWAP_MODULES.md`** — полная документация
7. **`mods/REQUIREMENTS.txt`** — зависимости для модов

### Изменённые файлы

1. **`app.py`** — добавлен `ModsManagerMixin`, инициализация `mod_manager` и `plugplay`
2. **`services/tts.py`** — поддержка XTTS v2 и горячей смены голосов

### Возможности

- ✅ Перезагрузка модулей без перезапуска Юки
- ✅ UI для управления модами (ПКМ → 📦 Модули)
- ✅ Смена голосов XTTS v2 на лету
- ✅ **Plug & Play** — Юки реагирует на новые модули фразами
- ✅ Включение/выключение отдельных модулей
- ✅ Логирование всех действий
- ✅ Автоматическая перезагрузка при изменении файлов

### Plug & Play реакции

При добавлении нового `.py` файла в `mods/`:

1. Юки говорит случайную фразу:
   - "О, новый модуль: my_mod.py. Интересно."
   - "Модуль my_mod.py? Надеюсь, ничего не сломаешь."
   - "Хм. my_mod.py. Смотрю, ты не скучаешь."

2. Показывает эмоцию (smug/annoyed/deadpan)

3. Автоматически включает и перезагружает модуль

**Важно:** Реагирует только на модули которых не было при старте!

---

## 🧩 Yuki Mod Protocol (YMP)

**Реализовано в третьей части сессии:**

### Созданные файлы

1. **`core/ymp_protocol.py`** — базовые классы протокола
2. **`core/ymp_sources.py`** — источники данных (webhook, websocket, polling, etc.)
3. **`services/ymp_registry.py`** — расширенный реестр хуков
4. **`mixins/ymp_integration.py`** — интеграция с приложением
5. **`core/mods_loader.py`** — обновлён с YMP API
6. **`app.py`** — инициализация YMP
7. **`YMP_PROTOCOL.md`** — полная документация
8. **`mods/examples/`** — примеры модулей

### Возможности YMP

- ✅ **Кастомные хуки** — создавай свои события
- ✅ **Источники данных** — webhook, WebSocket, polling, file watch, clipboard, system events
- ✅ **Действия (Actions)** — функции которые могут вызывать модули
- ✅ **Контекст** — общее хранилище данных для модулей
- ✅ **Фильтры** — substring, regex, function filters
- ✅ **Приоритеты** — контролируй порядок выполнения

### Примеры модулей

```python
# mods/my_mod.py
from core.ymp_sources import WebhookSource

def setup(api):
    # Кастомный хук
    api.register_hook("game_event", arg_types=(str, dict))
    
    # Источник (webhook на порту 8765)
    api.create_source("webhook", WebhookSource(port=8765))
    
    # Подписка на события
    @api.on("webhook_request")
    def on_request(method, path, body):
        if path == "/notify":
            api.show_phrase(body.get("message", ""), "pleased")
    
    # Действие
    @api.register_action("unlock_achievement")
    def unlock(name: str):
        api.show_phrase(f"🏆 {name}!", "happy")
```

### Источники данных

| Источник | Описание |
|----------|----------|
| `WebhookSource` | HTTP webhook для внешних событий |
| `WebSocketSource` | WebSocket подключения |
| `FileWatchSource` | Мониторинг файлов |
| `ClipboardSource` | Буфер обмена |
| `SystemEventSource` | Системные события Windows |
| `PollingSource` | Периодический опрос API |

### Встроенные хуки

- `startup`, `periodic`, `hover`, `open`, `close`, `music`, `watch`
- `right_click_menu`, `tg_message`, `message`

### Кастомные хуки

Любой хук через `api.register_hook()`:

```python
api.register_hook("my_hook", arg_types=(str, int))
api.trigger_hook("my_hook", "arg1", 42)
```

---

## 📦 Зависимости модулей (YMP Deps)

**Реализовано:** 27.03.2026

### Созданные файлы

1. **`core/ymp_metadata.py`** — парсинг метаданных из модулей
2. **`core/mods_loader.py`** — обновлён с проверкой зависимостей
3. **`scripts/ymp-install.py`** — установка зависимостей
4. **`docs/MODS_DEPENDENCIES.md`** — документация системы

### Возможности

- ✅ **Метаданные в модуле** — указывай зависимости в начале файла
- ✅ **Авто-обнаружение** — проверка при загрузке модуля
- ✅ **Установка одной командой** — `python scripts/ymp-install.py --all`
- ✅ **Fallback** — работает с модулями без метаданных

### Пример модуля с зависимостями

```python
# mods/weather_mod.py
# --- YMP-METADATA ---
# name: Weather Mod
# version: 1.0.0
# requires: requests, pyowm
# description: Погода для Юки
# --- END-METADATA ---

import requests
import pyowm

def setup(api):
    ...
```

### Команды

```bash
# Проверить что нужно
python scripts/ymp-install.py --check

# Установить всё
python scripts/ymp-install.py --all

# Установить для модуля
python scripts/ymp-install.py weather_mod.py

# Показать список модулей
python scripts/ymp-install.py --list
```
