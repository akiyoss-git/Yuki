"""
Модуль для отслеживания подключения новых модулей (Plug & Play).

Юки реагирует на появление новых .py файлов в папке mods/
только если это не первоначальный запуск.

Особенности:
- Запоминает модули которые были при старте
- Реагирует только на новые модули
- Использует watchdog для мониторинга
- Показывает фразу + эмоцию при обнаружении
- Автоматическая загрузка новых модулей
"""

import threading
import time
from pathlib import Path
from typing import Callable, Optional, Set

try:
    from watchdog.events import (
        FileCreatedEvent,
        FileModifiedEvent,
        FileSystemEventHandler,
    )
    from watchdog.observers import Observer

    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False
    Observer = None
    FileSystemEventHandler = object

from config import MODS_DIR
from core import log

# ---------------------------------------------------------------------------
# Mod Watcher Handler
# ---------------------------------------------------------------------------


class ModWatcherHandler(FileSystemEventHandler):
    """
    Обработчик событий файловой системы для папки mods/.

    Отслеживает:
    - Создание новых .py файлов
    - Модификация существующих .py файлов
    """

    def __init__(
        self,
        on_new_mod: Callable[[str], None],
        on_mod_changed: Callable[[str], None],
        initial_mods: Set[str],
    ):
        super().__init__()
        self._on_new_mod = on_new_mod
        self._on_mod_changed = on_mod_changed
        self._initial_mods = initial_mods
        self._seen_mods: Set[str] = set(initial_mods)
        self._lock = threading.Lock()

        log.debug(
            f"[mod_watcher] инициализирован, начальные модули: {self._initial_mods}"
        )

    def on_created(self, event):
        """Вызывается при создании файла."""
        if event.is_directory:
            return

        # Поддерживаем только .py файлы
        if event.src_path.endswith(".py"):
            mod_name = Path(event.src_path).name
            if mod_name.startswith("_"):
                return

            with self._lock:
                if mod_name not in self._seen_mods:
                    self._seen_mods.add(mod_name)
                    log.debug(f"[mod_watcher] новый модуль: {mod_name}")

                    # Это новый модуль (не было при старте)
                    if mod_name not in self._initial_mods:
                        self._on_new_mod(mod_name)
                    else:
                        # Было при старте, но watchdog сработал позже
                        pass

    def on_modified(self, event):
        """Вызывается при изменении файла."""
        if event.is_directory:
            return

        if event.src_path.endswith(".py"):
            mod_name = Path(event.src_path).name
            if mod_name.startswith("_"):
                return

            log.debug(f"[mod_watcher] изменён модуль: {mod_name}")
            self._on_mod_changed(mod_name)


# ---------------------------------------------------------------------------
# Plug & Play Manager
# ---------------------------------------------------------------------------


class PlugPlayManager:
    """
    Менеджер Plug & Play для модулей.

    Отслеживает появление новых модулей и вызывает реакцию Юки.
    """

    def __init__(self, app):
        self._app = app
        self._observer: Optional[Observer] = None
        self._initial_mods: Set[str] = set()
        self._handler: Optional[ModWatcherHandler] = None
        self._running = False

        # Сканируем начальные модули
        self._scan_initial_mods()

    def _scan_initial_mods(self) -> None:
        """Сканирует mods/ на наличие модулей при старте."""
        self._initial_mods.clear()

        if not MODS_DIR.exists():
            return

        # Сканируем только .py файлы
        for path in MODS_DIR.glob("*.py"):
            if path.name.startswith("_"):
                continue
            self._initial_mods.add(path.name)

        log.debug(f"[plugplay] начальные модули: {self._initial_mods}")

    def start(self) -> bool:
        """
        Запускает мониторинг папки mods/.

        Returns:
            True если успешно запущено
        """
        if not WATCHDOG_AVAILABLE:
            log.debug("[plugplay] watchdog не установлен, мониторинг отключён")
            return False

        if self._running:
            log.debug("[plugplay] уже запущен")
            return True

        # Создаём обработчик
        self._handler = ModWatcherHandler(
            on_new_mod=self._on_new_mod_detected,
            on_mod_changed=self._on_mod_changed,
            initial_mods=self._initial_mods.copy(),
        )

        # Создаём observer
        self._observer = Observer()
        self._observer.schedule(self._handler, str(MODS_DIR), recursive=False)
        self._observer.start()
        self._running = True

        log.debug("[plugplay] запущен")
        return True

    def stop(self) -> None:
        """Останавливает мониторинг."""
        if self._observer and self._running:
            self._observer.stop()
            self._observer.join(timeout=2)
            self._running = False
            log.debug("[plugplay] остановлен")

    def _on_new_mod_detected(self, mod_name: str) -> None:
        """
        Вызывается при обнаружении нового модуля.

        Запускает реакцию Юки в главном потоке.
        """
        log.debug(f"[plugplay] обнаружен новый модуль: {mod_name}")

        # Реакция Юки
        def _react():
            # Показываем фразу
            phrases = [
                f"О, новый модуль: {mod_name}. Интересно.",
                f"Модуль {mod_name}? Надеюсь, ничего не сломаешь.",
                f"Хм. {mod_name}. Смотрю, ты не скучаешь.",
                f"Новый модуль... Придётся с ним работать. Ладно.",
                f"{mod_name}? Надеюсь, это не очередная игра.",
            ]

            import random

            phrase = random.choice(phrases)

            # Показываем фразу с эмоцией
            emotions = ["smug", "pleased", "deadpan", "annoyed"]
            emotion = random.choice(emotions)

            self._app._show_phrase(phrase, emotion)

            # Перезагружаем модули чтобы подхватить новый
            from services.mod_manager import get_mod_manager

            mod_manager = get_mod_manager()

            if mod_manager:
                # Включаем новый модуль
                mod_manager.enable_mod(mod_name)

                # Небольшая задержка перед перезагрузкой
                self._app._sched.after(500, lambda: self._reload_mods())

        # Вызываем в главном потоке (или через _sched в headless-режиме)
        self._app._sched.after(0, _react)

    def _reload_mods(self) -> None:
        """Перезагружает модули после добавления нового."""
        from services.mod_manager import get_mod_manager

        mod_manager = get_mod_manager()

        if mod_manager:
            mod_manager.reload_all()
            log.debug("[plugplay] модули перезапущены")
            # Обновляем capabilities — новый мод мог добавить hover-хук
            if hasattr(self._app, "_broadcast_capabilities"):
                self._app._broadcast_capabilities()

    def _on_mod_changed(self, mod_name: str) -> None:
        """
        Вызывается при изменении существующего модуля.

        Автоматически перезагружает изменённый модуль.
        """
        log.debug(f"[plugplay] изменён модуль: {mod_name}")

        def _reload():
            from services.mod_manager import get_mod_manager

            mod_manager = get_mod_manager()

            if mod_manager:
                # Тихая перезагрузка без уведомления
                mod_manager.reload_single(mod_name)
                # Мод мог добавить/убрать hover-хук — обновляем capabilities
                if hasattr(self._app, "_broadcast_capabilities"):
                    self._app._broadcast_capabilities()

        # Небольшая задержка чтобы файл успел записаться
        self._app._sched.after(1000, _reload)

    def get_initial_mods(self) -> Set[str]:
        """Возвращает начальный набор модулей."""
        return self._initial_mods.copy()

    def is_running(self) -> bool:
        """Проверяет запущен ли мониторинг."""
        return self._running


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_manager: Optional[PlugPlayManager] = None


def init_plugplay(app) -> Optional[PlugPlayManager]:
    """
    Инициализирует Plug & Play менеджер.

    Args:
        app: Экземпляр BackendApp

    Returns:
        PlugPlayManager или None если watchdog не установлен
    """
    global _manager

    if _manager and _manager.is_running():
        log.debug("[plugplay] уже инициализирован")
        return _manager

    _manager = PlugPlayManager(app)

    # Запускаем с задержкой чтобы mods/ успел загрузиться
    def _start():
        _manager.start()

    app.root.after(2000, _start)

    return _manager


def get_plugplay_manager() -> Optional[PlugPlayManager]:
    """Возвращает глобальный Plug & Play менеджер."""
    return _manager
