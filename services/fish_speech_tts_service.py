"""
Fish Speech TTS Service — сервис для Fish-Speech TTS.

Использует локальный Fish-Speech сервер (Docker) для качественного TTS.

Использование:
    from services.fish_speech_tts_service import speak
    
    speak("Привет!", emotion="happy")
"""

import io
import tempfile
import os
from pathlib import Path
from typing import Optional, Dict, Any

from core import log

# -- Конфигурация -------------------------------------------------------------

FISH_SPEECH_URL = "http://localhost:7680/v1/tts"
FISH_SPEECH_SPEAKER = "female"  # female, male, child, etc.
FISH_SPEECH_LANGUAGE = "ru"

# Эмоции → параметры API
EMOTION_PARAMS: Dict[str, Dict[str, Any]] = {
    "neutral": {"pitch": 0, "speed": 1.0, "volume": 1.0},
    "happy": {"pitch": 5, "speed": 1.2, "volume": 1.1},
    "pleased": {"pitch": 3, "speed": 1.1, "volume": 1.0},
    "annoyed": {"pitch": -10, "speed": 0.9, "volume": 1.0},
    "angry": {"pitch": -15, "speed": 1.3, "volume": 1.2},
    "sleepy": {"pitch": -5, "speed": 0.7, "volume": 0.8},
    "surprised": {"pitch": 10, "speed": 1.4, "volume": 1.1},
    "deadpan": {"pitch": 0, "speed": 0.9, "volume": 0.9},
    "smug": {"pitch": 5, "speed": 1.0, "volume": 1.0},
    "smirk": {"pitch": 3, "speed": 1.0, "volume": 1.0},
    "laughing": {"pitch": 8, "speed": 1.3, "volume": 1.2},
}


# ---------------------------------------------------------------------------
# Fish Speech API
# ---------------------------------------------------------------------------

def _generate_speech(
    text: str,
    emotion: str = "neutral",
    reference_audio: str = None
) -> Optional[bytes]:
    """
    Генерирует речь через Fish-Speech API.
    
    Args:
        text: Текст для синтеза
        emotion: Эмоция
        reference_audio: Путь к референсному аудио (опционально)
    
    Returns:
        WAV данные или None если ошибка
    """
    try:
        import requests
    except ImportError:
        log.debug("[fish-speech] requests не установлен")
        return None
    
    # Параметры эмоции
    params = EMOTION_PARAMS.get(emotion, EMOTION_PARAMS["neutral"])
    
    # Формируем запрос
    payload = {
        "text": text,
        "speaker": FISH_SPEECH_SPEAKER,
        "language": FISH_SPEECH_LANGUAGE,
    }
    
    # Добавляем параметры эмоции если API поддерживает
    if "pitch" in params:
        payload["pitch"] = params["pitch"]
    if "speed" in params:
        payload["speed"] = params["speed"]
    if "volume" in params:
        payload["volume"] = params["volume"]
    
    # Референсное аудио если есть
    if reference_audio and Path(reference_audio).exists():
        try:
            with open(reference_audio, "rb") as f:
                files = {"reference_audio": f}
                response = requests.post(
                    FISH_SPEECH_URL,
                    data=payload,
                    files=files,
                    timeout=30
                )
        except Exception as e:
            log.debug(f"[fish-speech] ошибка отправки аудио {e}")
            return None
    else:
        # Без референсного аудио
        try:
            response = requests.post(
                FISH_SPEECH_URL,
                json=payload,
                timeout=30
            )
        except Exception as e:
            log.debug(f"[fish-speech] ошибка запроса {e}")
            return None
    
    # Проверяем ответ
    if response.status_code == 200:
        log.debug(f"[fish-speech] успешно: {len(response.content)} байт")
        return response.content
    else:
        log.debug(f"[fish-speech] ошибка {response.status_code}: {response.text[:200]}")
        return None


def _play_wav(wav_data: bytes) -> None:
    """Воспроизводит WAV данные."""
    try:
        import sounddevice as sd
        import soundfile as sf
        
        # Читаем WAV из памяти
        audio, sample_rate = sf.read(io.BytesIO(wav_data))
        sd.play(audio, sample_rate)
        sd.wait()
        
    except ImportError:
        # Fallback: сохраняем во временный файл
        try:
            import playsound
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp.write(wav_data)
                tmp_path = tmp.name
            playsound.playsound(tmp_path)
            os.unlink(tmp_path)
        except Exception as e:
            log.debug(f"[fish-speech] ошибка воспроизведения {e}")
    except Exception as e:
        log.debug(f"[fish-speech] ошибка воспроизведения {e}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def speak(text: str, emotion: str = "neutral") -> bool:
    """
    Генерирует и воспроизводит речь через Fish-Speech.
    
    Args:
        text: Текст для синтеза
        emotion: Эмоция (neutral, happy, annoyed, etc.)
    
    Returns:
        True если успешно
    """
    wav_data = _generate_speech(text, emotion)
    
    if wav_data:
        _play_wav(wav_data)
        return True
    else:
        log.debug("[fish-speech] синтез не удался")
        return False


def generate(
    text: str,
    emotion: str = "neutral",
    output_path: str = None
) -> Optional[str]:
    """
    Генерирует речь и сохраняет в файл.
    
    Args:
        text: Текст для синтеза
        emotion: Эмоция
        output_path: Путь для сохранения
    
    Returns:
        Путь к WAV файлу или None если ошибка
    """
    wav_data = _generate_speech(text, emotion)
    
    if wav_data and output_path:
        try:
            with open(output_path, "wb") as f:
                f.write(wav_data)
            log.debug(f"[fish-speech] сохранено: {output_path}")
            return output_path
        except Exception as e:
            log.debug(f"[fish-speech] ошибка сохранения {e}")
            return None
    
    return None


def is_available() -> bool:
    """Проверяет доступен ли Fish-Speech сервер."""
    try:
        import requests
        
        # Пробуем health check
        try:
            response = requests.get(
                "http://localhost:7680/health",
                timeout=2
            )
            return response.status_code == 200
        except:
            pass
        
        # Если нет health endpoint, пробуем простой синтез
        result = _generate_speech("тест")
        return result is not None
        
    except ImportError:
        log.debug("[fish-speech] requests не установлен")
        return False


def get_speakers() -> list:
    """
    Возвращает список доступных спикеров.
    
    Returns:
        Список спикеров или пустой список если ошибка
    """
    try:
        import requests
        
        response = requests.get(
            "http://localhost:7680/v1/speakers",
            timeout=2
        )
        
        if response.status_code == 200:
            return response.json().get("speakers", [])
        else:
            return []
            
    except:
        return []


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("🎤 Fish Speech TTS Test\n")
    
    if not is_available():
        print("❌ Fish-Speech сервер недоступен")
        print("   Проверь что Docker контейнер запущен")
        print("   curl http://localhost:7680/health")
    else:
        print("✅ Fish-Speech доступен\n")
        
        # Тест
        print("📝 Тест: 'Привет! Я Юки.'")
        if speak("Привет! Я Юки.", emotion="neutral"):
            print("✅ Успешно")
        else:
            print("❌ Ошибка")
