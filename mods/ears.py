"""
ears.py — PTT (push-to-talk) голосовой ввод + Gemini STT.

Удерживай Ctrl+Space — запись.
Отпусти — Юки распознаёт и отвечает.
"""

import queue
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

from core import log
from services import stt

_INPUT_DEVICE   = "NVIDIA Broadcast"   # None = системный
_PTT_KEY        = "ctrl+space"

_SAMPLE_RATE    = 16000
_CHUNK_SEC      = 0.08

_MIN_AUDIO_RMS  = 0.003
_MIN_SPEECH_SEC = 0.5

_stop_event      = threading.Event()
_recording_event = threading.Event()
_running         = False
_lock            = threading.Lock()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find_device():
    if not _INPUT_DEVICE:
        info = sd.query_devices(kind="input")
        return None, int(info["default_samplerate"])
    for i, d in enumerate(sd.query_devices()):
        if _INPUT_DEVICE in d["name"] and d["max_input_channels"] > 0:
            if sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI":
                return i, int(d["default_samplerate"])
    log.debug(f"[ears] устройство '{_INPUT_DEVICE}' не найдено, использую системное")
    info = sd.query_devices(kind="input")
    return None, int(info["default_samplerate"])


def _save_wav(frames: list, rate: int) -> str:
    tmp = tempfile.mktemp(suffix=".wav")
    audio = np.concatenate(frames).astype(np.int16)
    with wave.open(tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(audio.tobytes())
    return tmp


def _audio_rms(frames: list) -> float:
    audio = np.concatenate(frames).astype(np.float32) / 32767.0
    return float(np.sqrt(np.mean(audio ** 2)))


_STT_HALLUCINATIONS = {
    "привет", "привет как дела", "здравствуйте",
    "добрый день", "добрый вечер", "доброе утро",
    "подписывайтесь на канал", "спасибо за просмотр",
    "спасибо", "пока", "до свидания",
}


def _is_hallucination(text: str, audio_sec: float) -> bool:
    if audio_sec >= _MIN_SPEECH_SEC:
        return False
    return text.lower().strip().rstrip(".,!?") in _STT_HALLUCINATIONS


# ---------------------------------------------------------------------------
# STT dispatch
# ---------------------------------------------------------------------------

def _send_to_stt(frames: list, dev_rate: int, api) -> None:
    if not frames:
        return
    rms = _audio_rms(frames)
    if rms < _MIN_AUDIO_RMS:
        log.debug(f"[ears] слишком тихо (rms={rms:.4f}) — пропускаем")
        return

    audio_sec = len(frames) * _CHUNK_SEC
    path = None
    try:
        path = _save_wav(frames, dev_rate)
        text = stt.transcribe_file(path)
        if not text:
            log.debug("[ears] STT пустой результат")
            return
        if _is_hallucination(text, audio_sec):
            log.debug(f"[ears] галлюцинация отфильтрована: {text!r}")
            return
        log.debug(f"[ears] распознано: {text!r}")
        api.send_message(text)
    except Exception as e:
        log.debug(f"[ears] ошибка STT: {e}")
    finally:
        if path:
            Path(path).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def _listen_loop(api):
    global _running

    device, dev_rate = _find_device()
    log.debug(f"[ears] PTT, устройство idx={device}, {dev_rate}Hz, hotkey={_PTT_KEY}")

    blocksize = int(dev_rate * _CHUNK_SEC)
    audio_q: queue.Queue = queue.Queue(maxsize=1000)

    def callback(indata, frames_count, time_info, status):
        if _stop_event.is_set():
            raise sd.CallbackStop()
        chunk_i16 = (indata[:, 0] * 32767).astype(np.int16)
        try:
            audio_q.put_nowait(chunk_i16)
        except queue.Full:
            pass

    def worker():
        wav_buf = []
        was_recording = False

        while not _stop_event.is_set():
            is_ptt = _recording_event.is_set()

            if is_ptt:
                try:
                    chunk = audio_q.get(timeout=0.05)
                    wav_buf.append(chunk)
                    was_recording = True
                except queue.Empty:
                    pass
            else:
                if was_recording and wav_buf:
                    buf_copy, wav_buf = wav_buf[:], []
                    was_recording = False
                    threading.Thread(
                        target=_send_to_stt,
                        args=(buf_copy, dev_rate, api),
                        daemon=True,
                    ).start()
                else:
                    was_recording = False
                    # Дренируем очередь пока не пишем
                    while not audio_q.empty():
                        try:
                            audio_q.get_nowait()
                        except queue.Empty:
                            break
                    time.sleep(0.02)

    threading.Thread(target=worker, daemon=True).start()

    _register_ptt(api)

    def _try_open(dev, rate):
        bs = int(rate * _CHUNK_SEC)
        stream = sd.InputStream(
            device=dev,
            samplerate=rate,
            channels=1,
            dtype="float32",
            blocksize=bs,
            callback=callback,
        )
        stream.start()
        return stream

    # Пробуем найденное устройство, при ошибке — системный микрофон
    stream = None
    try:
        stream = _try_open(device, dev_rate)
    except Exception as e:
        if device is not None:
            log.debug(f"[ears] устройство idx={device} недоступно ({e}), fallback на системное")
            try:
                info = sd.query_devices(kind="input")
                device, dev_rate = None, int(info["default_samplerate"])
                stream = _try_open(device, dev_rate)
            except Exception as e2:
                log.debug(f"[ears] ошибка потока: {e2}")
        else:
            log.debug(f"[ears] ошибка потока: {e}")

    if stream is None:
        with _lock:
            _running = False
        return

    try:
        log.debug("[ears] PTT готов — удерживай Ctrl+Space")
        _stop_event.wait()
    finally:
        stream.stop()
        stream.close()

    log.debug("[ears] остановлен")
    with _lock:
        _running = False


# ---------------------------------------------------------------------------
# PTT hotkey
# ---------------------------------------------------------------------------

def _register_ptt(api) -> None:
    try:
        import keyboard

        def on_press(e):
            if keyboard.is_pressed("ctrl") and not _recording_event.is_set():
                _recording_event.set()
                api.set_recording(True)
                log.debug("[ears] PTT нажат — запись")

        def on_release(e):
            if _recording_event.is_set():
                _recording_event.clear()
                api.set_recording(False)
                log.debug("[ears] PTT отпущен")

        keyboard.on_press_key("space", on_press, suppress=False)
        keyboard.on_release_key("space", on_release, suppress=False)
        log.debug(f"[ears] PTT хоткей: {_PTT_KEY}")
    except Exception as e:
        log.debug(f"[ears] не удалось зарегистрировать PTT: {e}")


# ---------------------------------------------------------------------------
# Start / stop
# ---------------------------------------------------------------------------

def _start(api):
    global _running
    with _lock:
        if _running:
            return
        _running = True
    _stop_event.clear()
    _recording_event.clear()
    threading.Thread(target=_listen_loop, args=(api,), daemon=True).start()
    log.debug("[ears] запуск PTT")


def _stop():
    with _lock:
        if not _running:
            return
    _stop_event.set()
    _recording_event.clear()
    log.debug("[ears] остановка")


def setup(api):
    # В headless-режиме (backend.py) PTT работает на стороне frontend'а
    from config import EARS_HEADLESS

    if not EARS_HEADLESS:
        @api.on("startup")
        def on_startup():
            _start(api)

    @api.on("right_click_menu")
    def on_menu(menu):
        if EARS_HEADLESS:
            menu.add_command(label="🎙 PTT (на фронтенде)", command=lambda: None)
        else:
            label = "🎙 Выключить PTT" if _running else f"🎤 Включить PTT ({_PTT_KEY})"
            command = _stop if _running else lambda: _start(api)
            menu.add_command(label=label, command=command)
