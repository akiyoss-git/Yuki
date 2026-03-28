# 🎤 Голоса для XTTS v2

## 📁 Структура

```
mods/voices/
├── neutral.wav    # Нейтральный голос
├── happy.wav      # Счастливый/довольный
├── annoyed.wav    # Раздражённый
├── sleepy.wav     # Сонный
├── surprised.wav  # Удивлённый
└── ...
```

## 🎯 Требования к семплам

**Формат:**
- WAV, 22050 Hz или 24000 Hz
- Длительность: 6-10 секунд
- Моно, 16-bit

**Содержание:**
- Чистый голос без фонового шума
- Одна интонация (без резких переходов)
- Пример текста: "Привет, это тестовая запись голоса для Юки"

## 🎙️ Как записать

### Вариант 1: Онлайн диктофон

1. Открой https://online-voice-recorder.com/ru/
2. Запиши фразу (6-10 сек)
3. Скачай WAV
4. Переименуй в `neutral.wav`, `happy.wav`, etc.
5. Положи в `mods/voices/`

### Вариант 2: Audacity

1. Открой Audacity
2. Запиши голос
3. Обрежь до 6-10 сек
4. Экспорт → WAV → 22050 Hz, Mono
5. Положи в `mods/voices/`

### Вариант 3: Python (если есть микрофон)

```python
import sounddevice as sd
import wave

# Запись 5 секунд
recording = sd.rec(int(5 * 22050), samplerate=22050, channels=1)
sd.wait()

# Сохранение
with wave.open('neutral.wav', 'w') as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(22050)
    f.writeframes(recording.tobytes())
```

## 🎭 Эмоции

| Файл | Эмоция | Пример фразы |
|------|--------|--------------|
| `neutral.wav` | Нейтральная | "Я работаю в штатном режиме" |
| `happy.wav` | Довольная | "Это неожиданно приятно" |
| `annoyed.wav` | Раздражённая | "Ты серьёзно? Опять?" |
| `sleepy.wav` | Сонная | "Тихо. Я думаю." |
| `surprised.wav` | Удивлённая | "Эй! Что ты делаешь?" |
| `angry.wav` | Злая | "Убери руку немедленно!" |
| `pleased.wav` | Довольная | "Неплохо. Продолжай." |
| `deadpan.wav` | Сухая | "Ладно. Что ещё." |

## 🧪 Тестирование

```bash
# Запустить тест
python test_xtts.py

# Проверить вывод
ls test_output/
```

## ⚠️ Проблемы

### "TTS не установлен"
```bash
pip install TTS>=0.21.0
```

### "No speaker_wav"
- Проверь что файлы в `mods/voices/`
- Проверь что формат WAV (не MP3!)

### "CUDA out of memory"
- XTTS требует 2GB+ VRAM
- Или используй CPU (медленнее)

---

*Теги: #xtts #tts #голос #семплы*
