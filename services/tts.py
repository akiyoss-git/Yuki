"""
tts.py — синтез речи.

Приоритет:
1. TTS сервер на порту 8080 (Yuki TTS API) — качественно, с эмоциями
2. pyttsx3 (Windows SAPI) — fallback

Запускает отдельный worker-поток чтобы не блокировать UI.
"""

import queue
import threading
from typing import Callable, Optional

# -- Конфигурация -------------------------------------------------------------
from config import _conf as _app_conf
from core import log

_tts_conf = _app_conf.get("tts", {})

# SAPI Rate: -10 (медленно) до 10 (быстро), 0 = нормально
_rate_conf = float(_tts_conf.get("rate", 100))
if _rate_conf > 15:
    _RATE = int((_rate_conf - 100) / 10)
    _RATE = max(-10, min(10, _RATE))
else:
    _RATE = int(_rate_conf)

# Volume: 0-100
_vol_conf = float(_tts_conf.get("volume", 0.9))
if _vol_conf <= 1.0:
    _VOLUME = int(_vol_conf * 100)
else:
    _VOLUME = int(_vol_conf)

# -- Состояние ----------------------------------------------------------------

_q: queue.Queue = queue.Queue()
_started: bool = False
_lock = threading.Lock()

_tts_server_available: bool = False
_pyttsx3_engine = None

# ---------------------------------------------------------------------------
# TTS сервер (порт 8080)
# ---------------------------------------------------------------------------


def _init_tts_server() -> bool:
    global _tts_server_available
    try:
        from services import tts_client

        if tts_client.is_available():
            _tts_server_available = True
            log.debug("[tts] сервер доступен (порт 8080)")
            return True
        log.debug("[tts] сервер недоступен (порт 8080)")
        return False
    except Exception as e:
        log.debug(f"[tts] ошибка проверки сервера: {e}")
        return False


def _speak_server(
    text: str, emotion: str = "neutral", on_start=None, on_done=None
) -> bool:
    if not _tts_server_available:
        return False
    try:
        from services import tts_client

        return tts_client.speak(
            text, emotion=emotion, on_start=on_start, on_done=on_done
        )
    except Exception as e:
        log.debug(f"[tts] ошибка синтеза через сервер: {e}")
        return False


def _speak_server_capture(text: str, emotion: str = "neutral"):
    """Синхронно захватить audio из TTS сервера.

    Returns:
        dict с ключами 'audio', 'sample_rate', 'duration' или None если ошибка
    """
    if not _tts_server_available:
        return None
    try:
        from services import tts_client

        result = tts_client.speak(text, emotion=emotion, capture_audio=True)
        if result and isinstance(result, dict):
            log.debug(f"[tts] захвачено {len(result['audio'])} bytes")
            return result
        log.debug("[tts] ошибка захвата - пустой результат")
        return None
    except Exception as e:
        log.debug(f"[tts] ошибка захвата audio: {e}")
        return None


# ---------------------------------------------------------------------------
# pyttsx3 Fallback
# ---------------------------------------------------------------------------


def _ensure_pywin32_dlls() -> None:
    import os
    import sys

    if getattr(sys, "frozen", False):
        dll_dir = os.path.join(
            os.path.dirname(sys.executable), "lib", "site-packages", "pywin32_system32"
        )
    else:
        dll_dir = None
        for sp in sys.path:
            p = os.path.join(sp, "pywin32_system32")
            if os.path.isdir(p):
                dll_dir = p
                break
    if dll_dir and os.path.isdir(dll_dir):
        dll_dir = os.path.abspath(dll_dir)
        if dll_dir not in sys.path:
            sys.path.insert(0, dll_dir)
        try:
            os.add_dll_directory(dll_dir)
        except Exception:
            pass


def _init_pyttsx3() -> bool:
    global _pyttsx3_engine
    if _pyttsx3_engine is not None:
        return True
    _ensure_pywin32_dlls()
    try:
        import pyttsx3

        _pyttsx3_engine = pyttsx3.init()
        log.debug("[tts] pyttsx3 запущен")
        return True
    except Exception as e:
        log.debug(f"[tts] pyttsx3 ошибка: {e}")
        return False


def _speak_pyttsx3(text: str) -> bool:
    if not _pyttsx3_engine:
        if not _init_pyttsx3():
            return False
    try:
        _pyttsx3_engine.say(text)
        _pyttsx3_engine.runAndWait()
        return True
    except Exception as e:
        log.debug(f"[tts] pyttsx3 ошибка синтеза: {e}")
        return False


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------


def _worker():
    _init_tts_server()

    while True:
        item = _q.get()
        if item is None:
            break

        text, on_done, emotion, on_start = item

        if _speak_server(text, emotion, on_start=on_start, on_done=on_done):
            continue

        # pyttsx3 fallback
        if on_start:
            try:
                on_start()
            except Exception:
                pass
        _speak_pyttsx3(text)
        if on_done:
            try:
                on_done()
            except Exception:
                pass


def start() -> None:
    global _started
    with _lock:
        if _started:
            return
        _started = True
    threading.Thread(target=_worker, daemon=True).start()


def speak(
    text: str,
    on_done: Optional[Callable] = None,
    emotion: str = "neutral",
    on_start: Optional[Callable] = None,
) -> None:
    """Поставить текст в очередь на озвучку. Неблокирующий."""
    if not text:
        if on_start:
            on_start()
        if on_done:
            on_done()
        return

    while not _q.empty():
        try:
            _q.get_nowait()
        except queue.Empty:
            break

    _q.put((text, on_done, emotion, on_start))


def speak_and_capture(text: str, emotion: str = "neutral"):
    """Синхронно синтезировать речь и вернуть raw PCM audio.

    Это БЛОКИРУЮЩАЯ функция! Используется для отправки голоса в Telegram.
    Не вызывайте из UI потока.

    Args:
        text: Текст для синтеза
        emotion: Эмоция голоса

    Returns:
        dict с ключами 'audio' (bytes), 'sample_rate' (int), 'duration' (float)
        или None если ошибка (сервер недоступен, пустой текст и т.д.)
    """
    if not text:
        return None

    # Инициализировать сервер если ещё не инициализирован
    if not _tts_server_available:
        _init_tts_server()

    result = _speak_server_capture(text, emotion)
    if result is None:
        log.debug("[tts] capture_audio: сервер недоступен, нельзя вернуть audio")
    return result


def get_current_tts_engine() -> str:
    if _tts_server_available:
        return "TTS Server (port 8080)"
    return "pyttsx3 (SAPI)"
