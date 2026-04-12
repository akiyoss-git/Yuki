"""
WebSocket клиент для Yuki frontend.

Подключается к backend'у (ws://host:port/ws), принимает события,
шлёт действия пользователя. Авто-реконнект при разрыве.

Используется из FrontendApp и (в будущем) Android.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable, Optional

log = logging.getLogger("yuki.client")

try:
    import websocket as _ws_lib  # websocket-client
    _WS_AVAILABLE = True
except ImportError:
    _WS_AVAILABLE = False
    log.warning("[client] websocket-client не установлен. "
                "Установите: pip install websocket-client")


class WSClient:
    """
    WebSocket клиент с авто-реконнектом.

    Пример:
        client = WSClient("ws://localhost:7532/ws", on_message=handle)
        client.start()
        client.send({"type": "ping"})
        client.stop()
    """

    def __init__(
        self,
        url: str,
        on_message: Callable[[dict], None],
        on_connect: Optional[Callable] = None,
        on_disconnect: Optional[Callable] = None,
        on_binary: Optional[Callable[[bytes], None]] = None,
        reconnect_delay: float = 3.0,
        max_reconnect_delay: float = 60.0,
        ping_interval: float = 30.0,
    ) -> None:
        self.url = url
        self._on_message = on_message
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        self._on_binary = on_binary
        self._reconnect_delay = reconnect_delay
        self._max_reconnect_delay = max_reconnect_delay
        self._ping_interval = ping_interval

        self._ws: Any = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._connected = False
        self._send_lock = threading.Lock()

    @property
    def connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True, name="yuki-ws-client"
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._ws:
            try:
                self._ws.close()
            except Exception:
                pass
        self._connected = False

    def send(self, msg: dict) -> bool:
        """Отправить JSON-сообщение. Возвращает False если не подключены."""
        if not self._connected or self._ws is None:
            return False
        try:
            with self._send_lock:
                self._ws.send(json.dumps(msg, ensure_ascii=False))
            return True
        except Exception as e:
            log.debug(f"[client] send error: {e}")
            return False

    def send_binary(self, data: bytes) -> bool:
        """Отправить бинарный фрейм. Возвращает False если не подключены."""
        if not self._connected or self._ws is None:
            return False
        try:
            with self._send_lock:
                self._ws.send_binary(data)
            return True
        except Exception as e:
            log.debug(f"[client] send_binary error: {e}")
            return False

    def _run_loop(self) -> None:
        if not _WS_AVAILABLE:
            log.warning("[client] websocket-client не установлен, клиент отключён")
            return

        _MIN_STABLE_SECS = 10.0  # соединение считается стабильным если прожило ≥10s
        delay = self._reconnect_delay
        while self._running:
            t0 = time.monotonic()
            try:
                self._connect_once()
            except Exception as e:
                log.debug(f"[client] connection error: {e}")
            if self._running:
                # Сбрасываем backoff только если соединение было стабильным.
                # Если сервер принял и сразу закрыл — продолжаем нарастание.
                if time.monotonic() - t0 >= _MIN_STABLE_SECS:
                    delay = self._reconnect_delay
                log.debug(f"[client] реконнект через {delay:.1f}s...")
                time.sleep(delay)
                delay = min(delay * 2, self._max_reconnect_delay)

    def _connect_once(self) -> None:
        def _on_open(ws):
            self._connected = True
            log.debug(f"[client] подключён к {self.url}")
            if self._on_connect:
                self._on_connect()

        def _on_message(ws, raw):
            try:
                msg = json.loads(raw)
                self._on_message(msg)
            except json.JSONDecodeError as e:
                log.debug(f"[client] bad JSON: {e}")
            except Exception as e:
                log.debug(f"[client] message handler error: {e}")

        def _on_error(ws, error):
            log.debug(f"[client] WS error: {error}")

        def _on_close(ws, code, msg):
            self._connected = False
            log.debug(f"[client] отключён (code={code})")
            if self._on_disconnect:
                self._on_disconnect()

        def _on_data(ws, data, data_type, cont):
            """Обрабатывает бинарные фреймы (float32 PCM аудио)."""
            if data_type == _ws_lib.ABNF.OPCODE_BINARY and self._on_binary:
                try:
                    self._on_binary(data)
                except Exception as e:
                    log.debug(f"[client] on_binary error: {e}")

        self._ws = _ws_lib.WebSocketApp(
            self.url,
            on_open=_on_open,
            on_message=_on_message,
            on_error=_on_error,
            on_close=_on_close,
            on_data=_on_data,
        )
        self._ws.run_forever(ping_interval=int(self._ping_interval))
