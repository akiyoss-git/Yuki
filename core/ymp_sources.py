"""
Yuki Mod Protocol (YMP) — Готовые источники данных.

Источники:
- WebhookSource — HTTP webhook для внешних событий
- WebSocketSource — WebSocket подключения
- FileWatchSource — мониторинг файлов
- ClipboardSource — буфер обмена
- SystemEventSource — системные события Windows
- SerialSource — последовательный порт (COM)
"""

from __future__ import annotations

import json
import threading
import time
from abc import abstractmethod
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core import log
from core.ymp_protocol import YMPSource, PollingSource  # re-export for mods

# ---------------------------------------------------------------------------
# Webhook Source
# ---------------------------------------------------------------------------

class WebhookSource(YMPSource):
    """
    HTTP webhook для внешних событий.
    
    Пример использования:
        webhook = WebhookSource(port=8765)
        api.create_source("webhook", webhook)
        
        @api.on("webhook_request")
        def on_request(method, path, body):
            if path == "/notify":
                api.show_phrase(body.get("message", ""), "pleased")
    """
    
    def __init__(self, port: int = 8765, host: str = "localhost", name: str = ""):
        super().__init__(name or f"Webhook-{port}")
        self.port = port
        self.host = host
        self._server: Optional[Any] = None
        self._server_thread: Optional[threading.Thread] = None
    
    def _run_server(self) -> None:
        """Запускает HTTP сервер."""
        from http.server import HTTPServer, BaseHTTPRequestHandler
        
        source = self  # closure
        
        class WebhookHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                # Подавляем стандартные логи
                pass
            
            def _handle_request(self, method: str):
                path = self.path
                content_length = int(self.headers.get('Content-Length', 0))
                body = {}
                
                if content_length > 0:
                    raw_body = self.rfile.read(content_length)
                    try:
                        body = json.loads(raw_body.decode('utf-8'))
                    except Exception:
                        body = {"raw": raw_body.decode('utf-8')}
                
                # Триггерим хук
                source.trigger("webhook_request", method, path, body)
                
                # Ответ
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps({"status": "ok"}).encode())
            
            def do_GET(self):
                self._handle_request("GET")
            
            def do_POST(self):
                self._handle_request("POST")
            
            def do_PUT(self):
                self._handle_request("PUT")
            
            def do_DELETE(self):
                self._handle_request("DELETE")
        
        try:
            server = HTTPServer((self.host, self.port), WebhookHandler)
            self._server = server
            log.debug(f"[ymp.webhook] {self.name}: запущен на {self.host}:{self.port}")
            server.serve_forever()
        except Exception as e:
            log.debug(f"[ymp.webhook] {self.name}: ошибка сервера: {e}")
    
    def start(self) -> bool:
        if self._running:
            return False
        
        self._running = True
        self._server_thread = threading.Thread(
            target=self._run_server,
            daemon=True,
            name=f"YMP-Webhook-{self.port}"
        )
        self._server_thread.start()
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._server:
            self._server.shutdown()
        if self._server_thread:
            self._server_thread.join(timeout=2)
        log.debug(f"[ymp.webhook] {self.name}: остановлен")


# ---------------------------------------------------------------------------
# WebSocket Source
# ---------------------------------------------------------------------------

class WebSocketSource(YMPSource):
    """
    WebSocket клиент для подключений к внешним серверам.
    
    Требует: pip install websocket-client
    
    Пример:
        ws = WebSocketSource("ws://localhost:8765/events")
        api.create_source("websocket", ws)
        
        @api.on("websocket_message")
        def on_message(data):
            api.show_phrase(str(data), "surprised")
    """
    
    def __init__(self, url: str, name: str = ""):
        super().__init__(name or "WebSocket")
        self.url = url
        self._ws: Optional[Any] = None
        self._ws_thread: Optional[threading.Thread] = None
        
        try:
            import websocket
            self.websocket = websocket
        except ImportError:
            self.websocket = None
            log.debug("[ymp.websocket] websocket-client не установлен")
    
    def _run_client(self) -> None:
        """Запускает WebSocket клиент."""
        if not self.websocket:
            return
        
        def on_message(ws, message):
            try:
                data = json.loads(message)
            except Exception:
                data = message
            self.trigger("websocket_message", data)
        
        def on_error(ws, error):
            log.debug(f"[ymp.websocket] {self.name}: ошибка: {error}")
        
        def on_close(ws, close_status_code, close_msg):
            log.debug(f"[ymp.websocket] {self.name}: закрыто")
            self._running = False
        
        def on_open(ws):
            log.debug(f"[ymp.websocket] {self.name}: подключено к {self.url}")
        
        try:
            self._ws = self.websocket.WebSocketApp(
                self.url,
                on_open=on_open,
                on_message=on_message,
                on_error=on_error,
                on_close=on_close,
            )
            self._ws.run_forever()
        except Exception as e:
            log.debug(f"[ymp.websocket] {self.name}: ошибка: {e}")
    
    def start(self) -> bool:
        if not self.websocket:
            return False
        
        if self._running:
            return False
        
        self._running = True
        self._ws_thread = threading.Thread(
            target=self._run_client,
            daemon=True,
            name=f"YMP-WebSocket-{self.url}"
        )
        self._ws_thread.start()
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._ws:
            self._ws.close()
        if self._ws_thread:
            self._ws_thread.join(timeout=2)
        log.debug(f"[ymp.websocket] {self.name}: остановлен")
    
    def send(self, data: Any) -> None:
        """Отправляет данные в WebSocket."""
        if self._ws and self.websocket:
            if isinstance(data, (dict, list)):
                self._ws.send(json.dumps(data))
            else:
                self._ws.send(str(data))


# ---------------------------------------------------------------------------
# File Watch Source
# ---------------------------------------------------------------------------

class FileWatchSource(YMPSource):
    """
    Мониторинг файлов/папок на изменения.
    
    Требует: pip install watchdog
    
    Пример:
        watcher = FileWatchSource(["mods/"])
        api.create_source("filewatch", watcher)
        
        @api.on("file_created")
        def on_file_created(path):
            api.show_phrase(f"Новый файл: {path}", "surprised")
    """
    
    def __init__(self, paths: List[str], name: str = ""):
        super().__init__(name or "FileWatch")
        self.paths = [Path(p) for p in paths]
        self._observer: Optional[Any] = None
        
        try:
            from watchdog.observers import Observer
            from watchdog.events import FileSystemEventHandler
            self.Observer = Observer
            self.FileSystemEventHandler = FileSystemEventHandler
        except ImportError:
            self.Observer = None
            log.debug("[ymp.filewatch] watchdog не установлен")
    
    def _create_handler(self) -> Any:
        """Создаёт обработчик событий."""
        source = self
        
        class Handler(self.FileSystemEventHandler):
            def on_created(self, event):
                if not event.is_directory:
                    source.trigger("file_created", event.src_path)
            
            def on_modified(self, event):
                if not event.is_directory:
                    source.trigger("file_modified", event.src_path)
            
            def on_deleted(self, event):
                if not event.is_directory:
                    source.trigger("file_deleted", event.src_path)
            
            def on_moved(self, event):
                if not event.is_directory:
                    source.trigger("file_moved", event.src_path, event.dest_path)
        
        return Handler()
    
    def start(self) -> bool:
        if not self.Observer:
            return False
        
        if self._running:
            return False
        
        self._observer = self.Observer()
        
        for path in self.paths:
            if path.exists():
                self._observer.schedule(self._create_handler(), str(path), recursive=False)
        
        self._observer.start()
        self._running = True
        log.debug(f"[ymp.filewatch] {self.name}: запущен для {len(self.paths)} путей")
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=2)
        log.debug(f"[ymp.filewatch] {self.name}: остановлен")


# ---------------------------------------------------------------------------
# Clipboard Source
# ---------------------------------------------------------------------------

class ClipboardSource(YMPSource):
    """
    Мониторинг буфера обмена.
    
    Пример:
        clipboard = ClipboardSource(poll_interval=1.0)
        api.create_source("clipboard", clipboard)
        
        @api.on("clipboard_change")
        def on_clipboard_change(text):
            api.show_phrase(f"Скопировано: {text[:50]}...", "deadpan")
    """
    
    def __init__(self, poll_interval: float = 1.0, name: str = ""):
        super().__init__(name or "Clipboard")
        self.poll_interval = poll_interval
        self._last_content: str = ""
        self._poll_thread: Optional[threading.Thread] = None
    
    def _get_clipboard(self) -> str:
        """Получает содержимое буфера обмена."""
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
            content = root.clipboard_get()
            root.destroy()
            return content
        except Exception:
            return ""
    
    def _poll_loop(self) -> None:
        """Цикл опроса буфера."""
        while self._running:
            try:
                content = self._get_clipboard()
                if content and content != self._last_content:
                    self._last_content = content
                    self.trigger("clipboard_change", content)
            except Exception as e:
                log.debug(f"[ymp.clipboard] ошибка: {e}")
            
            time.sleep(self.poll_interval)
    
    def start(self) -> bool:
        if self._running:
            return False
        
        self._running = True
        self._poll_thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name="YMP-Clipboard"
        )
        self._poll_thread.start()
        log.debug(f"[ymp.clipboard] {self.name}: запущен")
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._poll_thread:
            self._poll_thread.join(timeout=2)
        log.debug(f"[ymp.clipboard] {self.name}: остановлен")


# ---------------------------------------------------------------------------
# System Event Source (Windows)
# ---------------------------------------------------------------------------

class SystemEventSource(YMPSource):
    """
    Системные события Windows.
    
    - focus_change: смена активного окна
    - volume_change: изменение громкости
    - power_event: события питания
    
    Пример:
        sys_events = SystemEventSource()
        api.create_source("system", sys_events)
        
        @api.on("focus_change")
        def on_focus_change(app_name):
            api.show_phrase(f"Переключился на {app_name}?", "deadpan")
    """
    
    def __init__(self, name: str = ""):
        super().__init__(name or "SystemEvents")
        self._hook_thread: Optional[threading.Thread] = None
    
    def _install_hooks(self) -> None:
        """Устанавливает хуки Windows."""
        import ctypes
        from ctypes import wintypes
        
        # Простая реализация через polling
        last_window = None
        
        while self._running:
            try:
                # Получаем активное окно
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                if hwnd:
                    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
                        title = buf.value
                        
                        # Получаем имя процесса
                        pid = wintypes.DWORD()
                        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                        
                        import psutil
                        try:
                            proc = psutil.Process(pid.value)
                            app_name = proc.name()
                        except Exception:
                            app_name = f"Unknown ({hwnd})"
                        
                        if title != last_window:
                            last_window = title
                            self.trigger("focus_change", app_name, title)
                
            except Exception as e:
                log.debug(f"[ymp.system] ошибка: {e}")
            
            time.sleep(0.5)
    
    def start(self) -> bool:
        if self._running:
            return False
        
        self._running = True
        self._hook_thread = threading.Thread(
            target=self._install_hooks,
            daemon=True,
            name="YMP-SystemEvents"
        )
        self._hook_thread.start()
        log.debug(f"[ymp.system] {self.name}: запущен")
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._hook_thread:
            self._hook_thread.join(timeout=2)
        log.debug(f"[ymp.system] {self.name}: остановлен")


# ---------------------------------------------------------------------------
# Factory function
# ---------------------------------------------------------------------------

def create_source(source_type: str, **kwargs) -> YMPSource:
    """
    Фабрика источников.
    
    Args:
        source_type: Тип источника
        **kwargs: Аргументы для источника
    
    Returns:
        Экземпляр источника
    
    Пример:
        source = create_source("webhook", port=8765)
        source = create_source("websocket", url="ws://localhost:8765")
        source = create_source("filewatch", paths=["mods/"])
    """
    sources = {
        "webhook": WebhookSource,
        "websocket": WebSocketSource,
        "filewatch": FileWatchSource,
        "clipboard": ClipboardSource,
        "system": SystemEventSource,
    }
    
    if source_type not in sources:
        raise ValueError(f"Unknown source type: {source_type}")
    
    return sources[source_type](**kwargs)
