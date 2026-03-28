# 📦 Зависимости модулей Юки

**Статус:** ✅ Работает  
**Версия:** 1.0  
**Дата:** 27.03.2026

---

## 📋 Описание

Система автоматической проверки и установки зависимостей для модулей Юки.

**Возможности:**
- ✅ Автоматическое обнаружение недостающих пакетов
- ✅ Метаданные в файле модуля
- ✅ Установка одной командой
- ✅ Fallback для модулей без метаданных

---

## 🚀 Быстрый старт

### 1. Создай модуль с метаданными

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
    @api.on("startup")
    def on_startup():
        api.show_phrase("Weather Mod загружен!", "happy")
```

### 2. Запусти Юки

```bash
python mascot.py
```

**Вывод:**
```
⚠️  1 модулей требуют зависимости: weather_mod.py
⚠️  Запусти: python scripts/ymp-install.py --all
```

### 3. Установи зависимости

```bash
python scripts/ymp-install.py --all
```

**Вывод:**
```
📦 Установка 2 пакетов для 1 модулей...

📦 Установка: requests, pyowm
Collecting requests
  Downloading...
Collecting pyowm
  Downloading...

✅ Готово! Перезапустите Юки для загрузки модулей.
```

### 4. Перезагрузи модули

```
ПКМ по Юки → 📦 Модули → 🔄 Перезагрузить все
```

---

## 📝 Формат метаданных

### Блок метаданных

```python
# --- YMP-METADATA ---
# name: <имя модуля>
# version: <версия>
# requires: <пакет1>, <пакет2>>=1.0
# optional: <опциональный пакет>
# description: <описание>
# --- END-METADATA ---
```

### Поля

| Поле | Обязательное | Описание |
|------|--------------|----------|
| `name` | ❌ | Имя модуля (по умолчанию = имя файла) |
| `version` | ❌ | Версия (по умолчанию = "1.0.0") |
| `requires` | ❌ | Список обязательных зависимостей |
| `optional` | ❌ | Список опциональных зависимостей |
| `description` | ❌ | Описание модуля |

### Примеры зависимостей

```python
# Простые пакеты
requires: requests, numpy, pillow

# С версиями
requires: requests>=2.28.0, numpy<2.0, pandas==2.0.0

# С опциональными
requires: requests
optional: pillow, opencv-python
```

---

## 🛠️ Команды ymp-install

### Проверить зависимости

```bash
python scripts/ymp-install.py --check
```

**Вывод:**
```
❌ Требуются зависимости для 3 модулей:

  weather_mod.py
     - requests
     - pyowm

  crypto_mod.py
     - ccxt
     - pandas

  image_mod.py
     - Pillow

Установить всё: python scripts/ymp-install.py --all
```

---

### Установить всё

```bash
python scripts/ymp-install.py --all
```

**Вывод:**
```
📦 Установка 5 пакетов для 3 модулей...

📦 Установка: requests, pyowm, ccxt, pandas, Pillow
...

✅ Готово! Перезапустите Юки для загрузки модулей.
```

---

### Установить для модуля

```bash
python scripts/ymp-install.py weather_mod.py
```

**Вывод:**
```
📦 Установка зависимостей для weather_mod.py...
📦 Установка: requests, pyowm
...
✅ weather_mod.py готов!
```

---

### Показать список модулей

```bash
python scripts/ymp-install.py --list
```

**Вывод:**
```
📦 Модули в mods/:

  ✅ basic_mod.py
  ⚠️  weather_mod.py
  ✅ custom_hook.py
  ⚠️  crypto_mod.py

Всего: 4
```

---

### С флагом upgrade

```bash
python scripts/ymp-install.py --all --upgrade
```

Обновляет существующие пакеты до последних версий.

---

## 📁 Файлы

| Файл | Назначение |
|------|------------|
| `mods/.missing_deps.json` | Автоматически создаётся, хранит недостающие зависимости |
| `scripts/ymp-install.py` | Скрипт установки зависимостей |
| `core/ymp_metadata.py` | Парсинг метаданных модулей |
| `core/mods_loader.py` | Загрузка модулей с проверкой зависимостей |

---

## 🔧 Как это работает

### Поток загрузки модуля

```
┌─────────────────────────────────────────────────────────┐
│ 1. mods_loader.py находит my_mod.py                    │
│                                                         │
│    ↓                                                    │
│                                                         │
│ 2. Читает первые 20 строк → ищет YMP-METADATA         │
│                                                         │
│    ↓                                                    │
│                                                         │
│ 3. Извлекает: requires=['requests', 'numpy>=1.20']    │
│                                                         │
│    ↓                                                    │
│                                                         │
│ 4. Проверяет установленные пакеты                      │
│                                                         │
│    ├─ Все установлены → Загружаем модуль ✅           │
│    │                                                     │
│    └─ Есть недостающие →                               │
│         ├─ Записать в .missing_deps.json               │
│         └─ Пропустить загрузку ⚠️                      │
│                                                         │
│    ↓                                                    │
│                                                         │
│ 5. Если нет метаданных → Пробуем импортовать          │
│    (fallback на ImportError)                           │
│                                                         │
│    ↓                                                    │
│                                                         │
│ 6. Модуль загружен или отложен                         │
└─────────────────────────────────────────────────────────┘
```

---

### Пример .missing_deps.json

```json
{
  "updated": "2026-03-27T14:30:00",
  "missing": {
    "weather_mod.py": ["requests", "pyowm"],
    "crypto_mod.py": ["ccxt", "pandas"]
  }
}
```

---

## 📚 Примеры модулей

### Простой модуль (без зависимостей)

```python
# mods/hello_mod.py
def setup(api):
    @api.on("startup")
    def on_startup():
        api.show_phrase("Привет!", "happy")
```

### Модуль с зависимостями

```python
# mods/weather_mod.py
# --- YMP-METADATA ---
# name: Weather Mod
# version: 1.0.0
# requires: requests
# description: Показывает погоду
# --- END-METADATA ---

import requests

def setup(api):
    @api.on("startup")
    def on_startup():
        response = requests.get("https://api.weather.com/...")
        api.show_phrase(f"Погода: {response.json()['temp']}°", "neutral")
```

### Модуль с опциональными зависимостями

```python
# mods/image_mod.py
# --- YMP-METADATA ---
# name: Image Mod
# version: 2.0.0
# requires: requests
# optional: Pillow, opencv-python
# description: Обработка изображений
# --- END-METADATA ---

import requests

try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

def setup(api):
    if HAS_PILLOW:
        @api.on("startup")
        def on_startup():
            api.show_phrase("Image Mod с Pillow!", "happy")
    else:
        @api.on("startup")
        def on_startup():
            api.show_phrase("Image Mod без Pillow 😔", "deadpan")
```

---

## 🐛 Troubleshooting

### "Модуль требует зависимости"

```bash
# Проверить что нужно
python scripts/ymp-install.py --check

# Установить
python scripts/ymp-install.py --all
```

### "Не могу установить пакет"

Проверь что venv активирован:

```bash
.\venv\Scripts\activate
python scripts/ymp-install.py --all
```

### "Модуль не загружается после установки"

Перезагрузи модули:

```
ПКМ по Юки → 📦 Модули → 🔄 Перезагрузить все
```

Или перезапусти Юки:

```bash
python mascot.py
```

---

## 🔗 Ссылки

- [YMP_PROTOCOL.md](YMP_PROTOCOL.md) — Yuki Mod Protocol
- [HOTSWAP_MODULES.md](HOTSWAP_MODULES.md) — Hot Swap система
- [DEPENDENCIES.md](DEPENDENCIES.md) — Основные зависимости Юки

---

*Теги: #модули #зависимости #pip #ymp #установка*
