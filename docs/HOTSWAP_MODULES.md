# 🔥 Hot Swap Модули для Юки

**Дата реализации:** 27.03.2026  
**Статус:** ✅ Работает

---

## 📋 Что реализовано

### 1. Менеджер модулей (`services/mod_manager.py`)

**Возможности:**
- ✅ Горячая перезагрузка всех модулей
- ✅ Включение/выключение отдельных модулей
- ✅ Сохранение состояния (`.enabled.json`)
- ✅ Логирование действий (`.mod_log.json`)
- ✅ Статус каждого модуля (загружен, ошибка, перезапущен)

**API:**
```python
from services.mod_manager import get_mod_manager

manager = get_mod_manager()
manager.reload_all()              # Перезагрузить все модули
manager.enable_mod("my_mod.py")   # Включить модуль
manager.disable_mod("my_mod.py")  # Выключить модуль
manager.get_status_text()         # Текстовый статус
```

---

### 2. UI для управления модами (`mixins/mods_manager.py`)

**Окно управления:**
- 📦 Список всех модулей с иконками статуса
- 🔘 Кнопки: Включить, Выключить, Перезагрузить
- 📋 Просмотр логов
- 📁 Быстрый доступ к папке mods/

**Как открыть:**
1. ПКМ по Юки → **📦 Модули**
2. Или через код: `app.open_mods_manager()`

---

### 3. Plug & Play (`services/plugplay.py`) ⭐ НОВОЕ

**Возможности:**
- ✅ Автоматическое обнаружение новых модулей
- ✅ Реакция Юки на подключение (фраза + эмоция)
- ✅ Автоматическая перезагрузка нового модуля
- ✅ Тихая перезагрузка при изменении файла
- ✅ Игнорирует модули которые были при старте

**Как работает:**
```
1. При запуске сканирует mods/ → запоминает список
2. Запускает watchdog мониторинг
3. При появлении нового .py файла:
   - Юки говорит случайную фразу
   - Показывает эмоцию
   - Автоматически включает модуль
   - Перезагружает все модули
```

**Пример реакции:**
- "О, новый модуль: my_mod.py. Интересно." (smug)
- "Модуль my_mod.py? Надеюсь, ничего не сломаешь." (annoyed)
- "Хм. my_mod.py. Смотрю, ты не скучаешь." (deadpan)

**Зависимости:**
```bash
pip install watchdog
```

---

### 4. Модуль XTTS v2 (`mods/xtts_voice.py`)

**Возможности:**
- 🎤 Переключение голосов без перезапуска
- 🔊 Загрузка семплов из `mods/voices/<voice>/`
- ⚙️ Меню выбора голоса в ПКМ
- 💾 Сохранение активного голоса (`.active_voice.json`)

**Структура папок:**
```
mods/
├── xtts_voice.py              # Модуль переключения голосов
└── voices/
    ├── README.md              # Документация
    ├── default/
    │   ├── sample.wav         # Сэмпл (6-10 сек)
    │   └── config.json        # Конфигурация
    └── yuki/
        ├── sample.wav
        └── config.json
```

**Как переключить голос:**
1. ПКМ по Юки → **🎤 Голос**
2. Выбрать из списка
3. Юки подтвердит фразой

---

### 5. Обновлённый TTS (`services/tts.py`)

**Поддерживает:**
- 🔊 pyttsx3 (Windows SAPI) — по умолчанию
- 🎙 XTTS v2 — при наличии модели
- 🔄 Горячее переключение между движками

**Функции:**
```python
from services import tts

tts.start()                      # Запуск TTS
tts.speak("Текст")              # Синтез речи
tts.use_xtts(True)              # Включить XTTS
tts.is_xtts_available()         # Проверка доступности XTTS
```

---

## 🚀 Использование

### Быстрый старт

1. **Установи зависимости:**
   ```bash
   pip install watchdog TTS playsound
   ```

2. **Добавь модуль:**
   - Положи `.py` файл в `mods/`
   - Файл должен иметь `def setup(api):`
   - Юки отреагирует на новый модуль (Plug & Play)

3. **Открой менеджер:**
   - ПКМ по Юки → **📦 Модули**

4. **Перезагрузи:**
   - Нажми **🔄 Перезагрузить все**

5. **Проверь статус:**
   - 🟢 = загружен
   - 🔴 = ошибка
   - ⚪ = выключен

---

### Пример модуля

```python
# mods/hello_world.py
"""Пример простого модуля."""

def setup(api):
    @api.on("startup")
    def on_startup():
        api.show_phrase("Модуль загружен!", "happy")
    
    @api.on("hover")
    def on_hover():
        api.show_phrase("Не подглядывай!", "smug")
```

---

### Пример добавления голоса

1. **Создай папку:**
   ```
   mods/voices/my_voice/
   ```

2. **Положи сэмпл:**
   - `sample.wav` (6-10 секунд, 22050/24000 Hz)

3. **Создай config:**
   ```json
   {
     "name": "My Voice",
     "description": "Кастомный голос",
     "language": "ru"
   }
   ```

4. **Переключи:**
   - ПКМ → **🎤 Голос** → **My Voice**

---

## 📊 Структура файлов

```
my-personal-alt-girl/
├── server/                    # Backend (headless)
│   ├── scheduler.py           # BackendScheduler + SchedulerProxy
│   ├── app.py                 # FastAPI + WSConnectionManager
│   └── backend_app.py         # BackendApp без Tkinter
├── client/                    # Frontend клиент
│   ├── ws_client.py           # WS клиент с авто-реконнектом
│   └── frontend_app.py        # FrontendApp (Tkinter)
├── backend.py                 # Headless entry point
├── frontend.py                # Frontend entry point
├── app_combined.py            # Combined entry point
├── mascot.py                  # Монолит (Phase 1, + WS сервер)
├── services/
│   ├── mod_manager.py         # Менеджер модулей
│   └── tts.py                 # TTS с XTTS поддержкой
├── mixins/
│   └── mods_manager.py        # UI для управления
├── mods/
│   ├── xtts_voice.py          # Модуль голосов
│   ├── voices/                # Папка с голосами
│   │   ├── README.md
│   │   └── default/
│   │       ├── sample.wav
│   │       └── config.json
│   ├── .enabled.json          # Включённые модули
│   └── .mod_log.json          # Логи
└── app.py                     # Монолит MascotApp
```

---

## 🔧 API для разработчиков модов

### Базовый модуль

```python
def setup(api):
    # Хуки
    @api.on("startup")
    def on_startup():
        pass
    
    @api.on("hover")
    def on_hover():
        pass
    
    @api.on("open", "steam")  # Фильтр по приложению
    def on_steam(app):
        pass
    
    @api.on("music", "radiohead")  # Фильтр по треку
    def on_music(title, artist):
        pass
    
    @api.on("right_click_menu")
    def on_menu(menu):
        menu.add_command(label="Моя команда", command=cmd)
    
    # API методы
    api.show_phrase("Текст", "emotion")
    api.set_emotion("happy", "shy")
    api.send_tg("Сообщение в Telegram")
    api.register_touch_zone(0, 70, on_tick)
    
    # Состояние
    api.is_away
    api.is_pomo_running
    api.is_busy
    api.current_emotion
    api.current_app
```

---

## 🎯 Доступные хуки

| Хук | Аргументы | Описание |
|-----|-----------|----------|
| `startup` | `()` | После запуска приложения |
| `periodic` | `()` → `bool` | Каждый цикл фраз, `True` = блокировать Юки |
| `hover` | `()` | Мышь наведена на спрайт |
| `open` | `(app: str)` | Новое приложение в фокусе |
| `close` | `(app: str)` | Приложение потеряло фокус |
| `music` | `(title, artist)` | Новый трек |
| `watch` | `(title)` | Новое видео/аниме |
| `right_click_menu` | `(menu)` | Создание контекстного меню |
| `tg_message` | `(text)` | Сообщение из Telegram |

---

## 🛠️ Troubleshooting

### Модуль не загружается

1. Проверь синтаксис: `python -m py_compile mods/my_mod.py`
2. Проверь наличие `setup(api)`
3. Смотри логи: **📦 Модули** → **📋 Логи**

### Голос не переключается

1. Проверь формат сэмпла (WAV, 22050/24000 Hz)
2. Проверь длительность (6-10 секунд)
3. Перезагрузи модуль: **🔄 Перезагрузить все**

### UI не открывается

1. Проверь что `mixins/mods_manager.py` импортирован в `app.py`
2. Проверь что `ModsManagerMixin` добавлен в класс `MascotApp`

---

## 📈 Планы развития

### Уровень 1 (✅ Реализовано)
- [x] Горячая перезагрузка модулей
- [x] UI для управления
- [x] XTTS v2 модуль

### Уровень 2 (🔄 В работе)
- [ ] Авто-перезагрузка при изменении файлов (`watchdog`)
- [ ] Статус в баланс-баре
- [ ] Расширенные логи с цветами

### Уровень 3 (✅ Реализовано)
- [x] **Рефакторинг на компоненты** — Backend/Frontend Split (12.04.2026)
  - Backend headless: `python backend.py --port 7532`
  - Frontend Tkinter: `python frontend.py ws://localhost:7532/ws`
  - Android-ready WS протокол
- [ ] Hot Swap сервисов (weather, music, stt/tts)
- [ ] UI для настройки параметров модулей

---

## 🔗 Ссылки

- [XTTS_INSTALL.md](mods/XTTS_INSTALL.md) — Установка XTTS v2
- [voices/README.md](mods/voices/README.md) — Документация по голосам
- [SESSION_SUMMARY.md](SESSION_SUMMARY.md) — Общая документация сессии

---

*Теги: #hotswap #модули #xtts #tts #голос #ui*
