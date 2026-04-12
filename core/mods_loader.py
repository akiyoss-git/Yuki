"""
Mod loader for Yuki mascot.

Drop any .py file into the mods/ folder.
Each file must export a setup(api) function.

Hooks:
    startup()                    — fired once after app is ready
    periodic() → bool            — every phrase cycle; return True to suppress Юки
    hover()                      — mouse entered the sprite
    open(app)                    — foreground app changed (new one)
    close(app)                   — foreground app lost focus
    music(title, artist)         — new track started
    watch(title)                 — new watch title detected
    right_click_menu(menu)       — right-click menu is being built
    tg_message(text)             — incoming Telegram message

Filter syntax (open/close/music/watch):
    @api.on("open", "steam")     — only fires when app contains "steam"
    @api.on("music", "arctic")   — only fires when title/artist contains "arctic"

Example:
    def setup(api):
        @api.on("open", "steam")
        def on_steam(app):
            api.show_phrase("Стим? Ладно.", "smug")

        @api.on("music", "radiohead")
        def on_radiohead(title, artist):
            api.show_phrase(f"О, {title}.", "pleased")

        @api.on("right_click_menu")
        def on_menu(menu):
            menu.add_separator()
            menu.add_command(label="Привет", command=lambda: api.show_phrase("Привет!", "happy"))

YMP (Yuki Mod Protocol) — расширенные возможности:
    api.register_hook("custom_hook", arg_types=(str, int))
    api.create_source("webhook", WebhookSource(port=8765))
    api.register_action("my_action", handler)
    api.set_context("key", value)
    api.get_context("key")
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar

from config import MODS_DIR
from core import log
from core.ymp_protocol import (
    FunctionFilter,
    HookFilter,
    RegexFilter,
    SubstringFilter,
    YMPModuleContext,
    YMPSource,
)
from services.ymp_registry import get_global_registry

# ---------------------------------------------------------------------------
# FakeMenu — прокси для right_click_menu в headless/backend режиме
# ---------------------------------------------------------------------------


class FakeMenu:
    """
    Drop-in замена tkinter.Menu для модов в headless-режиме.

    Моды вызывают menu.add_command(label=..., command=...) как обычно.
    FakeMenu сохраняет items и callbacks, которые потом рассылаются
    фронтенду через WebSocket как menu_items.

    Не требует изменений в существующих модах.
    """

    def __init__(self) -> None:
        self._items: list[dict] = []
        self._callbacks: dict[str, Any] = {}
        self._counter = 0

    def add_command(self, label: str = "", command: Any = None, **kwargs) -> None:
        action_id = f"mod_menu_{self._counter}"
        self._counter += 1
        self._items.append({"label": label, "action_id": action_id})
        if command is not None:
            self._callbacks[action_id] = command

    def add_separator(self) -> None:
        self._items.append({"type": "separator"})

    def add_cascade(self, label: str = "", **kwargs) -> None:
        # Для простоты подменю игнорируем — добавляем как disabled пункт
        self._items.append({"label": f"▶ {label}", "action_id": None})

    def get_items(self) -> list[dict]:
        return list(self._items)

    def get_callbacks(self) -> dict[str, Any]:
        return dict(self._callbacks)


_VALID_HOOKS = frozenset(
    {
        "startup",  # ()
        "periodic",  # () → True suppresses Юки's phrase
        "hover",  # ()
        "open",  # (app: str)
        "close",  # (app: str)
        "music",  # (title: str, artist: str)
        "watch",  # (title: str)
        "right_click_menu",  # (menu)
        "tg_message",  # (text: str)
        "message",  # (text: str) — desktop entry; return True suppresses Юки's reply
        "webhook_request",  # (method: str, path: str, body: dict) — from WebhookSource
    }
)


# ---------------------------------------------------------------------------
# Hook registry
# ---------------------------------------------------------------------------


class HookRegistry:
    def __init__(self) -> None:
        self._hooks: dict[str, list[Callable]] = {h: [] for h in _VALID_HOOKS}

    def register(self, hook: str, fn: Callable) -> None:
        if hook not in self._hooks:
            # Custom hook registered via api.register_hook() — allow dynamically
            self._hooks[hook] = []
            if hook not in _VALID_HOOKS:
                log.debug(f"[mods] dynamic custom hook: {hook!r}")
        self._hooks[hook].append(fn)

    def fire(self, hook: str, *args, **kwargs) -> list[Any]:
        """Call handlers for hook. Stops on first True (event consumed).
        Returns list of return values."""
        results = []
        for fn in self._hooks.get(hook, []):
            try:
                result = fn(*args) if args else fn(**kwargs)
                results.append(result)
                if result is True:
                    break  # событие обработано — не передаём дальше
            except Exception as exc:
                log.debug(f"[mods] error in '{hook}' handler: {exc}")
        return results


# ---------------------------------------------------------------------------
# Public mod API
# ---------------------------------------------------------------------------


class ModAPI:
    """
    API passed to each mod's setup(api). Thread-safe.

    Usage:
        def setup(api):
            @api.on("hover")
            def on_hover():
                api.show_phrase("Не подглядывай.", "smug")

            @api.on("open", "steam")      # filter: fires only when "steam" in app name
            def on_steam(app):
                api.show_phrase("Стим.", "smug")
    """

    def __init__(self, app: Any, registry: HookRegistry) -> None:
        self._app = app
        self._registry = registry

    # -- Registration ----------------------------------------------------------

    def on(self, hook: str, filter_val: str = None) -> Callable:
        """
        Decorator to register an event handler.

        Without filter:
            @api.on("open")
            def handler(app): ...

        With filter (case-insensitive substring match on any kwarg value):
            @api.on("open", "steam")
            def handler(app): ...
        """

        def decorator(fn: Callable) -> Callable:
            if filter_val is None:
                self._registry.register(hook, fn)
            else:
                f = filter_val.lower()

                def filtered(**kwargs):
                    if any(f in str(v).lower() for v in kwargs.values()):
                        return fn(**kwargs)

                self._registry.register(hook, filtered)
            return fn

        return decorator

    # -- Phrase / emotion ------------------------------------------------------

    def show_phrase(self, text: str, emotion: str = "neutral") -> None:
        """Show a speech bubble. Safe to call from any thread."""
        app = self._app
        app._sched.after(0, lambda: app._show_phrase(text, emotion))

    def set_emotion(self, emotion: str, shy: str = "not shy") -> None:
        """Set sprite emotion. Safe to call from any thread."""
        app = self._app
        app._sched.after(0, lambda: app._set_emotion(emotion, shy))

    # -- Telegram --------------------------------------------------------------

    def send_message(self, text: str) -> None:
        """Отправить голосовое/внешнее сообщение в диалог Юки. Thread-safe."""
        app = self._app
        app._sched.after(0, lambda: app._receive_voice_message(text))

    def set_recording(self, active: bool) -> None:
        """Показать/скрыть иконку микрофона. Thread-safe."""
        app = self._app
        app._sched.after(0, lambda: app._set_recording(active))

    def go_sleep(self) -> None:
        """Перевести Юки в режим сна (как 'отошёл → спать'). Thread-safe."""
        app = self._app
        app._sched.after(0, lambda: app._set_away("away_sleep"))

    def send_tg(self, text: str, emotion: str = "neutral") -> None:
        """Send message to user's Telegram. Thread-safe."""
        import threading

        from services import tg_bot

        threading.Thread(
            target=lambda: tg_bot.send_message(text, emotion=emotion),
            daemon=True,
        ).start()

    # -- Touch zones -----------------------------------------------------------

    def register_touch_zone(self, y_start: int, y_end: int, on_tick: Callable) -> None:
        """
        Register a custom touch zone on the sprite.

        y_start, y_end: Y offset in pixels from top of sprite (0 = top of head area).
                        See config.py TOUCH_ZONE_* for reference coords.
        on_tick(ticks: int): called on each hover tick inside the zone.
                             ticks starts at 1 and increments every TOUCH_TICK_MS.

        Example:
            def setup(api):
                def on_ear(ticks):
                    if ticks == 1:
                        api.show_phrase("Не трогай уши.", "annoyed")
                api.register_touch_zone(0, 70, on_ear)
        """
        self._app._mod_touch_zones.append((y_start, y_end, on_tick))
        # Оповещаем фронтенд об обновлении зон через WS
        try:
            from server.app import broadcast
            zones = self._app._mod_touch_zones
            broadcast({
                "type": "touch_zones",
                "zones": [
                    {"id": i, "y_start": ys, "y_end": ye}
                    for i, (ys, ye, _) in enumerate(zones)
                ],
            })
        except Exception:
            pass

    # -- Scheduling ------------------------------------------------------------

    def schedule(self, delay_ms: int, fn: Callable) -> None:
        """Run fn after delay_ms ms. Works in both Tkinter and headless mode."""
        self._app._sched.after(delay_ms, fn)

    # -- Read-only state -------------------------------------------------------

    @property
    def is_away(self) -> bool:
        return self._app._away

    @property
    def is_pomo_running(self) -> bool:
        return self._app._pomo_running

    @property
    def is_busy(self) -> bool:
        return self._app._llm_busy

    @property
    def current_emotion(self) -> str:
        return self._app._current_emotion

    @property
    def current_app(self) -> str:
        """Currently focused exe name."""
        return self._app._current_fg_exe

    @property
    def current_music(self) -> str:
        """Currently playing track string ('artist — title'), or ''."""
        return self._app._current_music_track

    @property
    def root(self):
        """
        Планировщик-прокси совместимый с tkinter root.
        В Tkinter-режиме — настоящий root.
        В headless-режиме — объект с методом .after(ms, fn).
        """
        return self._app.root

    @property
    def canvas(self):
        """
        В Tkinter-режиме — настоящий canvas.
        В headless-режиме — CanvasProxy (no-op с логированием).
        """
        return self._app.canvas

    # -- YMP (Yuki Mod Protocol) -----------------------------------------------

    def register_hook(
        self,
        name: str,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
        priority: int = 0,
    ) -> None:
        """
        Регистрирует кастомный хук.

        Args:
            name: Имя хука
            arg_types: Ожидаемые типы аргументов
            description: Описание
            priority: Приоритет
        """
        ymp_registry = get_global_registry()
        ymp_registry.register_hook(
            name, arg_types=arg_types, description=description, priority=priority
        )

    def create_source(self, name: str, source: YMPSource) -> None:
        """
        Создаёт источник данных.

        Args:
            name: Имя источника
            source: Экземпляр источника
        """
        # Bridge source triggers → HookRegistry so @api.on() listeners fire
        registry = self._registry
        source.set_trigger(lambda hook, *a, **kw: registry.fire(hook, *a, **kw))
        source.start()

    def register_action(
        self,
        name: str,
        handler: Callable = None,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
    ):
        """
        Регистрирует действие. Поддерживает прямой вызов и декораторный синтаксис.

        Прямой вызов:
            api.register_action("name", handler)

        Декоратор:
            @api.register_action("name")
            def handler(...): ...
        """
        ymp_registry = get_global_registry()
        if handler is None:

            def decorator(fn: Callable) -> Callable:
                ymp_registry.register_action(
                    name, fn, arg_types=arg_types, description=description
                )
                return fn

            return decorator
        ymp_registry.register_action(
            name, handler, arg_types=arg_types, description=description
        )

    def call_action(self, name: str, *args, **kwargs) -> Any:
        """
        Вызывает действие.

        Returns:
            Результат действия
        """
        ymp_registry = get_global_registry()
        return ymp_registry.call_action(name, *args, **kwargs)

    def set_context(self, key: str, value: Any) -> None:
        """Устанавливает значение в контексте."""
        ymp_registry = get_global_registry()
        ymp_registry.set_context(key, value)

    def get_context(self, key: str, default: Any = None) -> Any:
        """Получает значение из контекста."""
        ymp_registry = get_global_registry()
        return ymp_registry.get_context(key, default)

    def module_context(self, name: str) -> YMPModuleContext:
        """
        Создаёт контекстный менеджер для модуля.

        Пример:
            with api.module_context("my_mod") as ctx:
                ctx.on_cleanup(lambda: print("Cleanup"))
        """
        if hasattr(self._app, "_ymp_registry"):
            return self._app.module_context(name)
        return YMPModuleContext(name, get_global_registry()._context)

    # -- Filters ---------------------------------------------------------------

    def create_substring_filter(self, substring: str, arg_index: int = 0) -> HookFilter:
        """Создаёт фильтр по подстроке."""
        return SubstringFilter(substring, arg_index)

    def create_regex_filter(self, pattern: str, arg_index: int = 0) -> HookFilter:
        """Создаёт фильтр по regex."""
        return RegexFilter(pattern, arg_index)

    def create_function_filter(self, predicate: Callable) -> HookFilter:
        """Создаёт фильтр по функции."""
        return FunctionFilter(predicate)


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def _extract_missing_package(import_error: ImportError) -> str:
    """
    Извлекает имя недостающего пакета из ImportError.

    Пример:
        "No module named 'requests'" → "requests"
    """
    import re

    match = re.search(r"No module named ['\"]?(\w+)['\"]?", str(import_error))
    return match.group(1) if match else "unknown"


def load_mods(app: Any) -> tuple[HookRegistry, ModAPI]:
    """
    Scan mods/ directory, import each .py, call setup(api).
    Sets app._hook_registry and app._mod_api.
    Returns (registry, api).

    Проверяет зависимости через YMP-METADATA если есть.
    Сохраняет недостающие зависимости в .missing_deps.json.
    """
    from core.ymp_metadata import ModMetadata, check_dependencies

    registry = HookRegistry()
    api = ModAPI(app, registry)
    app._hook_registry = registry
    app._mod_api = api

    if not MODS_DIR.exists():
        log.debug("[mods] mods/ not found, skipping")
        return registry, api

    loaded = 0
    missing_deps = {}  # {mod_name: [packages]}
    deferred_mods = []  # Модули которые не загрузились

    # Загружаем только .py файлы (исходники)
    for path in sorted(MODS_DIR.glob("*.py")):
        if path.name.startswith("_"):
            continue

        # Проверяем метаданные
        metadata = ModMetadata(path)

        if metadata.has_metadata():
            # Есть метаданные — проверяем зависимости
            all_installed, missing = check_dependencies(metadata)

            if not all_installed and missing:
                missing_deps[path.name] = missing
                log.debug(f"[mods] {path.name} требует: {missing}")
                deferred_mods.append(path.name)
                continue  # Пропускаем загрузку

        # Загружаем модуль (.py — исходный код, используем SourceFileLoader)
        try:
            loader = importlib.machinery.SourceFileLoader(
                f"mods.{path.stem}", str(path)
            )
            spec = importlib.util.spec_from_file_location(
                f"mods.{path.stem}", path, loader=loader
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[f"mods.{path.stem}"] = module
            spec.loader.exec_module(module)

            if hasattr(module, "setup"):
                module.setup(api)
                log.debug(f"[mods] loaded: {path.name}")
                loaded += 1
            else:
                log.debug(f"[mods] {path.name}: no setup(), skipped")

        except ImportError as exc:
            # Fallback для модулей без метаданных
            missing_pkg = _extract_missing_package(exc)
            missing_deps[path.name] = [missing_pkg]
            log.debug(f"[mods] {path.name} ImportError: {exc}")
            deferred_mods.append(path.name)

        except Exception as exc:
            log.debug(f"[mods] failed to load {path.name}: {exc}")

    # Сохраняем недостающие зависимости
    if missing_deps:
        _save_missing_deps(missing_deps)
        log.warning(
            f"[mods] {len(missing_deps)} модулей требуют зависимости: {', '.join(deferred_mods)}"
        )
        log.warning(f"[mods] Установи: pip install -r mods/REQUIREMENTS.txt")
    else:
        # Очищаем файл если всё установлено
        _clear_missing_deps()

    log.debug(f"[mods] total: {loaded} mod(s)")
    return registry, api


def _save_missing_deps(missing_deps: dict[str, list[str]]) -> None:
    """Сохраняет недостающие зависимости в .missing_deps.json."""
    import json
    from datetime import datetime

    deps_file = MODS_DIR / ".missing_deps.json"

    data = {"updated": datetime.now().isoformat(), "missing": missing_deps}

    try:
        deps_file.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        log.debug(f"[mods] ошибка сохранения .missing_deps.json: {e}")


def _clear_missing_deps() -> None:
    """Очищает файл .missing_deps.json если все зависимости установлены."""
    deps_file = MODS_DIR / ".missing_deps.json"

    if deps_file.exists():
        try:
            deps_file.unlink()
            log.debug("[mods] .missing_deps.json очищен")
        except Exception as e:
            log.debug(f"[mods] ошибка очистки .missing_deps.json: {e}")
