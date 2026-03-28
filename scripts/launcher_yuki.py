"""
Thin launcher for Yuki.exe.
Adds lib/ and lib/site-packages/ to sys.path, then loads mascot at runtime.
PyInstaller sees only stdlib imports — all app code stays in lib/.
"""
import runpy
import sys
from pathlib import Path

base = Path(sys.executable).parent
sys.path.insert(0, str(base / "lib" / "site-packages"))
sys.path.insert(0, str(base / "lib"))

runpy.run_module("mascot", run_name="__main__", alter_sys=True)
