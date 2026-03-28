import os
import sys
from pathlib import Path

# pythonw.exe не добавляет site-packages в DLL search path.
# torch и onnxruntime не могут найти свои .dll без явного указания.
# Вызываем до любых импортов — иначе DLL уже будут загружены с ошибкой.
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

if not getattr(__import__("sys"), "frozen", False):
    _fix_dll_path()

from app import MascotApp
from services import tts

if __name__ == "__main__":
    tts.start()
    app = MascotApp()
    app.run()
