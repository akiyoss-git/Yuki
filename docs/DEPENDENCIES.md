# Зависимости Юки

---

## Установка

```bash
pip install -r requirements.txt
```

---

## Обязательные пакеты

| Пакет | Назначение |
|-------|-----------|
| `openai>=1.0.0` | LLM API (OpenAI-совместимый интерфейс) |
| `python-telegram-bot>=20.0` | Telegram бот |
| `vosk>=0.3.45` | Распознавание речи (локально) |
| `srt>=3.5.0` | Субтитры (для vosk) |
| `sounddevice>=0.4.0` | Микрофон |
| `pyttsx3>=2.90` | TTS (Windows SAPI) |
| `Pillow>=10.0.0` | Обработка спрайтов |
| `playwright>=1.40.0` | Браузер (YouTube, аниме) |
| `python-dotenv>=1.0.0` | Загрузка .env |
| `watchdog>=3.0.0` | Hot Swap модов |
| `lightrag-hku>=1.4.0` | LightRAG граф-память |
| `numpy>=1.24.0` | Эмбеддинги LightRAG |
| `aiohttp` | Асинхронные HTTP запросы (LightRAG, Яндекс API) |

---

## Внешние зависимости (не pip)

### Ollama

Требуется для LightRAG (граф-память).

Установить: https://ollama.com

Модели:
```bash
ollama pull qwen3:8b          # insert (извлечение сущностей)
ollama pull qwen2.5:1.5b      # query (синтез ответов)
ollama pull nomic-embed-text  # эмбеддинги
```

### Playwright браузер

```bash
playwright install chromium
```

---

## Текущее состояние пакетов

| Пакет | Используется в |
|-------|---------------|
| `openai` | `services/llm.py`, `services/lightrag_memory.py` |
| `python-telegram-bot` | `services/tg_bot.py` |
| `vosk` | `mods/ears.py` |
| `sounddevice` | `mods/ears.py` |
| `pyttsx3` | `services/tts.py` |
| `Pillow` | UI спрайты |
| `playwright` | `mods/youtube.py`, `mods/anime.py` |
| `python-dotenv` | `config.py` |
| `watchdog` | `services/plugplay.py` |
| `lightrag-hku` | `services/lightrag_memory.py` |
| `numpy` | `services/lightrag_memory.py` |
| `aiohttp` | `services/lightrag_memory.py`, `mods/yandex_smart_home.py` |

---

## Опциональные пакеты

### XTTS v2 (альтернативный TTS)

Требует Python 3.9–3.12. Для Python 3.13+ не поддерживается.

```bash
# Отдельный venv с Python 3.11
py -3.11 -m venv venv-xtts
venv-xtts\Scripts\activate
pip install TTS>=0.21.0 playsound>=1.3.0
```

---

## Ссылки

- [ENV_SETUP.md](ENV_SETUP.md) — настройка конфига
- [YMP_PROTOCOL.md](YMP_PROTOCOL.md) — создание модов
