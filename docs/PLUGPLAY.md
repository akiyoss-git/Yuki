# 🔌 Plug & Play Модули для Юки

**Статус:** ✅ Работает  
**Зависимости:** `pip install watchdog`

---

## 🎯 Что это

Юки автоматически реагирует на добавление новых модулей в папку `mods/` **без перезапуска**.

---

## 🔥 Как работает

### При запуске Юки

1. Сканирует `mods/` → запоминает какие модули есть
2. Запускает `watchdog` мониторинг
3. Ждёт изменений

### При добавлении нового модуля

```
1. Кладёшь новый .py файл в mods/
     ↓
2. watchdog обнаруживает создание файла
     ↓
3. Plug & Play проверяет: "Этого модуля не было при старте?"
     ↓
4. Если НОВЫЙ:
   - Юки говорит случайную фразу
   - Показывает эмоцию
   - Автоматически включает модуль
   - Перезагружает все модули
```

---

## 💬 Примеры реакций

| Фраза | Эмоция |
|-------|--------|
| "О, новый модуль: my_mod.py. Интересно." | smug |
| "Модуль my_mod.py? Надеюсь, ничего не сломаешь." | annoyed |
| "Хм. my_mod.py. Смотрю, ты не скучаешь." | deadpan |
| "Новый модуль... Придётся с ним работать. Ладно." | pleased |
| "my_mod.py? Надеюсь, это не очередная игра." | annoyed |

---

## 🚀 Использование

### 1. Установи watchdog

```bash
pip install watchdog
```

### 2. Запусти Юки

```bash
# Монолит
python mascot.py

# Или headless backend (без GUI)
python backend.py
```

### 3. Добавь новый модуль

Просто положи `.py` файл в `mods/`:

```bash
# Пример: создаёшь новый модуль
echo "def setup(api): pass" > mods/hello_world.py
```

### 4. Юки отреагирует!

Через 1-2 секунды Юки скажет фразу и покажет эмоцию.

---

## ⚙️ Настройки

### Изменить фразы

Открой `services/plugplay.py`, найди `_on_new_mod_detected`:

```python
phrases = [
    "Твоя фраза здесь",
    "Ещё одна фраза",
]
```

### Изменить эмоции

```python
emotions = ["smug", "pleased", "annoyed", "deadpan"]
```

### Отключить Plug & Play

Закомментируй в `app.py` (монолит) или `server/backend_app.py` (backend):

```python
# init_plugplay(self)
```

---

## 🐛 Troubleshooting

### "watchdog не установлен"

```bash
pip install watchdog
```

### "Юки не реагирует на новые модули"

1. Проверь что `watchdog` установлен:
   ```bash
   python -c "from watchdog.observers import Observer; print('OK')"
   ```

2. Проверь что модуль был добавлен ПОСЛЕ запуска Юки

3. Проверь логи:
   ```
   debug.log → [plugplay] записи
   ```

### "Модуль не загружается"

1. Проверь синтаксис:
   ```bash
   python -m py_compile mods/my_mod.py
   ```

2. Проверь что есть `def setup(api):`

3. Открой **📦 Модули** → проверь статус

---

## 📊 Схема работы

```
┌─────────────────────────────────────────────────────────┐
│ 1. При запуске: scan_initial_mods()                    │
│    → initial_mods = {"xtts_voice.py"}                  │
│                                                         │
│ 2. Запуск watchdog: observer.start()                   │
│                                                         │
│ 3. Пользователь кладёт: mods/new_mod.py               │
│                                                         │
│ 4. on_created() → mod_name = "new_mod.py"             │
│                                                         │
│ 5. Проверка: new_mod.py в initial_mods?               │
│    → НЕТ → это новый модуль!                           │
│                                                         │
│ 6. Реакция Юки:                                         │
│    - show_phrase()                                      │
│    - set_emotion()                                      │
│    - enable_mod()                                       │
│    - reload_all()                                       │
└─────────────────────────────────────────────────────────┘
```

---

## 📝 API для разработчиков

### Получить менеджер

```python
from services.plugplay import get_plugplay_manager

manager = get_plugplay_manager()
if manager:
    initial = manager.get_initial_mods()  # Модули при старте
    running = manager.is_running()         # Запущен ли мониторинг
```

### Отключить мониторинг

```python
manager.stop()
```

---

## 🔗 Ссылки

- [HOTSWAP_MODULES.md](HOTSWAP_MODULES.md) — Общая документация
- [SESSION_SUMMARY.md](SESSION_SUMMARY.md) — Итоги сессии

---

*Теги: #plugplay #модули #watchdog #hotswap*
