# Установка XTTS сервера

---

## Требования

- Python **3.11** (Coqui TTS не работает на 3.12+)
- NVIDIA GPU рекомендуется (без GPU синтез ~10-15 сек/фразу)
- ~3GB свободного места (venv + модель)

---

## Установка

```bash
cd my-personal-alt-girl

py -3.11 -m venv xtts-venv
xtts-venv\Scripts\activate
pip install "TTS>=0.21.0" flask flask-cors scipy soundfile
```

---

## Запуск

```bash
xtts-venv\Scripts\python311.exe xtts_server.py
```

При первом запуске модель XTTS v2 (~1.8GB) скачается автоматически.

Проверка:
```bash
curl http://localhost:8080/health
```

---

## Голоса

Семплы уже есть в `voices/fern_samples/` — голос Ферн из аниме «Провожающая в последний путь».

Чтобы добавить свои — положи WAV файлы (16-24kHz, моно, 4-10 сек) в `voices/` и добавь их в `EMOTION_FILES` в `xtts_server.py`.
