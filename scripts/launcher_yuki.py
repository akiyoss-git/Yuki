"""
Thin launcher for Yuki.exe.
Adds lib/ and lib/site-packages/ to sys.path, then loads main at runtime.
PyInstaller sees only stdlib imports — all app code stays in lib/.
"""
import runpy
import sys
from pathlib import Path

base = Path(sys.executable).parent
sys.path[:0] = [str(base / "lib"), str(base / "lib" / "site-packages")]

runpy.run_module("main", run_name="__main__", alter_sys=True)
