"""
XTTS v2 Voice Changer Module for Yuki.

Hot-swappable voice module — allows changing TTS voice without restart.

Features:
- Load voice samples from mods/voices/<voice_name>/
- Switch voices via UI (Mods Manager)
- Auto-detect new voices in voices/ folder
- Configurable per voice

Usage:
    Drop this file into mods/ folder.
    Add voice samples to mods/voices/<voice_name>/
    Right-click Yuki → 📦 Mods → Select voice
"""

import json
import threading
from pathlib import Path
from typing import Optional

VOICES_DIR = Path(__file__).parent / "voices"
ACTIVE_VOICE_FILE = Path(__file__).parent / ".active_voice.json"

# Голос по умолчанию
DEFAULT_VOICE = "default"


# ---------------------------------------------------------------------------
# Voice Manager
# ---------------------------------------------------------------------------

class VoiceManager:
    """
    Менеджер голосов XTTS v2.
    
    Позволяет переключать голоса без перезапуска приложения.
    """
    
    _instance: Optional["VoiceManager"] = None
    
    def __init__(self):
        self._current_voice = DEFAULT_VOICE
        self._available_voices: list[str] = []
        self._voice_configs: dict[str, dict] = {}
        self._tts_model = None
        self._speaker_wav: Optional[bytes] = None
        
        # Загружаем активный голос
        self._load_active_voice()
        
        # Сканируем доступные голоса
        self.scan_voices()
    
    @classmethod
    def get_instance(cls) -> "VoiceManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    # -- Voice scanning --------------------------------------------------------
    
    def scan_voices(self) -> list[str]:
        """Сканирует папку voices/ на наличие голосов."""
        self._available_voices = []
        self._voice_configs = {}
        
        if not VOICES_DIR.exists():
            VOICES_DIR.mkdir(parents=True, exist_ok=True)
            return self._available_voices
        
        for voice_dir in VOICES_DIR.iterdir():
            if not voice_dir.is_dir():
                continue
            if voice_dir.name.startswith("_"):
                continue
            
            config_file = voice_dir / "config.json"
            sample_file = voice_dir / "sample.wav"
            
            if config_file.exists():
                try:
                    config = json.loads(config_file.read_text(encoding="utf-8"))
                    self._voice_configs[voice_dir.name] = config
                except Exception:
                    self._voice_configs[voice_dir.name] = {"name": voice_dir.name}
            else:
                self._voice_configs[voice_dir.name] = {"name": voice_dir.name}
            
            # Проверяем что есть сэмпл
            if sample_file.exists():
                self._available_voices.append(voice_dir.name)
        
        return self._available_voices
    
    def get_available_voices(self) -> list[str]:
        """Возвращает список доступных голосов."""
        return self._available_voices.copy()
    
    def get_voice_config(self, voice_name: str) -> dict:
        """Возвращает конфигурацию голоса."""
        return self._voice_configs.get(voice_name, {"name": voice_name})
    
    # -- Voice switching -------------------------------------------------------
    
    def set_voice(self, voice_name: str) -> bool:
        """
        Переключает голос.
        
        Args:
            voice_name: Имя папки с голосом в voices/
        
        Returns:
            True если успешно
        """
        if voice_name not in self._available_voices:
            return False
        
        self._current_voice = voice_name
        self._save_active_voice()
        
        # Загружаем сэмпл
        self._load_voice_sample(voice_name)
        
        return True
    
    def get_current_voice(self) -> str:
        """Возвращает текущий голос."""
        return self._current_voice
    
    def _load_active_voice(self) -> None:
        """Загружает активный голос из файла."""
        if ACTIVE_VOICE_FILE.exists():
            try:
                data = json.loads(ACTIVE_VOICE_FILE.read_text(encoding="utf-8"))
                self._current_voice = data.get("voice", DEFAULT_VOICE)
            except Exception:
                self._current_voice = DEFAULT_VOICE
    
    def _save_active_voice(self) -> None:
        """Сохраняет активный голос в файл."""
        data = {"voice": self._current_voice, "updated": self._timestamp()}
        ACTIVE_VOICE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    
    def _timestamp(self) -> str:
        from datetime import datetime
        return datetime.now().isoformat()
    
    # -- Sample loading --------------------------------------------------------
    
    def _load_voice_sample(self, voice_name: str) -> bool:
        """Загружает сэмпл голоса для XTTS."""
        sample_path = VOICES_DIR / voice_name / "sample.wav"
        
        if not sample_path.exists():
            return False
        
        try:
            # Читаем WAV файл
            with open(sample_path, "rb") as f:
                self._speaker_wav = f.read()
            return True
        except Exception:
            return False
    
    def get_speaker_wav(self) -> Optional[bytes]:
        """Возвращает текущий speaker_wav для XTTS."""
        return self._speaker_wav
    
    # -- TTS integration -------------------------------------------------------
    
    def set_tts_model(self, model) -> None:
        """Устанавливает XTTS модель."""
        self._tts_model = model
    
    def get_tts_model(self):
        """Возвращает XTTS модель."""
        return self._tts_model
    
    def synthesize(self, text: str) -> Optional[bytes]:
        """
        Синтезирует речь с текущим голосом.
        
        Args:
            text: Текст для синтеза
        
        Returns:
            WAV данные или None если ошибка
        """
        if self._tts_model is None:
            return None
        
        try:
            # XTTS v2 синтез
            output = self._tts_model.synthesize(
                text=text,
                config=self._tts_model.config,
                speaker_wav=self._speaker_wav,
                language="ru",
            )
            return output
        except Exception as e:
            print(f"[xtts_voice] синтез ошибка: {e}")
            return None


# ---------------------------------------------------------------------------
# Module setup
# ---------------------------------------------------------------------------

def setup(api) -> None:
    """
    Setup function for Yuki mod loader.
    
    Args:
        api: ModAPI instance
    """
    # Инициализируем менеджер голосов
    voice_manager = VoiceManager.get_instance()
    
    # -- Команда в меню --------------------------------------------------------
    
    @api.on("right_click_menu")
    def on_right_click_menu(menu):
        """Добавляет меню выбора голоса."""
        menu.add_separator()
        
        # Подменю голосов
        voice_menu = tk.Menu(menu, tearoff=0)
        
        voices = voice_manager.get_available_voices()
        current = voice_manager.get_current_voice()
        
        for voice in voices:
            config = voice_manager.get_voice_config(voice)
            label = config.get("name", voice)
            is_current = voice == current
            
            if is_current:
                label = f"✓ {label}"
            
            voice_menu.add_command(
                label=label,
                command=lambda v=voice: switch_voice(v, api),
            )
        
        menu.add_cascade(label="🎤 Голос", menu=voice_menu)
    
    # -- Функция переключения --------------------------------------------------
    
    def switch_voice(voice_name: str, api):
        """Переключает голос и показывает уведомление."""
        def _do_switch():
            success = voice_manager.set_voice(voice_name)
            
            if success:
                config = voice_manager.get_voice_config(voice_name)
                name = config.get("name", voice_name)
                api.root.after(0, lambda: api.show_phrase(f"Голос: {name}", "pleased"))
            else:
                api.root.after(0, lambda: api.show_phrase("Голос не найден", "annoyed"))
        
        threading.Thread(target=_do_switch, daemon=True).start()
    
    # -- Логирование -----------------------------------------------------------
    
    @api.on("startup")
    def on_startup():
        """Логирует загрузку модуля."""
        voices = voice_manager.get_available_voices()
        current = voice_manager.get_current_voice()
        print(f"[xtts_voice] загружено голосов: {len(voices)}, текущий: {current}")


# ---------------------------------------------------------------------------
# Import tkinter for menu
# ---------------------------------------------------------------------------

import tkinter as tk
