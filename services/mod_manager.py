"""
Менеджер модулей для Юки — горячая перезагрузка без перезапуска приложения.

Возможности:
- Перезагрузка всех модулей по команде
- Включение/выключение отдельных модулей
- Авто-перезагрузка при изменении файлов (watchdog)
- Логирование загрузки/выгрузки
- Поддержка .py и .ymf файлов
"""

import importlib
import importlib.machinery
import importlib.util
import sys
import threading
import json
from pathlib import Path
from datetime import datetime
from typing import Optional, List

from core import log
from config import MODS_DIR

ENABLED_FILE = MODS_DIR / ".enabled.json"
MOD_LOG_FILE = MODS_DIR / ".mod_log.json"


# ---------------------------------------------------------------------------
# Mod state tracking
# ---------------------------------------------------------------------------

class ModState:
    """Состояние одного модуля."""
    
    def __init__(self, name: str):
        self.name = name
        self.enabled = True
        self.loaded = False
        self.load_time: Optional[str] = None
        self.error: Optional[str] = None
        self.reload_count = 0
    
    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "loaded": self.loaded,
            "load_time": self.load_time,
            "error": self.error,
            "reload_count": self.reload_count,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "ModState":
        state = cls(data["name"])
        state.enabled = data.get("enabled", True)
        state.loaded = data.get("loaded", False)
        state.load_time = data.get("load_time")
        state.error = data.get("error")
        state.reload_count = data.get("reload_count", 0)
        return state


# ---------------------------------------------------------------------------
# Mod Manager
# ---------------------------------------------------------------------------

class ModManager:
    """
    Менеджер для горячей перезагрузки модулей.
    
    Использование:
        mod_manager = ModManager(app, registry, api)
        mod_manager.reload_all()  # Перезагрузить все модули
        mod_manager.enable_mod("my_mod.py")  # Включить модуль
        mod_manager.disable_mod("my_mod.py")  # Выключить модуль
    """
    
    def __init__(self, app, registry, api):
        self._app = app
        self._registry = registry
        self._api = api
        self._mod_states: dict[str, ModState] = {}
        self._lock = threading.Lock()
        
        # Загружаем состояние включённых модулей
        self._load_enabled_state()
    
    # -- State management ------------------------------------------------------
    
    def _load_enabled_state(self) -> None:
        """Загружает состояние включённых модулей из .enabled.json."""
        if ENABLED_FILE.exists():
            try:
                data = json.loads(ENABLED_FILE.read_text(encoding="utf-8"))
                for name, state_data in data.get("mods", {}).items():
                    self._mod_states[name] = ModState.from_dict(state_data)
            except Exception as e:
                log.debug(f"[mod_manager] ошибка загрузки состояния: {e}")
    
    def _save_enabled_state(self) -> None:
        """Сохраняет состояние модулей в .enabled.json."""
        data = {
            "mods": {name: state.to_dict() for name, state in self._mod_states.items()},
            "updated": datetime.now().isoformat(),
        }
        try:
            ENABLED_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            log.debug(f"[mod_manager] ошибка сохранения состояния: {e}")
    
    def _log_action(self, action: str, mod_name: str, details: str = "") -> None:
        """Логирует действие с модулем."""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action,
            "mod": mod_name,
            "details": details,
        }
        
        # Читаем старые логи
        logs = []
        if MOD_LOG_FILE.exists():
            try:
                logs = json.loads(MOD_LOG_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        
        # Добавляем новый, храним последние 50
        logs.append(log_entry)
        logs = logs[-50:]
        
        try:
            MOD_LOG_FILE.write_text(json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            log.debug(f"[mod_manager] ошибка логирования: {e}")
    
    # -- Enable/Disable --------------------------------------------------------
    
    def enable_mod(self, mod_name: str) -> bool:
        """Включает модуль."""
        with self._lock:
            if mod_name not in self._mod_states:
                self._mod_states[mod_name] = ModState(mod_name)
            
            self._mod_states[mod_name].enabled = True
            self._save_enabled_state()
            self._log_action("enable", mod_name)
            
            # Перезагружаем если файл существует
            mod_path = MODS_DIR / mod_name
            if mod_path.exists():
                return self._load_single_mod(mod_path)
            return True
    
    def disable_mod(self, mod_name: str) -> bool:
        """Выключает модуль."""
        with self._lock:
            if mod_name not in self._mod_states:
                self._mod_states[mod_name] = ModState(mod_name)
            
            self._mod_states[mod_name].enabled = False
            self._mod_states[mod_name].loaded = False
            self._save_enabled_state()
            self._log_action("disable", mod_name)
            
            # Очищаем хуки (помечаем как выгруженные)
            # Примечание: полное удаление хуков требует пересоздания registry
            return True
    
    def is_enabled(self, mod_name: str) -> bool:
        """Проверяет включён ли модуль."""
        return self._mod_states.get(mod_name, ModState(mod_name)).enabled
    
    def get_mod_state(self, mod_name: str) -> Optional[ModState]:
        """Возвращает состояние модуля."""
        return self._mod_states.get(mod_name)
    
    def get_all_states(self) -> list[ModState]:
        """Возвращает состояния всех модулей."""
        return list(self._mod_states.values())
    
    # -- Reload ----------------------------------------------------------------
    
    def reload_all(self) -> dict[str, bool]:
        """
        Перезагружает все включённые модули.
        
        Returns:
            Словарь {mod_name: success}
        """
        results = {}
        
        with self._lock:
            # Очищаем хуки
            self._registry = type(self._registry)()
            self._app._hook_registry = self._registry
            self._api._registry = self._registry
            
            # Перезагружаем модули
            if not MODS_DIR.exists():
                return {}
            
            for path in sorted(MODS_DIR.glob("*.ymf")):
                if path.name.startswith("_"):
                    continue
                
                mod_name = path.name
                state = self._mod_states.get(mod_name, ModState(mod_name))
                
                if not state.enabled:
                    results[mod_name] = True  # Пропущен
                    continue
                
                success = self._load_single_mod(path)
                results[mod_name] = success
            
            # Обновляем UI если есть
            self._app.root.after(0, lambda: self._show_reload_status(results))
        
        return results
    
    def reload_single(self, mod_name: str) -> bool:
        """Перезагружает один модуль."""
        mod_path = MODS_DIR / mod_name
        if not mod_path.exists():
            return False
        
        with self._lock:
            return self._load_single_mod(mod_path)
    
    def _load_single_mod(self, path: Path) -> bool:
        """Загружает один модуль."""
        mod_name = path.name
        
        try:
            # Удаляем из sys.modules если есть
            module_key = f"mods.{path.stem}"
            if module_key in sys.modules:
                del sys.modules[module_key]
            
            # Импортируем заново (.ymf — bytecode, нужен SourcelessFileLoader)
            loader = importlib.machinery.SourcelessFileLoader(module_key, str(path))
            spec   = importlib.util.spec_from_file_location(
                module_key, path, loader=loader
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_key] = module
            spec.loader.exec_module(module)
            
            # Вызываем setup
            if hasattr(module, "setup"):
                module.setup(self._api)
            
            # Обновляем состояние
            if mod_name not in self._mod_states:
                self._mod_states[mod_name] = ModState(mod_name)
            
            self._mod_states[mod_name].loaded = True
            self._mod_states[mod_name].load_time = datetime.now().isoformat()
            self._mod_states[mod_name].error = None
            self._mod_states[mod_name].reload_count += 1
            
            self._log_action("reload", mod_name, "success")
            log.debug(f"[mod_manager] перезапущен: {mod_name}")
            
            return True
            
        except Exception as e:
            if mod_name in self._mod_states:
                self._mod_states[mod_name].loaded = False
                self._mod_states[mod_name].error = str(e)
            
            self._log_action("reload", mod_name, f"error: {e}")
            log.debug(f"[mod_manager] ошибка загрузки {mod_name}: {e}")
            return False
    
    def _show_reload_status(self, results: dict[str, bool]) -> None:
        """Показывает статус перезагрузки."""
        total = len(results)
        success = sum(1 for v in results.values() if v)
        failed = total - success
        
        if failed == 0:
            msg = f"Моды обновлены: {success}"
            emotion = "pleased"
        else:
            msg = f"Моды: {success} ок, {failed} ошибок"
            emotion = "annoyed"
        
        self._api.show_phrase(msg, emotion)
    
    # -- Scan for new mods -----------------------------------------------------

    def scan_for_new_mods(self) -> list[str]:
        """
        Сканирует папку mods/ на наличие новых файлов.
        Возвращает список новых модулей.
        """
        new_mods = []

        # Сканируем .ymf файлы (скомпилированные моды)
        for path in MODS_DIR.glob("*.ymf"):
            if path.name.startswith("_"):
                continue

            if path.name not in self._mod_states:
                self._mod_states[path.name] = ModState(path.name)
                new_mods.append(path.name)
                self._log_action("detected", path.name)

        # Сканируем .py файлы (исходники модов)
        for path in MODS_DIR.glob("*.py"):
            if path.name.startswith("_"):
                continue

            if path.name not in self._mod_states:
                self._mod_states[path.name] = ModState(path.name)
                new_mods.append(path.name)
                self._log_action("detected", path.name)

        return new_mods

    def load_new_mods(self, mod_names: List[str]) -> dict[str, bool]:
        """
        Загружает новые модули.
        
        Args:
            mod_names: Список имён модулей для загрузки
        
        Returns:
            Словарь {mod_name: success}
        """
        results = {}
        
        for mod_name in mod_names:
            try:
                success = self._load_single_mod(MODS_DIR / mod_name)
                results[mod_name] = success
            except Exception as e:
                log.debug(f"[mod_manager] ошибка загрузки {mod_name}: {e}")
                results[mod_name] = False
        
        return results
    
    # -- Get info --------------------------------------------------------------
    
    def get_status_text(self) -> str:
        """Возвращает текстовый статус для UI."""
        total = len(self._mod_states)
        loaded = sum(1 for s in self._mod_states.values() if s.loaded)
        enabled = sum(1 for s in self._mod_states.values() if s.enabled)
        
        lines = [
            f"📦 Модулей: {total}",
            f"✅ Загружено: {loaded}",
            f"🟢 Включено: {enabled}",
        ]
        
        if self._mod_states:
            lines.append("")
            lines.append("Модули:")
            for state in sorted(self._mod_states.values(), key=lambda s: s.name):
                status = "🟢" if state.loaded else "🔴" if state.error else "⚪"
                error = f" — {state.error[:30]}" if state.error else ""
                lines.append(f"  {status} {state.name}{error}")
        
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_manager: Optional[ModManager] = None


def init_mod_manager(app, registry, api) -> ModManager:
    """Инициализирует глобальный менеджер модулей."""
    global _manager
    _manager = ModManager(app, registry, api)
    return _manager


def get_mod_manager() -> Optional[ModManager]:
    """Возвращает глобальный менеджер модулей."""
    return _manager
