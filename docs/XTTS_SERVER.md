# XTTS TTS Server

**Статус:** текущая реализация TTS
**Python:** 3.11 (Coqui TTS не поддерживает 3.12+)
**Порт:** 8080

---

## Архитектура

```
Юки (Python 3.13)
    ↓ services/tts_client.py → HTTP POST /tts
xtts_server.py (Python 3.11, xtts-venv)
    ↓ XTTS v2 + голос Ферн (voices/fern_samples/)
WAV → sounddevice
```

Юки и сервер — отдельные процессы. Сервер нужно запускать вручную перед запуском Юки.

---

## Запуск

```bash
cd my-personal-alt-girl
xtts-venv\Scripts\python311.exe xtts_server.py
```

Первый старт — ~30 сек (загрузка модели). Последующие — быстрее.

---

## Голоса

Семплы голоса Ферн: `voices/fern_samples/` и `voices/fern_dataset_ru/`.
Маппинг эмоций → файлы: константа `EMOTION_FILES` в `xtts_server.py`.

---

## API

Описание всех эндпоинтов — `TTS_API.md` в корне проекта.
Краткая схема: `GET /health`, `GET /speakers`, `POST /tts`, `POST /tts/stream`.

---

## Установка

```bash
py -3.11 -m venv xtts-venv
xtts-venv\Scripts\activate
pip install "TTS>=0.21.0" flask flask-cors scipy soundfile
```

Модель XTTS v2 (~1.8GB) скачивается автоматически при первом запуске в `~/.local/share/tts/`.

---

## Особенности реализации

| Проблема | Патч |
|----------|------|
| PyTorch 2.6+ требует `weights_only=True` при загрузке | `torch.load` пропатчен с `weights_only=False` |
| torchaudio 2.5+ требует FFmpeg DLL | `torchaudio.load` пропатчен через soundfile |
| Coqui TTS логирует кириллицу в stdout → падение на Windows | `sys.stdout.reconfigure(encoding='utf-8')` в начале |
| ruaccent добавляет combining acute `\u0301` → XTTS падает | `accentuate()` полностью отключена |
