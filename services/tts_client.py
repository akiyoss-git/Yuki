"""
TTS Client — синтез речи через локальный TTS сервер (порт 8080).

Работает с любым сервером, реализующим Yuki TTS API (см. TTS_API.md).
Использует /tts/stream для минимальной задержки: аудио играет пока XTTS генерирует.

Если XTTS недоступен (circuit breaker открыт или запрос упал) — автоматический
fallback на pyttsx3 (системный TTS, Windows SAPI). Аудио играет локально
на backend-машине; пузырь с текстом на frontend показывается в любом случае.
"""

import threading
import time
from typing import Callable, Optional

import numpy as np

from config import _conf as _app_conf
from core import log

# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

_xtts_conf = _app_conf.get("xtts_server", {})
XTTS_URL = _xtts_conf.get("url", "http://127.0.0.1:8080")

# Сколько секунд аудио буферируем перед началом воспроизведения
# (чтобы не было заиканий при медленной генерации)
_PREBUFFER_SEC = 0.8  # увеличено с 0.4 для стабильности


# ---------------------------------------------------------------------------
# Circuit Breaker — защита от каскадных сбоев при недоступности TTS
# ---------------------------------------------------------------------------

class _TTSCircuitBreaker:
    """After *threshold* consecutive failures, opens for *recovery_sec* seconds.

    While open, callers should skip the HTTP call and fire on_done() immediately
    so that logic (bubbles, emotion resets) never hangs.
    """

    def __init__(self, threshold: int = 3, recovery_sec: float = 30.0) -> None:
        self._failures = 0
        self._threshold = threshold
        self._recovery_sec = recovery_sec
        self._open_until: float = 0.0
        self._lock = threading.Lock()

    def is_open(self) -> bool:
        with self._lock:
            if self._failures < self._threshold:
                return False
            if time.monotonic() >= self._open_until:
                # Recovery period elapsed — allow one probe request
                self._failures = 0
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._open_until = time.monotonic() + self._recovery_sec
                log.warning(
                    f"[xtts] circuit breaker OPEN after {self._failures} failures, "
                    f"retry in {self._recovery_sec}s"
                )


_cb = _TTSCircuitBreaker()


def get_circuit_breaker() -> _TTSCircuitBreaker:
    """Return the module-level circuit breaker instance (for tests)."""
    return _cb


# ---------------------------------------------------------------------------
# pyttsx3 fallback
# ---------------------------------------------------------------------------

def _speak_pyttsx3(text: str, on_done: Optional[Callable] = None, on_word=None) -> None:
    """Синтез через pyttsx3 (Windows SAPI / espeak). Блокирующий, запускать в thread.

    Вызывает on_done() по завершению — независимо от успеха/ошибки.
    """
    try:
        import pyttsx3  # type: ignore
        engine = pyttsx3.init()
        token = None
        if on_word:
            token = engine.connect("started-word", lambda **kw: on_word())
        try:
            engine.say(text)
            engine.runAndWait()
        finally:
            if token is not None:
                engine.disconnect(token)
        engine.stop()
        log.debug("[pyttsx3] воспроизведено")
    except ImportError:
        log.warning("[pyttsx3] не установлен — pip install pyttsx3")
    except Exception as e:
        log.warning(f"[pyttsx3] ошибка: {e}")
    finally:
        if on_done:
            try:
                on_done()
            except Exception:
                pass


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


def speak(
    text: str,
    emotion: str = "neutral",
    on_start: Optional[Callable] = None,
    on_done: Optional[Callable] = None,
) -> bool:
    """Стриминговое воспроизведение: аудио начинает играть до конца генерации.

    При недоступности XTTS автоматически переходит на pyttsx3 fallback.
    """
    if _cb.is_open():
        log.warning("[xtts] circuit breaker активен — speak() fallback на pyttsx3")
        if on_start:
            try:
                on_start()
            except Exception:
                pass
        threading.Thread(target=_speak_pyttsx3, args=(text, on_done), daemon=True).start()
        return True

    try:
        import requests
        import sounddevice as sd

        resp = requests.post(
            f"{XTTS_URL}/tts/stream",
            json={"text": text, "emotion": emotion},
            stream=True,
            timeout=60,
        )
        if not resp.ok:
            log.debug(f"[xtts] stream ошибка: {resp.status_code} {resp.text[:100]}")
            return False

        sample_rate = int(resp.headers.get("X-Sample-Rate", 24000))
        prebuffer_samples = int(_PREBUFFER_SEC * sample_rate)

        # Буфер и синхронизация
        buf = np.array([], dtype=np.float32)
        buf_lock = threading.Lock()
        http_done = threading.Event()
        playback_done = threading.Event()
        started = False

        def _fetch():
            nonlocal buf
            try:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        samples = np.frombuffer(chunk, dtype=np.float32)
                        with buf_lock:
                            buf = np.concatenate((buf, samples))
            except Exception as e:
                log.debug(f"[xtts] ошибка чтения потока: {e}")
            finally:
                http_done.set()

        fetch_thread = threading.Thread(target=_fetch, daemon=True)
        fetch_thread.start()

        # Ждём пока наберётся prebuffer или HTTP закончится
        while not http_done.is_set():
            with buf_lock:
                ready = len(buf) >= prebuffer_samples
            if ready:
                break
            time.sleep(0.02)

        with buf_lock:
            if len(buf) == 0:
                log.debug("[xtts] пустой стрим")
                return False

        # on_start — вызываем перед началом воспроизведения
        if on_start:
            try:
                on_start()
            except Exception:
                pass

        def _audio_callback(outdata, frames, time_info, status):
            nonlocal buf
            with buf_lock:
                available = len(buf)
                if available >= frames:
                    outdata[:, 0] = buf[:frames]
                    buf = buf[frames:]
                elif available > 0:
                    outdata[:available, 0] = buf
                    outdata[available:, 0] = 0.0
                    buf = np.array([], dtype=np.float32)
                    if http_done.is_set():
                        raise sd.CallbackStop()
                else:
                    outdata[:, 0] = 0.0
                    if http_done.is_set():
                        raise sd.CallbackStop()

        with sd.OutputStream(
            samplerate=sample_rate,
            channels=1,
            dtype="float32",
            callback=_audio_callback,
            finished_callback=playback_done.set,
        ):
            playback_done.wait(timeout=120)

        fetch_thread.join(timeout=5)

        if on_done:
            try:
                on_done()
            except Exception:
                pass

        log.debug("[xtts] воспроизведено")
        return True

    except Exception as e:
        _cb.record_failure()
        log.warning(f"[xtts] speak() ошибка — fallback на pyttsx3: {e}")
        if on_start:
            try:
                on_start()
            except Exception:
                pass
        threading.Thread(target=_speak_pyttsx3, args=(text, on_done), daemon=True).start()
        return False


def speak_stream_ws(
    text: str,
    emotion: str = "neutral",
    on_chunk: Optional[Callable[[bytes], None]] = None,
    on_done: Optional[Callable[[], None]] = None,
    on_word=None,
    on_cues=None,
) -> bool:
    """
    Стримит TTS как float32 PCM chunks через callback.

    on_chunk(bytes) вызывается для каждого чанка данных из HTTP-стрима.
    on_done() вызывается по завершению (или ошибке).
    Запускается в отдельном daemon thread — не блокирует event loop.
    """
    def fallback():
        if on_word and on_chunk:
            try:
                from services.sapi_pcm import synthesize
                cues = []
                samples = synthesize(text, russian=True, cues=cues if on_cues else None)
            except Exception as exc:
                log.debug(f"[tts] Локальный PCM недоступен: {type(exc).__name__}")
            else:
                try:
                    # AudioPlayer применяет усиление x5 к тихому сигналу XTTS.
                    if cues:
                        on_cues(cues)
                    on_chunk((samples * .2).tobytes())
                finally:
                    if on_done:
                        on_done()
                return
        if on_word:
            _speak_pyttsx3(text, on_done, on_word)
        else:
            _speak_pyttsx3(text, on_done)

    def _run():
        # Circuit breaker open → pyttsx3 fallback без HTTP запроса
        if _cb.is_open():
            log.warning("[xtts] circuit breaker активен — fallback на pyttsx3")
            fallback()
            return

        success = False
        try:
            import requests

            resp = requests.post(
                f"{XTTS_URL}/tts/stream",
                json={"text": text, "emotion": emotion},
                stream=True,
                timeout=60,
            )
            if not resp.ok:
                _cb.record_failure()
                log.warning(f"[xtts] speak_stream_ws ошибка: {resp.status_code} {resp.text[:100]}")
            else:
                chunk_count = 0
                total_bytes = 0
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        chunk_count += 1
                        total_bytes += len(chunk)
                        if on_chunk:
                            try:
                                on_chunk(chunk)
                            except Exception as e:
                                log.debug(f"[xtts] on_chunk error: {e}")
                log.debug(f"[xtts] stream done: {chunk_count} chunks, {total_bytes} bytes")
                if total_bytes:
                    _cb.record_success()
                    success = True
                else:
                    _cb.record_failure()

        except Exception as e:
            _cb.record_failure()
            log.warning(f"[xtts] speak_stream_ws ошибка стрима: {e}")

        if success:
            if on_done:
                try:
                    on_done()
                except Exception as e:
                    log.debug(f"[xtts] on_done error: {e}")
        else:
            # XTTS упал — воспроизводим через pyttsx3
            log.debug("[xtts] fallback to pyttsx3")
            fallback()

    threading.Thread(target=_run, daemon=True).start()
    return True
