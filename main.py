"""
main.py — точка входа для монолитной Юки (Backend + Frontend в одном процессе).
Никаких вебсокетов, прямое взаимодействие.
"""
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
log = logging.getLogger("yuki.main")

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--windowed", action="store_true", help="Запустить в обычном окне с рамкой")
    parser.add_argument("--demo", action="store_true", help="Посмотреть занятия без запуска сервисов")
    args = parser.parse_args()
    if args.demo:
        from ui.pastime_demo import run
        run()
        return

    import asyncio
    # Создаём event loop для asyncio (нужен для планировщика)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Запускаем TTS сервис (нужен бэкенду)
    from services import tts
    tts.start()

    # Создаём бэкенд
    from server.backend_app import BackendApp
    backend = BackendApp()

    # Прокидываем loop в планировщик, чтобы не было варнингов
    sched = getattr(backend, "_sched_impl", None) or getattr(backend, "_sched", None)
    if sched and hasattr(sched, "set_loop"):
        sched.set_loop(loop)

    # Запускаем asyncio loop в отдельном потоке, чтобы он работал в фоне
    import threading
    t = threading.Thread(target=loop.run_forever, daemon=True, name="yuki-asyncio")
    t.start()

    # Запускаем фронтенд (Tkinter должен быть в главном потоке)
    log.info(f"[main] Запуск монолитной Юки (Windowed={args.windowed})")
    from client.frontend_app import run_frontend
    try:
        run_frontend(backend_app=backend, windowed=args.windowed)
    finally:
        try:
            backend.stop_all_sources()
        finally:
            loop.call_soon_threadsafe(loop.stop)
            t.join(timeout=2)
            if not t.is_alive():
                loop.close()

if __name__ == "__main__":
    main()
