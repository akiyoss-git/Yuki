"""
Yuki WebSocket / REST сервер (FastAPI).

Используется из backend.py и app_combined.py.
Порт по умолчанию: 7532 (настраивается через --port).
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any, Optional

log = logging.getLogger("yuki.server")

try:
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect
    from fastapi.middleware.cors import CORSMiddleware
    _FASTAPI_AVAILABLE = True
except ImportError:
    _FASTAPI_AVAILABLE = False
    log.warning("[server] FastAPI не установлен — WS сервер недоступен. "
                "Установите: pip install fastapi uvicorn websockets")


class WSConnectionManager:
    """Менеджер WebSocket подключений — хранит активные соединения и рассылает сообщения.

    Thread-safety:
      - async методы (connect/disconnect/broadcast) используют asyncio.Lock,
        который создаётся лениво внутри event loop'а (фикс: Python 3.10+
        запрещает создавать Lock вне loop'а).
      - broadcast_sync безопасен из любого потока через run_coroutine_threadsafe.
      - connected_count использует threading.Lock для чтения из sync-контекста.
    """

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []
        # asyncio.Lock создаётся лениво при первом использовании внутри loop.
        # Не создаём в __init__ т.к. объект может создаваться вне event loop
        # (в sync-потоке при старте backend). Двойная инициализация безопасна:
        # asyncio однопоточен — два корутина не могут одновременно зайти в
        # первый await с незаполненным _async_lock.
        self._async_lock: Optional[asyncio.Lock] = None
        self._lock_init_lock = threading.Lock()            # защита от двойного init
        self._menu_callbacks: dict[str, Any] = {}         # action_id → callable
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._on_all_disconnected: Optional[Any] = None   # callback when last client leaves
        self._active_ws: Optional[Any] = None             # текущий активный рендерер

    def _get_async_lock(self) -> asyncio.Lock:
        """Возвращает asyncio.Lock, создавая его лениво внутри event loop."""
        if self._async_lock is None:
            with self._lock_init_lock:
                if self._async_lock is None:
                    self._async_lock = asyncio.Lock()
        return self._async_lock

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._get_async_lock():
            self._connections.append(ws)
            # Первый клиент автоматически становится активным рендерером
            if self._active_ws is None:
                self._active_ws = ws
        log.debug(f"[ws] client connected, total={len(self._connections)}, "
                  f"active={'this' if self._active_ws is ws else 'other'}")

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._get_async_lock():
            try:
                self._connections.remove(ws)
            except ValueError:
                pass
            # Если отключился активный рендерер — назначаем следующего
            if self._active_ws is ws:
                self._active_ws = self._connections[0] if self._connections else None
                if self._active_ws:
                    log.debug("[ws] active renderer disconnected — promoted next client")
        count = len(self._connections)
        log.debug(f"[ws] client disconnected, total={count}")
        if count == 0 and self._on_all_disconnected:
            try:
                self._on_all_disconnected()
            except Exception as e:
                log.debug(f"[ws] on_all_disconnected error: {e}")

    async def broadcast(self, msg: dict) -> None:
        """Рассылает JSON-сообщение всем подключённым клиентам (async)."""
        if not self._connections:
            return
        data = json.dumps(msg, ensure_ascii=False)
        dead = []
        async with self._get_async_lock():
            connections = list(self._connections)
        for ws in connections:
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._get_async_lock():
                for ws in dead:
                    try:
                        self._connections.remove(ws)
                    except ValueError:
                        pass

    def broadcast_sync(self, msg: dict) -> None:
        """Thread-safe broadcast из не-async кода (Tkinter поток, TG callbacks)."""
        loop = self._loop
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(msg), loop)

    async def broadcast_binary(self, data: bytes) -> None:
        """Рассылает бинарный фрейм всем подключённым клиентам (async)."""
        if not self._connections:
            return
        dead = []
        async with self._get_async_lock():
            connections = list(self._connections)
        for ws in connections:
            try:
                await ws.send_bytes(data)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._get_async_lock():
                for ws in dead:
                    try:
                        self._connections.remove(ws)
                    except ValueError:
                        pass

    def broadcast_binary_sync(self, data: bytes) -> None:
        """Thread-safe бинарный broadcast из любого потока."""
        loop = self._loop
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast_binary(data), loop)

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Сохраняет ссылку на event loop для broadcast_sync."""
        self._loop = loop

    def register_menu_callback(self, action_id: str, fn: Any) -> None:
        self._menu_callbacks[action_id] = fn

    def clear_menu_callbacks(self) -> None:
        self._menu_callbacks.clear()

    async def summon(self, ws: WebSocket) -> None:
        """Делает ws активным рендерером, отправляет dismissed всем остальным."""
        async with self._get_async_lock():
            previous = self._active_ws
            self._active_ws = ws

        # Уведомляем вытесненных клиентов
        dead = []
        async with self._get_async_lock():
            others = [c for c in self._connections if c is not ws]
        for other in others:
            try:
                await other.send_text(json.dumps({"type": "dismissed"}))
            except Exception:
                dead.append(other)

        # Подтверждаем новому рендереру
        try:
            await ws.send_text(json.dumps({"type": "summoned"}))
        except Exception:
            pass

        if dead:
            async with self._get_async_lock():
                for d in dead:
                    try:
                        self._connections.remove(d)
                    except ValueError:
                        pass

        log.debug(f"[ws] summoned: new active renderer, dismissed {len(others)} client(s)")

    def fire_menu_action(self, action_id: str) -> None:
        fn = self._menu_callbacks.get(action_id)
        if fn:
            try:
                fn()
            except Exception as e:
                log.debug(f"[ws] menu action error: {e}")

    @property
    def connected_count(self) -> int:
        """Приблизительное количество подключений (CPython GIL делает len() атомарным)."""
        return len(self._connections)


# Глобальный менеджер — устанавливается из backend.py / app_combined.py
_manager: Optional[WSConnectionManager] = None
_app_ref: Any = None  # ссылка на BackendApp


def get_manager() -> Optional[WSConnectionManager]:
    return _manager


def broadcast(msg: dict) -> None:
    """Публичная функция — рассылает сообщение из любого потока."""
    if _manager:
        _manager.broadcast_sync(msg)


def create_fastapi_app(manager: WSConnectionManager, app_ref: Any = None) -> "FastAPI":
    """Создаёт FastAPI приложение с WebSocket endpoint и REST API."""
    if not _FASTAPI_AVAILABLE:
        raise RuntimeError("FastAPI не установлен")

    # Wire up flush callback so pending speaks fire on frontend disconnect
    if app_ref and hasattr(app_ref, "_flush_pending_speaks"):
        manager._on_all_disconnected = app_ref._flush_pending_speaks

    fa = FastAPI(title="Yuki Backend", version="1.0")
    fa.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @fa.on_event("startup")
    async def _on_startup():
        loop = asyncio.get_running_loop()
        # Передаём loop в WS manager (для broadcast_sync из других потоков)
        manager.set_loop(loop)
        # Передаём loop в scheduler BackendApp (для call_soon_threadsafe)
        if app_ref is not None:
            sched = getattr(app_ref, "_sched_impl", None) or getattr(app_ref, "_sched", None)
            if sched is not None and hasattr(sched, "set_loop"):
                sched.set_loop(loop)

    @fa.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await manager.connect(ws)
        try:
            # Отправляем state_sync + capabilities при подключении
            if app_ref is not None:
                sync_msg = _build_state_sync(app_ref)
                await ws.send_text(json.dumps(sync_msg, ensure_ascii=False))
                zones_msg = _build_touch_zones(app_ref)
                if zones_msg:
                    await ws.send_text(json.dumps(zones_msg, ensure_ascii=False))
                caps_msg = _build_capabilities(app_ref)
                await ws.send_text(json.dumps(caps_msg, ensure_ascii=False))
                # Сообщаем клиенту его статус рендерера
                is_active = manager._active_ws is ws
                status_msg = {"type": "summoned" if is_active else "dismissed"}
                await ws.send_text(json.dumps(status_msg))

            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                # Обрабатываем асинхронно — нет deadlock'а при broadcast
                await _handle_frontend_message_async(msg, app_ref, manager, ws)
        except WebSocketDisconnect:
            pass
        finally:
            await manager.disconnect(ws)

    @fa.get("/api/status")
    async def status():
        return {"status": "ok", "clients": manager.connected_count}

    @fa.get("/api/mods")
    async def list_mods():
        if app_ref is None:
            return {"mods": []}
        try:
            from services.mod_manager import get_mod_manager
            mm = get_mod_manager()
            if mm:
                return {"mods": [
                    {"name": name, "enabled": s.enabled, "loaded": s.loaded,
                     "error": s.error, "reload_count": s.reload_count}
                    for name, s in mm.get_all().items()
                ]}
        except Exception:
            pass
        return {"mods": []}

    @fa.post("/api/mods/{name}/reload")
    async def reload_mod(name: str):
        if app_ref is None:
            return {"ok": False}
        try:
            from services.mod_manager import get_mod_manager
            mm = get_mod_manager()
            if mm:
                mm.reload_all()
                # Перешлём обновлённые capabilities всем фронтендам
                caps_msg = _build_capabilities(app_ref)
                await manager.broadcast(caps_msg)
                return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}
        return {"ok": False}

    return fa


def _build_state_sync(app) -> dict:
    return {
        "type": "state_sync",
        "away": getattr(app, "_away", False),
        "sleeping": getattr(app, "_sleeping", False),
        "pomo_running": getattr(app, "_pomo_running", False),
        "pomo_phase": getattr(app, "_pomo_phase", "idle"),
        "pomo_remaining": getattr(app, "_pomo_remaining", 0),
        "emotion": getattr(app, "_current_emotion", "neutral"),
        "shy": getattr(app, "_current_shy", "not shy"),
    }


def _build_capabilities(app) -> dict:
    """Возвращает capabilities message для frontend."""
    hooks = []
    if hasattr(app, "get_frontend_capabilities"):
        try:
            hooks = app.get_frontend_capabilities()
        except Exception:
            pass
    return {"type": "capabilities", "hooks": hooks}


def _build_touch_zones(app) -> Optional[dict]:
    zones = getattr(app, "_mod_touch_zones", [])
    if not zones:
        return None
    return {
        "type": "touch_zones",
        "zones": [
            {"id": i, "y_start": y_start, "y_end": y_end}
            for i, (y_start, y_end, _) in enumerate(zones)
        ],
    }


async def _handle_frontend_message_async(
    msg: dict,
    app: Any,
    manager: WSConnectionManager,
    ws: Any = None,
) -> None:
    """Обрабатывает сообщения от frontend-клиента (async — нет deadlock при broadcast)."""
    if app is None:
        return
    msg_type = msg.get("type")

    if msg_type == "ping":
        await manager.broadcast({"type": "pong"})
        return

    if msg_type == "summon":
        if ws is not None:
            await manager.summon(ws)
            # После смены рендерера синхронизируем состояние
            if app is not None:
                sync_msg = _build_state_sync(app)
                try:
                    await ws.send_text(json.dumps(sync_msg, ensure_ascii=False))
                except Exception:
                    pass
                caps_msg = _build_capabilities(app)
                try:
                    await ws.send_text(json.dumps(caps_msg, ensure_ascii=False))
                except Exception:
                    pass
        return

    if msg_type == "touch":
        zone = msg.get("zone", "")
        ticks = msg.get("ticks", 1)
        _dispatch_touch(app, zone, ticks)

    elif msg_type == "click":
        _safe_call(app, "_on_click_from_ws")

    elif msg_type == "right_click":
        await _dispatch_right_click_async(app, manager)

    elif msg_type == "hover_enter":
        _safe_call(app, "_on_hover_enter_from_ws")

    elif msg_type == "hover_leave":
        _safe_call(app, "_on_hover_leave_from_ws")

    elif msg_type == "dialogue_submit":
        text = msg.get("text", "")
        if text:
            _safe_call(app, "_on_dialogue_submit_text", text)

    elif msg_type == "dialogue_cancel":
        _safe_call(app, "_dialogue_cancel")

    elif msg_type == "menu_action":
        action_id = msg.get("action_id", "")
        if action_id:
            manager.fire_menu_action(action_id)

    elif msg_type == "speak_end":
        speak_id = msg.get("speak_id", "")
        if speak_id and app:
            sid = speak_id
            app.root.after(0, lambda: app._on_speak_end(sid))

    elif msg_type == "audio_ptt":
        wav_b64 = msg.get("wav_b64", "")
        dur = float(msg.get("duration_sec", 0))
        if wav_b64 and app:
            app._on_audio_ptt(wav_b64, dur)

    elif msg_type == "context_update":
        if app:
            app._on_context_update(
                msg.get("title", ""),
                msg.get("exe", ""),
                int(msg.get("minutes", 0)),
            )


def _dispatch_touch(app, zone: str, ticks: int = 1) -> None:
    """Диспетчер touch событий с учётом mod-зон."""
    handler = getattr(app, "_trigger_touch_from_ws", None)
    if handler:
        handler(zone, ticks)


async def _dispatch_right_click_async(
    app: Any,
    manager: WSConnectionManager,
) -> None:
    """Обрабатывает правый клик — собирает menu items из модов и рассылает (async)."""
    try:
        from core.mods_loader import FakeMenu
    except ImportError:
        return

    fake_menu = FakeMenu()
    manager.clear_menu_callbacks()

    # Встроенные пункты меню
    built_in = [
        {"label": "💤 Отошёл / Вернулся", "action_id": "_builtin_away_toggle"},
        {"label": "🍅 Помодоро", "action_id": "_builtin_pomo_start"},
        {"label": "⏸ Пауза помодоро", "action_id": "_builtin_pomo_pause"},
        {"label": "⏹ Стоп помодоро", "action_id": "_builtin_pomo_stop"},
        {"type": "separator"},
        {"label": "🔧 Менеджер модов", "action_id": "_builtin_mods_manager"},
    ]
    for item in built_in:
        if item.get("type") == "separator":
            continue
        action_id = item["action_id"]
        manager.register_menu_callback(
            action_id, lambda aid=action_id: _builtin_action(app, aid)
        )

    # Пункты от модов
    hook_registry = getattr(app, "_hook_registry", None)
    if hook_registry:
        hook_registry.fire("right_click_menu", menu=fake_menu)

    for action_id, fn in fake_menu.get_callbacks().items():
        manager.register_menu_callback(action_id, fn)

    all_items = built_in + fake_menu.get_items()
    await manager.broadcast({"type": "menu_items", "items": all_items})


def _builtin_action(app, action_id: str) -> None:
    if action_id == "_builtin_away_toggle":
        if getattr(app, "_away", False):
            _safe_call(app, "_set_back")
        else:
            _safe_call(app, "_set_away", "menu")
    elif action_id == "_builtin_pomo_start":
        _safe_call(app, "_start_pomo")
    elif action_id == "_builtin_pomo_pause":
        _safe_call(app, "_pomo_pause_toggle")
    elif action_id == "_builtin_pomo_stop":
        _safe_call(app, "_pomo_stop")
    elif action_id == "_builtin_mods_manager":
        _safe_call(app, "open_mods_manager")


def _safe_call(app, method: str, *args) -> None:
    fn = getattr(app, method, None)
    if fn:
        try:
            fn(*args)
        except Exception as e:
            log.debug(f"[ws] {method} error: {e}")


