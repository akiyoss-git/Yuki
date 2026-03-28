"""
Fish Speech TTS — синтез речи через Fish-Speech API.

Использует локальный Fish-Speech сервер (Docker) для качественного TTS.

Настройка:
    Открой config.py и укажи:
    [fish_speech]
    api_url = "http://localhost:7680/v1/tts"
    speaker = "female"  # или male, child, etc.

Использование:
    from services.fish_speech_tts import speak
    
    speak("Привет!", emotion="happy")
"""

import io
import tempfile
import os
from pathlib import Path
from typing import Optional

from core import log

# -- Конфигурация -------------------------------------------------------------

FISH_SPEECH_URL = "http://localhost:7680/v1/tts"
FISH_SPEECH_SPEAKER = "female"
FISH_SPEECH_LANGUAGE = "ru"

# Эмоции → параметры (pitch, speed, etc.)
EMOTION_PARAMS = {
    "neutral": {"pitch": 0, "speed": 1.0},
    "happy": {"pitch": 5, "speed": 1.2},
    "pleased": {"pitch": 3, "speed": 1.1},
    "annoyed": {"pitch": -10, "speed": 0.9},
    "angry": {"pitch": -15, "speed": 1.3},
    "sleepy": {"pitch": -5, "speed": 0.7},
    "surprised": {"pitch": 10, "speed": 1.4},
    "deadpan": {"pitch": 0, "speed": 0.9},
}


# ---------------------------------------------------------------------------
# Fish Speech TTS
# ---------------------------------------------------------------------------

def _generate_speech(text: str, emotion: str = "neutral") -> Optional[bytes]:
    """
    Генерирует речь через Fish-Speech API.
    
    Args:
        text: Текст для синтеза
        emotion: Эмоция (neutral, happy, annoyed, etc.)
    
    Returns:
        WAV данные или None если ошибка
    """
    import requests
    
    # Параметры эмоции
    params = EMOTION_PARAMS.get(emotion, EMOTION_PARAMS["neutral"])
    
    # Запрос к API
    payload = {
        "text": text,
        "speaker": FISH_SPEECH_SPEAKER,
        "language": FISH_SPEECH_LANGUAGE,
        "pitch": params.get("pitch", 0),
        "speed": params.get("speed", 1.0),
    }
    
    try:
        log.debug(f"[fish-speech] запрос: {text[:50]!r} ({emotion})")
        
        response = requests.post(
            FISH_SPEECH_URL,
            json=payload,
            timeout=30
        )
        
        if response.status_code == 200:
            log.debug(f"[fish-speech] успешно: {len(response.content)} байт")
            return response.content
        else:
            log.debug(f"[fish-speech] ошибка {response.status_code}: {response.text}")
            return None
            
    except requests.exceptions.ConnectionError:
        log.debug("[fish-speech] не подключено (сервер недоступен)")
        return None
    except Exception as e:
        log.debug(f"[fish-speech] ошибка {e}")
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


def generate(text: str, emotion: str = "neutral", 
             output_path: str = None) -> Optional[str]:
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
    import requests
    
    try:
        # Пробуем health check или простой запрос
        response = requests.get(
            "http://localhost:7680/health",
            timeout=2
        )
        return response.status_code == 200
    except:
        # Если нет health endpoint, пробуем синтез
        result = _generate_speech("тест")
        return result is not None


# ---------------------------------------------------------------------------
# Mod setup
# ---------------------------------------------------------------------------

def setup(api):
    """Инициализация мода."""
    
    # Проверяем доступность
    if not is_available():
        log.debug("[fish-speech] сервер недоступен — мод отключен")
        
        @api.on("startup")
        def on_startup_error():
            api.show_phrase("Fish-Speech не подключен.", "deadpan")
        return
    
    log.debug("[fish-speech] мод загружен")
    
    @api.on("startup")
    def on_startup():
        api.show_phrase("Fish-Speech готов.", "neutral")
    
    # Регистрируем действие для использования в других модах
    @api.register_action("fish_speech_speak")
    def fish_speech_speak(text: str, emotion: str = "neutral"):
        """
        Синтез речи через Fish-Speech.
        
        Вызов: api.call_action("fish_speech_speak", "Текст", "happy")
        """
        return speak(text, emotion)
