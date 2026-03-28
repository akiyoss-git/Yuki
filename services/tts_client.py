"""
TTS Client — синтез речи через локальный TTS сервер (порт 8080).

Работает с любым сервером, реализующим Yuki TTS API (см. TTS_API.md).
"""

import io
import threading
import queue
from typing import Optional, Callable

from core import log
from config import _conf as _app_conf

# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

_xtts_conf = _app_conf.get("xtts_server", {})
XTTS_URL = _xtts_conf.get("url", "http://127.0.0.1:8080")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_available() -> bool:
    try:
        import requests
        resp = requests.get(f"{XTTS_URL}/health", timeout=3)
        return resp.ok and resp.json().get("status") == "ok"
    except Exception as e:
        log.debug(f"[xtts] недоступен: {e}")
        return False


def _synthesize(text: str, emotion: str = "neutral") -> Optional[bytes]:
    try:
        import requests
        resp = requests.post(
            f"{XTTS_URL}/tts",
            json={"text": text, "emotion": emotion},
            timeout=60,
        )
        if resp.ok and resp.content:
            return resp.content
        log.debug(f"[xtts] ошибка синтеза: {resp.status_code} {resp.text[:100]}")
        return None
    except Exception as e:
        log.debug(f"[xtts] ошибка синтеза: {e}")
        return None


def speak(text: str, emotion: str = "neutral",
          on_start: Optional[Callable] = None,
          on_done: Optional[Callable] = None) -> bool:
    try:
        import sounddevice as sd
        import soundfile as sf

        wav_bytes = _synthesize(text, emotion)
        if not wav_bytes:
            return False

        audio, sr = sf.read(io.BytesIO(wav_bytes))

        if on_start:
            try:
                on_start()
            except Exception:
                pass

        sd.play(audio, sr)
        sd.wait()

        if on_done:
            try:
                on_done()
            except Exception:
                pass

        log.debug("[xtts] воспроизведено")
        return True

    except Exception as e:
        log.debug(f"[xtts] ошибка: {e}")
        return False
