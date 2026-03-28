# Yuki TTS API — стандарт

Любой TTS сервер для Юки должен:
- слушать на порту **8080**
- реализовывать следующий HTTP API

---

## Эндпоинты

### GET /health

Проверка доступности сервера.

**Response 200:**
```json
{
  "status": "ok",
  "model": "xtts_v2"
}
```

---

### GET /speakers

Список поддерживаемых голосов / эмоций.

**Response 200:**
```json
{
  "neutral":   { "found": 3 },
  "happy":     { "found": 2 },
  "annoyed":   { "found": 2 },
  "angry":     { "found": 2 },
  "sleepy":    { "found": 2 },
  "surprised": { "found": 2 },
  "deadpan":   { "found": 1 },
  "smug":      { "found": 1 },
  "smirk":     { "found": 1 },
  "laughing":  { "found": 1 },
  "pleased":   { "found": 2 }
}
```

---

### POST /tts

Синтез речи, возвращает WAV файл целиком.

**Request:**
```json
{
  "text": "Привет, это тест.",
  "emotion": "neutral"
}
```

| Поле | Тип | Обязательное | Описание |
|------|-----|:---:|---------|
| `text` | string | ✓ | Текст для синтеза |
| `emotion` | string | — | Эмоция голоса (default: `"neutral"`) |

**Response 200:** `audio/wav` — WAV файл (PCM 16-bit, 24000 Hz, mono)

**Response 400/500:**
```json
{ "error": "описание ошибки" }
```

---

### POST /tts/stream

Потоковый синтез — начинает отдавать аудио сразу, не дожидаясь конца генерации.

**Request:** аналогично `/tts`

**Response 200:**
- `Content-Type: audio/raw`
- `X-Sample-Rate: 24000`
- Body: chunked поток **float32 PCM**, 24000 Hz, mono

Каждый чанк — произвольное количество float32 сэмплов (little-endian).

---

## Эмоции

| Эмоция | Описание |
|--------|----------|
| `neutral` | Нейтральная речь |
| `happy` | Радость |
| `pleased` | Довольная |
| `annoyed` | Раздражение |
| `angry` | Злость |
| `sleepy` | Сонная |
| `surprised` | Удивление |
| `deadpan` | Монотонная |
| `smug` | Самодовольная |
| `smirk` | С усмешкой |
| `laughing` | Смеётся |

Если сервер не поддерживает конкретную эмоцию — использует `neutral`.

---

## Текущие реализации

| Сервер | Репозиторий | Движок |
|--------|-------------|--------|
| XTTS v2 | `../tts_server/` | Coqui TTS XTTS v2, голос Ферн |

---

## Клиент (Юки)

`services/tts_client.py` — универсальный клиент, читает URL из `yuki.conf`:

```toml
[xtts_server]
url = "http://127.0.0.1:8080"
```

По умолчанию `http://127.0.0.1:8080`.
