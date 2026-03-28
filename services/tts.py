"""
tts.py — синтез речи с поддержкой XTTS, Orpheus TTS и pyttsx3.

Приоритет:
1. XTTS v2 (если сервер доступен на порту 8080) — высокое качество, голос Ферн
2. Orpheus TTS (если сервер доступен на порту 5005)
3. pyttsx3 (Windows SAPI) — fallback без эмоций

Запускает отдельный worker-поток чтобы не блокировать UI.
"""

import queue
import threading
from typing import Callable, Optional

from core import log

# -- Конфигурация -------------------------------------------------------------

from config import _conf as _app_conf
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

# Движки
_xtts_available: bool = False
_orpheus_available: bool = False
_pyttsx3_engine = None

# ---------------------------------------------------------------------------
# XTTS
# ---------------------------------------------------------------------------

def _init_xtts() -> bool:
    global _xtts_available
    try:
        from services import tts_client
        if tts_client.is_available():
            _xtts_available = True
            log.debug("[tts] XTTS доступен")
            return True
        log.debug("[tts] XTTS недоступен")
        return False
    except Exception as e:
        log.debug(f"[tts] XTTS ошибка {e}")
        return False


def _speak_xtts(text: str, emotion: str = "neutral", on_start=None, on_done=None) -> bool:
    if not _xtts_available:
        return False
    try:
        from services import tts_client
        return tts_client.speak(text, emotion=emotion, on_start=on_start, on_done=on_done)
    except Exception as e:
        log.debug(f"[tts] XTTS ошибка синтеза {e}")
        return False


# ---------------------------------------------------------------------------
# Orpheus TTS
# ---------------------------------------------------------------------------

def _init_orpheus() -> bool:
    global _orpheus_available
    try:
        from services import orpheus_client
        if orpheus_client.is_available():
            _orpheus_available = True
            log.debug("[tts] Orpheus TTS доступен")
            return True
        log.debug("[tts] Orpheus TTS недоступен")
        return False
    except Exception as e:
        log.debug(f"[tts] Orpheus TTS ошибка {e}")
        return False


def _speak_orpheus(text: str, emotion: str = "neutral", on_start=None, on_done=None) -> bool:
    if not _orpheus_available:
        return False
    try:
        from services import orpheus_client
        return orpheus_client.speak(text, emotion=emotion, on_start=on_start, on_done=on_done)
    except Exception as e:
        log.debug(f"[tts] Orpheus ошибка синтеза {e}")
        return False


# ---------------------------------------------------------------------------
# pyttsx3 Fallback
# ---------------------------------------------------------------------------

def _ensure_pywin32_dlls() -> None:
    import os, sys
    if getattr(sys, "frozen", False):
        dll_dir = os.path.join(os.path.dirname(sys.executable), "lib", "site-packages", "pywin32_system32")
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
        _pyttsx3_engine.setProperty("voice", 0)
        _pyttsx3_engine.setProperty("rate", _RATE)
        _pyttsx3_engine.setProperty("volume", _VOLUME / 100.0)
        log.debug("[tts] pyttsx3: движок запущен")
        return True
    except Exception as e:
        log.debug(f"[tts] pyttsx3: ошибка {e}")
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
        log.debug(f"[tts] pyttsx3: ошибка синтеза {e}")
        return False


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------

def _worker():
    _init_xtts()
    if not _xtts_available:
        _init_orpheus()

    while True:
        item = _q.get()
        if item is None:
            break

        text, on_done, emotion, on_start = item

        success = False

        if _xtts_available:
            success = _speak_xtts(text, emotion, on_start=on_start, on_done=on_done)
            if success:
                continue

        if _orpheus_available:
            success = _speak_orpheus(text, emotion, on_start=on_start, on_done=on_done)
            if success:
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


def speak(text: str, on_done: Optional[Callable] = None, emotion: str = "neutral",
          on_start: Optional[Callable] = None) -> None:
    """
    Поставить текст в очередь на озвучку. Неблокирующий.

    Args:
        text: Текст для синтеза (может содержать теги <laugh>, <sigh> и т.д.)
        on_done: Callback после завершения
        emotion: Эмоция (neutral, happy, annoyed, etc.)
        on_start: Callback когда аудио начинает воспроизводиться
    """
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


def is_fish_speech_available() -> bool:
    return _orpheus_available


def get_current_tts_engine() -> str:
    if _xtts_available:
        return "XTTS v2"
    if _orpheus_available:
        return "Orpheus TTS"
    return "pyttsx3 (SAPI)"
