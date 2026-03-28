# TTS — Интеграция в Юки

Описывает как Юки выбирает и использует TTS движок.

---

## Цепочка приоритетов

```
tts.py
  1. services/tts_client.py → port 8080 (/health проверка)
  2. services/orpheus_client.py → port 5005 (/v1/models проверка)
  3. pyttsx3 (Windows SAPI, всегда доступен)
```

Проверка доступности происходит один раз при старте воркер-потока.

---

## Файлы

| Файл | Роль |
|------|------|
| `services/tts.py` | Очередь, воркер, выбор движка |
| `services/tts_client.py` | HTTP клиент для порта 8080 (Yuki TTS API) |
| `services/orpheus_client.py` | HTTP клиент для порта 5005 (OpenAI-совместимый) |
| `xtts_server.py` | Реализация TTS API на XTTS v2 (Python 3.11) |
| `TTS_API.md` | Стандарт TTS API |

---

## Стандарт TTS API

**Любой TTS сервер для Юки** должен:
- слушать на **порту 8080**
- реализовывать API из `TTS_API.md`

`tts_client.py` работает с любым таким сервером — XTTS, будущий Orpheus fine-tune, что угодно.

---

## Конфиг

`yuki.conf`:
```toml
[xtts_server]
url = "http://127.0.0.1:8080"  # по умолчанию
```

---

## Использование в коде

```python
from services import tts

tts.speak("Привет!", emotion="happy")
tts.speak("...", emotion="annoyed", on_done=callback)
```

Эмоции: `neutral`, `happy`, `pleased`, `annoyed`, `angry`, `sleepy`, `surprised`, `deadpan`, `smug`, `smirk`, `laughing`.
