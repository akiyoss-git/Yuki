"""
stt.py — транскрипция аудио через Gemini (aitunnel).
Используется для Telegram голосовых сообщений и ears.py.
"""

import base64
import subprocess
import tempfile
from pathlib import Path

import openai

from core import log
from config import API_KEY, BASE_URL, MODEL

_client      = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL)
_SAMPLE_RATE = 16000


def on_model_ready(cb) -> None:
    """Нет загрузки модели — вызывает колбэк сразу (иконка микрофона зелёная с старта)."""
    try:
        cb()
    except Exception:
        pass


def get_model():
    """Vosk не используется. Для обратной совместимости."""
    return None


def transcribe_file(audio_path: str) -> str:
    """
    Расшифровывает аудиофайл через Gemini.
    Конвертирует в WAV 16kHz/mono через ffmpeg, затем отправляет base64.
    Возвращает пустую строку при ошибке.
    """
    tmp_wav = tempfile.mktemp(suffix=".wav")
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-i", audio_path,
                "-ar", str(_SAMPLE_RATE), "-ac", "1", "-f", "wav", tmp_wav,
            ],
            capture_output=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode(errors="replace")[:300]
            log.debug(f"[stt] ffmpeg ошибка (код {proc.returncode}): {err}")
            return ""

        with open(tmp_wav, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()

        return transcribe_wav(b64)

    except FileNotFoundError:
        log.debug("[stt] ffmpeg не найден — установи ffmpeg и добавь в PATH")
        return ""
    except Exception as e:
        log.debug(f"[stt] ошибка транскрипции: {e}")
        return ""
    finally:
        Path(tmp_wav).unlink(missing_ok=True)


def transcribe_wav(b64: str) -> str:
    """Готовый WAV из микрофона не требует ffmpeg или временных файлов."""
    try:
        resp = _client.chat.completions.create(
            model=MODEL,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": "Распознай речь на русском языке. Верни только текст, без пояснений."},
                    {"type": "input_audio", "input_audio": {"data": b64, "format": "wav"}},
                ],
            }],
            max_tokens=300,
            temperature=0,
        )
        text = (resp.choices[0].message.content or "").strip()
        return text

    except Exception as exc:
        log.debug(f"[stt] Не удалось распознать речь: {type(exc).__name__}")
        return ""
