"""
XTTS HTTP Client — клиент для XTTS TTS Server.

Использует локальный XTTS сервер (Python 3.11) для синтеза речи.

Настройка:
    XTTS_SERVER_URL = "http://localhost:8080"

Использование:
    from services.xtts_http_client import speak
    
    speak("Привет!", emotion="happy")
"""

import io
import tempfile
import os
from pathlib import Path
from typing import Optional

from core import log
from config import _conf as _app_conf

# -- Конфигурация -------------------------------------------------------------

XTTS_SERVER_URL = _app_conf.get("voice_server", {}).get("url", "http://localhost:8080").rstrip("/")
TIMEOUT = int(_app_conf.get("voice_server", {}).get("timeout", 30))

# Эмоции
EMOTIONS = [
    "neutral", "happy", "pleased", "annoyed", "angry",
    "sleepy", "surprised", "deadpan", "smug", "smirk", "laughing"
]


# ---------------------------------------------------------------------------
# XTTS HTTP Client
# ---------------------------------------------------------------------------

def _generate_speech(text: str, emotion: str = "neutral") -> Optional[bytes]:
    """
    Генерирует речь через XTTS HTTP сервер.
    
    Args:
        text: Текст для синтеза
        emotion: Эмоция
    
    Returns:
        WAV данные или None если ошибка
    """
    try:
        import requests
        
        url = f"{XTTS_SERVER_URL}/tts"
        
        payload = {
            "text": text,
            "emotion": emotion
        }
        
        log.debug(f"[xtts-http] запрос: {text[:50]!r} ({emotion})")
        
        response = requests.post(
            url,
            json=payload,
            timeout=TIMEOUT
        )
        
        if response.status_code == 200:
            log.debug(f"[xtts-http] успешно: {len(response.content)} байт")
            return response.content
        else:
            log.debug(f"[xtts-http] ошибка {response.status_code}: {response.text[:200]}")
            return None
            
    except requests.exceptions.ConnectionError:
        log.debug("[xtts-http] не подключено (сервер недоступен)")
        return None
    except requests.exceptions.Timeout:
        log.debug("[xtts-http] таймаут")
        return None
    except Exception as e:
        log.debug(f"[xtts-http] ошибка {e}")
        return None


def _play_wav(wav_data: bytes) -> None:
    """Воспроизводит WAV данные."""
    try:
        import sounddevice as sd
        import soundfile as sf
        
        audio, sample_rate = sf.read(io.BytesIO(wav_data))
        sd.play(audio, sample_rate)
        sd.wait()
        
    except ImportError:
        try:
            import playsound
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_data)
                tmp_path = tmp.name
            playsound.playsound(tmp_path)
            os.unlink(tmp_path)
        except Exception as e:
            log.debug(f"[xtts-http] ошибка воспроизведения {e}")
    except Exception as e:
        log.debug(f"[xtts-http] ошибка воспроизведения {e}")


def speak(text: str, emotion: str = "neutral", on_start=None) -> bool:
    """
    Стриминговый синтез через callback — HTTP читается в отдельном потоке,
    sounddevice воспроизводит без пауз между чанками.
    on_start вызывается когда аудио реально начинает играть (после пре-буфера).
    """
    try:
        import queue as _queue
        import threading
        import requests
        import sounddevice as sd
        import numpy as np

        log.debug(f"[xtts-http] stream запрос: {text[:50]!r} ({emotion})")

        q: _queue.Queue = _queue.Queue(maxsize=200)

        def _http_reader():
            try:
                resp = requests.post(
                    f"{XTTS_SERVER_URL}/tts/stream",
                    json={"text": text, "emotion": emotion},
                    stream=True,
                    timeout=TIMEOUT,
                )
                if resp.status_code != 200:
                    log.debug(f"[xtts-http] stream ошибка {resp.status_code}")
                    q.put(None)
                    return
                q.put(("sr", int(resp.headers.get("X-Sample-Rate", 24000))))
                for raw in resp.iter_content(chunk_size=16384):
                    if raw:
                        q.put(np.frombuffer(raw, dtype=np.float32))
            except Exception as e:
                log.debug(f"[xtts-http] reader ошибка: {e}")
            finally:
                q.put(None)

        threading.Thread(target=_http_reader, daemon=True).start()

        # Ждём sample rate из первого пакета
        first = q.get(timeout=15)
        if first is None or not isinstance(first, tuple):
            return False
        sample_rate = first[1]

        # Pre-buffer 0.8с аудио перед стартом чтобы сгладить паузы между GPU-чанками
        PRE_BUFFER = int(sample_rate * 0.8)
        buf = np.array([], dtype=np.float32)
        eof = False

        while len(buf) < PRE_BUFFER and not eof:
            try:
                item = q.get(timeout=10)
                if item is None:
                    eof = True
                else:
                    buf = np.concatenate([buf, item])
            except _queue.Empty:
                break

        if on_start:
            try:
                on_start()
            except Exception:
                pass

        done = threading.Event()

        def _callback(outdata, frames, time_info, status):
            nonlocal buf, eof

            # Дочитываем из очереди пока не хватает данных
            while len(buf) < frames and not eof:
                try:
                    item = q.get_nowait()
                    if item is None:
                        eof = True
                        break
                    buf = np.concatenate([buf, item])
                except _queue.Empty:
                    break

            if len(buf) >= frames:
                outdata[:, 0] = buf[:frames]
                buf = buf[frames:]
            else:
                outdata[:len(buf), 0] = buf
                outdata[len(buf):, 0] = 0.0
                buf = np.array([], dtype=np.float32)
                if eof:
                    raise sd.CallbackStop()

        with sd.OutputStream(
            samplerate=sample_rate, channels=1, dtype="float32",
            blocksize=2048, latency="high",
            callback=_callback, finished_callback=done.set,
        ):
            done.wait()

        log.debug("[xtts-http] stream воспроизведено")
        return True

    except Exception as e:
        log.debug(f"[xtts-http] stream ошибка: {e}")
        wav_data = _generate_speech(text, emotion)
        if wav_data:
            _play_wav(wav_data)
            return True
        return False


def generate(text: str, emotion: str = "neutral",
             output_path: str = None) -> Optional[str]:
    """
    Генерирует речь и сохраняет в файл.
    
    Args:
        text: Текст
        emotion: Эмоция
        output_path: Путь для сохранения
    
    Returns:
        Путь к файлу или None
    """
    wav_data = _generate_speech(text, emotion)
    
    if wav_data and output_path:
        try:
            with open(output_path, "wb") as f:
                f.write(wav_data)
            log.debug(f"[xtts-http] сохранено: {output_path}")
            return output_path
        except Exception as e:
            log.debug(f"[xtts-http] ошибка сохранения {e}")
            return None
    
    return None


def is_available() -> bool:
    """Проверяет доступен ли XTTS сервер."""
    try:
        import requests
        
        response = requests.get(
            f"{XTTS_SERVER_URL}/health",
            timeout=2
        )
        
        if response.status_code == 200:
            data = response.json()
            log.debug(f"[xtts-http] сервер доступен: {data}")
            return True
        else:
            return False
            
    except:
        return False


def get_speakers() -> list:
    """Возвращает список доступных голосов."""
    try:
        import requests
        
        response = requests.get(
            f"{XTTS_SERVER_URL}/speakers",
            timeout=2
        )
        
        if response.status_code == 200:
            return list(response.json().keys())
        else:
            return []
            
    except:
        return []


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("🎤 XTTS HTTP Client Test\n")
    
    if not is_available():
        print("❌ XTTS сервер недоступен")
        print(f"   URL: {XTTS_SERVER_URL}")
        print("\nЗапусти сервер:")
        print("  py -3.11 -m venv venv-xtts")
        print("  venv-xtts\\Scripts\\activate")
        print("  pip install TTS>=0.21.0 flask flask-cors")
        print("  python xtts_server.py")
    else:
        print("✅ XTTS сервер доступен\n")
        
        speakers = get_speakers()
        print(f"🎤 Доступные голоса: {', '.join(speakers)}\n")
        
        print("📝 Тест: 'Привет! Я Юки.'")
        if speak("Привет! Я Юки.", emotion="neutral"):
            print("✅ Успешно")
        else:
            print("❌ Ошибка")
