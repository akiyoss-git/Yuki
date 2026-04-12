"""
app_combined.py — запускает backend и Windows frontend в одном процессе.

BackendApp + uvicorn работает в background asyncio thread.
FrontendApp (Tkinter) работает в main thread (требование Windows).

Использование:
    python app_combined.py               # localhost:7532
    python app_combined.py --port 8765

Альтернатива (раздельный запуск):
    python backend.py --port 7532
    python frontend.py ws://localhost:7532/ws
"""
import argparse
import asyncio
import logging
import os
import sys
import threading
import time
from pathlib import Path

def _fix_dll_path():
    _venv = Path(sys.executable).parent.parent
    _dirs = [
        _venv / "Lib" / "site-packages" / "torch" / "lib",
        _venv / "Lib" / "site-packages" / "onnxruntime" / "capi",
        Path(sys.executable).parent,
    ]
    extra = os.pathsep.join(str(d) for d in _dirs if d.exists())
    if extra:
        os.environ["PATH"] = extra + os.pathsep + os.environ.get("PATH", "")
    for d in _dirs:
        if d.exists():
            try:
                os.add_dll_directory(str(d))
            except Exception:
                pass

if not getattr(sys, "frozen", False):
    _fix_dll_path()

logging.basicConfig(level=logging.DEBUG,
                    format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger("yuki.combined")


def _start_backend_thread(port: int) -> threading.Event:
    """Запускает BackendApp + uvicorn в background thread. Возвращает event 'ready'."""
    ready = threading.Event()

    def _run():
        try:
            import uvicorn
        except ImportError:
            log.error("uvicorn не установлен: pip install fastapi uvicorn websockets")
            ready.set()
            return

        from server.app import WSConnectionManager, create_fastapi_app
        from server.backend_app import BackendApp
        import server.app as _server_app

        manager = WSConnectionManager()
        app = BackendApp(ws_hub=manager)
        _server_app._manager = manager
        _server_app._app_ref = app

        fa = create_fastapi_app(manager, app_ref=app)

        async def _serve():
            config = uvicorn.Config(fa, host="0.0.0.0", port=port,
                                    loop="asyncio", log_level="warning")
            server = uvicorn.Server(config)
            # Сигналим что backend готов примерно через 1 секунду после запуска
            asyncio.get_event_loop().call_later(1.0, ready.set)
            await server.serve()

        asyncio.run(_serve())

    t = threading.Thread(target=_run, daemon=True, name="yuki-backend")
    t.start()
    return ready


def main(port: int = 7532) -> None:
    from services import tts
    tts.start()

    log.info(f"[combined] Запуск backend на порту {port}...")
    ready = _start_backend_thread(port)

    # Ждём пока backend поднимется (максимум 5 секунд)
    ready.wait(timeout=5.0)

    ws_url = f"ws://localhost:{port}/ws"
    log.info(f"[combined] Запуск frontend → {ws_url}")

    from client.frontend_app import run_frontend
    run_frontend(ws_url=ws_url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Yuki Combined Mode")
    parser.add_argument("--port", type=int, default=7532)
    args = parser.parse_args()
    main(port=args.port)
