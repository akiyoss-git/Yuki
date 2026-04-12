"""
backend.py — запускает Юки в headless-режиме (без Tkinter).

Запускает:
  1. FastAPI + WebSocket сервер (порт 7532)
  2. BackendApp — вся логика (LLM, память, Telegram, моды, YMP)

Фронтенды подключаются через:
  ws://localhost:7532/ws  (Windows фронтенд)
  ws://<ip>:7532/ws      (Android в той же сети)

Использование:
    python backend.py                    # порт 7532
    python backend.py --port 8765        # кастомный порт
"""
import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

# Фикс DLL путей для torch/onnxruntime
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

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("yuki.backend")


def main(port: int = 7532) -> None:
    try:
        import uvicorn
        from fastapi import FastAPI
    except ImportError:
        log.error("FastAPI/uvicorn не установлены. Установи: pip install fastapi uvicorn websockets")
        sys.exit(1)

    from services import tts
    tts.start()

    from server.app import WSConnectionManager, create_fastapi_app
    from server.backend_app import BackendApp

    # Создаём WS hub
    manager = WSConnectionManager()

    # Создаём BackendApp с WS hub
    app = BackendApp(ws_hub=manager)

    # Пробрасываем ссылку на BackendApp в server.app для state_sync
    import server.app as _server_app
    _server_app._manager = manager
    _server_app._app_ref = app

    # Создаём FastAPI приложение
    fa = create_fastapi_app(manager, app_ref=app)

    log.info(f"[backend] Запуск Юки backend на порту {port}")
    log.info(f"[backend] WebSocket: ws://0.0.0.0:{port}/ws")
    log.info(f"[backend] REST API:  http://0.0.0.0:{port}/api/status")

    # Запускаем uvicorn (занимает asyncio event loop)
    config = uvicorn.Config(fa, host="0.0.0.0", port=port, loop="asyncio", log_level="warning")
    server = uvicorn.Server(config)

    async def _run():
        await server.serve()

    asyncio.run(_run())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Yuki Backend")
    parser.add_argument("--port", type=int, default=7532)
    args = parser.parse_args()
    main(port=args.port)
