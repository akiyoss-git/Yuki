"""
XTTS Voice Manager — управление голосами XTTS v2 для Юки.

Загружает семплы голосов из mods/voices/ и генерирует речь с эмоциями.

Использование:
    from services.xtts_voice import XTTSVoiceManager
    
    manager = XTTSVoiceManager()
    if manager.is_available():
        manager.speak("Привет", emotion="happy")
    else:
        # Fallback на pyttsx3
        ...
"""

import os
import tempfile
from pathlib import Path
from typing import Dict, Optional
from datetime import datetime

from core import log

# Путь к семплам
VOICES_DIR = Path(__file__).parent.parent / "mods" / "voices"

# Эмоции и соответствующие файлы
EMOTION_FILES = {
    "neutral": "neutral.wav",
    "happy": "happy.wav",
    "pleased": "pleased.wav",
    "annoyed": "annoyed.wav",
    "angry": "angry.wav",
    "sleepy": "sleepy.wav",
    "surprised": "surprised.wav",
    "deadpan": "neutral.wav",  # Fallback
    "smug": "neutral.wav",     # Fallback
    "smirk": "neutral.wav",    # Fallback
    "laughing": "happy.wav",   # Fallback
}


class XTTSVoiceManager:
    """
    Менеджер голосов XTTS v2.
    
    Атрибуты:
        model: XTTS модель (загружается при первом использовании)
        voices: Словарь {emotion: wav_file}
    """
    
    def __init__(self):
        self._model = None
        self._voices = {}
        self._available = False
        self._scan_voices()
    
    def _scan_voices(self) -> None:
        """Сканирует папку voices/ на наличие WAV файлов."""
        if not VOICES_DIR.exists():
            log.debug("[xtts] папка voices/ не найдена")
            return
        
        for emotion, filename in EMOTION_FILES.items():
            wav_file = VOICES_DIR / filename
            if wav_file.exists():
                self._voices[emotion] = wav_file
                log.debug(f"[xtts] найден голос {emotion}: {filename}")
        
        if self._voices:
            self._available = True
            log.debug(f"[xtts] доступно {len(self._voices)} голосов")
        else:
            log.debug("[xtts] нет доступных голосов")
    
    def _load_model(self) -> bool:
        """Загружает XTTS модель."""
        if self._model is not None:
            return True
        
        try:
            from TTS.api import TTS
            log.debug("[xtts] загрузка модели...")
            self._model = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
            log.debug("[xtts] модель загружена")
            return True
        except ImportError:
            log.debug("[xtts] TTS не установлен: pip install TTS>=0.21.0")
            return False
        except Exception as e:
            log.debug(f"[xtts] ошибка загрузки: {e}")
            return False
    
    def is_available(self) -> bool:
        """Проверяет доступен ли XTTS."""
        return self._available and self._load_model()
    
    def get_voices(self) -> list:
        """Возвращает список доступных эмоций."""
        return list(self._voices.keys())
    
    def speak(self, text: str, emotion: str = "neutral") -> bool:
        """
        Генерирует и воспроизводит речь.
        
        Args:
            text: Текст для синтеза
            emotion: Эмоция (neutral, happy, annoyed, etc.)
        
        Returns:
            True если успешно
        """
        if not self.is_available():
            return False
        
        # Выбираем файл голоса
        voice_file = self._voices.get(emotion, self._voices.get("neutral"))
        if not voice_file:
            log.debug(f"[xtts] нет голоса для эмоции {emotion}")
            return False
        
        try:
            # Генерируем речь во временный файл
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = tmp.name
            
            log.debug(f"[xtts] генерация: {text[:50]!r} ({emotion})")
            
            self._model.tts_to_file(
                text=text,
                speaker_wav=str(voice_file),
                language="ru",
                file_path=tmp_path
            )
            
            # Воспроизводим
            self._play_file(tmp_path)
            
            # Cleanup
            os.unlink(tmp_path)
            
            return True
            
        except Exception as e:
            log.debug(f"[xtts] ошибка синтеза: {e}")
            return False
    
    def _play_file(self, wav_path: str) -> None:
        """Воспроизводит WAV файл."""
        try:
            import sounddevice as sd
            import soundfile as sf
            
            audio, sample_rate = sf.read(wav_path)
            sd.play(audio, sample_rate)
            sd.wait()
            
        except ImportError:
            # Fallback: playsound
            try:
                import playsound
                playsound.playsound(wav_path)
            except Exception as e:
                log.debug(f"[xtts] ошибка воспроизведения: {e}")
        except Exception as e:
            log.debug(f"[xtts] ошибка воспроизведения: {e}")
    
    def generate(self, text: str, emotion: str = "neutral", 
                 output_path: str = None) -> Optional[str]:
        """
        Генерирует речь и сохраняет в файл.
        
        Args:
            text: Текст для синтеза
            emotion: Эмоция
            output_path: Путь для сохранения (None = временный файл)
        
        Returns:
            Путь к WAV файлу или None если ошибка
        """
        if not self.is_available():
            return None
        
        voice_file = self._voices.get(emotion, self._voices.get("neutral"))
        if not voice_file:
            return None
        
        try:
            if output_path is None:
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                    output_path = tmp.name
            
            self._model.tts_to_file(
                text=text,
                speaker_wav=str(voice_file),
                language="ru",
                file_path=output_path
            )
            
            log.debug(f"[xtts] сохранено: {output_path}")
            return output_path
            
        except Exception as e:
            log.debug(f"[xtts] ошибка генерации: {e}")
            return None


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_manager: Optional[XTTSVoiceManager] = None


def get_manager() -> XTTSVoiceManager:
    """Возвращает глобальный менеджер голосов."""
    global _manager
    if _manager is None:
        _manager = XTTSVoiceManager()
    return _manager


def is_available() -> bool:
    """Проверяет доступен ли XTTS."""
    return get_manager().is_available()


def speak(text: str, emotion: str = "neutral") -> bool:
    """Генерирует и воспроизводит речь."""
    return get_manager().speak(text, emotion)


def generate(text: str, emotion: str = "neutral", 
             output_path: str = None) -> Optional[str]:
    """Генерирует речь и сохраняет в файл."""
    return get_manager().generate(text, emotion, output_path)
