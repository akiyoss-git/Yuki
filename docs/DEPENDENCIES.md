# 📦 Зависимости Юки

## ✅ Обязательные пакеты

Эти пакеты необходимы для базовой работы Юки:

```bash
pip install -r requirements.txt
```

| Пакет | Версия | Назначение |
|-------|--------|------------|
| `openai` | >=1.0.0 | LLM API (Gemini через aitunnel) |
| `python-telegram-bot` | >=20.0 | Telegram бот |
| `vosk` | >=0.3.45 | Распознавание речи (локально) |
| `sounddevice` | >=0.4.0 | Работа с микрофоном |
| `pyttsx3` | >=2.90 | TTS (Windows SAPI) |
| `Pillow` | >=10.0.0 | Обработка спрайтов |
| `playwright` | >=1.40.0 | Управление браузером |
| `python-dotenv` | >=1.0.0 | Загрузка .env файла |

---

## 🔌 Опциональные пакеты

### XTTS v2 (смена голосов)

**⚠️ Требует Python 3.9, 3.10, 3.11 или 3.12!**

Для Python 3.13+ пакет TTS не поддерживается. Если хочешь использовать XTTS:

1. Создай отдельный venv с Python 3.11:
   ```bash
   py -3.11 -m venv venv-xtts
   venv-xtts\Scripts\activate
   pip install TTS>=0.21.0
   ```

2. Или используй альтернативный TTS (pyttsx3 уже установлен)

**Требования:**
- Python 3.9-3.12
- 2GB+ RAM
- NVIDIA GPU (опционально, ускоряет синтез)

**Инструкция:** См. `docs/XTTS_INSTALL.md`

---

### Hot Swap модули (watchdog)

Для авто-перезагрузки модулей при изменении файлов:

```bash
pip install watchdog>=3.0.0
```

**Назначение:**
- Plug & Play для новых модулей
- Авто-перезагрузка при изменении `.py` файлов

---

## 🚀 Быстрая установка

### Базовая версия

```bash
# Активируй venv
.\venv\Scripts\activate

# Установи зависимости
pip install -r requirements.txt

# Установи playwright браузер
playwright install
```

### Полная версия (с XTTS)

```bash
# Активируй venv
.\venv\Scripts\activate

# Установи базовые зависимости
pip install -r requirements.txt

# Установи XTTS
pip install TTS>=0.21.0 playsound>=1.3.0

# Установи watchdog для hot swap
pip install watchdog>=3.0.0

# Установи playwright браузер
playwright install
```

---

## 🗑️ Неиспользуемые пакеты

В проекте **НЕ используются** (можно удалить из venv):

```
acoustics
audiomentations
ctranslate2
faster-whisper
librosa
openwakeword
primePy
Resemblyzer
speechbrain
torch-audiomentations
torch_pitch_shift
umap-learn
```

**Примечание:** Эти пакеты были установлены для экспериментов с wake word и audio processing, но сейчас не используются.

---

## 📊 Текущее состояние

| Пакет | Установлен | Используется |
|-------|------------|--------------|
| `openai` | ✅ | ✅ `services/llm.py`, `services/stt.py` |
| `python-telegram-bot` | ✅ | ✅ `services/tg_bot.py` |
| `vosk` | ✅ | ✅ `mods/ears.py` |
| `srt` | ✅ | ✅ (для vosk) |
| `sounddevice` | ✅ | ✅ `mods/ears.py` |
| `pyttsx3` | ✅ | ✅ `services/tts.py` |
| `Pillow` | ✅ | ✅ `ui/sprites.py` |
| `playwright` | ✅ | ✅ `mods/youtube.py`, `mods/anime.py` |
| `python-dotenv` | ✅ | ✅ `config.py` |
| `watchdog` | ✅ | ✅ `services/plugplay.py` |
| `TTS` | ❌ | ⚠️ Не поддерживается для Python 3.13 |

---

## 🔗 Ссылки

- [XTTS_INSTALL.md](docs/XTTS_INSTALL.md) — Установка XTTS v2
- [ENV_SETUP.md](docs/ENV_SETUP.md) — Настройка .env
- [YMP_PROTOCOL.md](docs/YMP_PROTOCOL.md) — Yuki Mod Protocol

---

*Теги: #зависимости #pip #требования #установка*
