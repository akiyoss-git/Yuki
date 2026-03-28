"""
Orpheus TTS Client.
Интерфейс совместим с fish_http_client — speak(), is_available().

Сервер: orpheus-tts-local поверх LM Studio
  - LM Studio загружает orpheus-3b-0.1-ft-q4_k_m.gguf на порт 1234
  - orpheus-tts-local слушает на порту 5005, отдаёт WAV

Emotion tags вставляются в текст автоматически по emotion-параметру.
LLM тоже может вставлять теги прямо в текст: <laugh>, <sigh>, <gasp> и т.д.
"""

import io
import re
import threading
import queue
from pathlib import Path
from typing import Optional, Callable

from core import log
from config import _conf as _app_conf

# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

_orpheus_conf = _app_conf.get("orpheus_server", {})
ORPHEUS_URL = _orpheus_conf.get("url", "http://127.0.0.1:5005")
VOICE       = _orpheus_conf.get("voice", "tara")
TEMPERATURE = float(_orpheus_conf.get("temperature", 0.6))
TOP_P       = float(_orpheus_conf.get("top_p", 0.9))

# Эмоция → тег, который добавляется перед текстом
EMOTION_TAG: dict[str, str] = {
    "neutral":   "",
    "happy":     "",
    "pleased":   "",
    "annoyed":   "<groan>",
    "angry":     "<groan>",
    "sleepy":    "<yawn>",
    "surprised": "<gasp>",
    "deadpan":   "",
    "smug":      "",
    "smirk":     "",
    "laughing":  "<laugh>",
}

# Все поддерживаемые теги Orpheus (для передачи LLM как контекст)
SUPPORTED_TAGS = [
    "<laugh>", "<chuckle>", "<sigh>", "<cough>",
    "<sniffle>", "<groan>", "<yawn>", "<gasp>",
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _inject_emotion(text: str, emotion: str) -> str:
    """Добавляет тег эмоции перед текстом если задан."""
    tag = EMOTION_TAG.get(emotion, "")
    if tag and not text.startswith(tag):
        return f"{tag} {text}"
    return text


def _split_sentences(text: str) -> list[str]:
    """Разбивает текст на предложения."""
    parts = re.split(r'(?<=[.!?…])\s+', text.strip())
    result = []
    buf = ""
    for part in parts:
        buf = (buf + " " + part).strip() if buf else part
        if len(buf) >= 25:
            result.append(buf)
            buf = ""
    if buf:
        if result:
            result[-1] += " " + buf
        else:
            result.append(buf)
    return result or [text]


def _synthesize(text: str) -> Optional[bytes]:
    """Синтезирует одно предложение, возвращает WAV bytes."""
    try:
        import requests
        resp = requests.post(
            f"{ORPHEUS_URL}/v1/audio/speech",
            json={
                "model": "orpheus",
                "input": text,
                "voice": VOICE,
                "response_format": "wav",
                "speed": 1.0,
            },
            timeout=120,
        )
        if resp.ok and resp.content:
            return resp.content
        log.debug(f"[orpheus] ошибка синтеза: {resp.status_code} {resp.text[:100]}")
        return None
    except Exception as e:
        log.debug(f"[orpheus] ошибка синтеза: {e}")
        return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_available() -> bool:
    try:
        import requests
        resp = requests.get(f"{ORPHEUS_URL}/v1/models", timeout=5)
        return resp.status_code < 500
    except Exception as e:
        log.debug(f"[orpheus] недоступен: {e}")
        return False


def speak(text: str, emotion: str = "neutral",
          on_start: Optional[Callable] = None,
          on_done: Optional[Callable] = None) -> bool:
    """
    Синтезирует и воспроизводит речь через Orpheus TTS.
    Пайплайн: пока воспроизводится предложение N, синтезируется N+1.
    """
    try:
        import sounddevice as sd
        import soundfile as sf

        # Добавляем тег эмоции к первому предложению
        text = _inject_emotion(text, emotion)
        sentences = _split_sentences(text)
        log.debug(f"[orpheus] {len(sentences)} предложений ({emotion})")

        audio_queue: queue.Queue = queue.Queue()
        _sentinel = object()

        def synth_worker():
            for sent in sentences:
                wav_bytes = _synthesize(sent)
                if wav_bytes:
                    try:
                        audio, sr = sf.read(io.BytesIO(wav_bytes))
                        audio_queue.put((audio, sr))
                    except Exception as e:
                        log.debug(f"[orpheus] ошибка декодирования: {e}")
            audio_queue.put(_sentinel)

        threading.Thread(target=synth_worker, daemon=True).start()

        first = True
        while True:
            item = audio_queue.get()
            if item is _sentinel:
                break
            audio, sr = item
            if first:
                if on_start:
                    try:
                        on_start()
                    except Exception:
                        pass
                first = False
            sd.play(audio, sr)
            sd.wait()

        if on_done:
            try:
                on_done()
            except Exception:
                pass

        log.debug("[orpheus] воспроизведено")
        return not first

    except Exception as e:
        log.debug(f"[orpheus] ошибка: {e}")
        return False
