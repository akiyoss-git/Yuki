"""
Thin launcher for YukiModManager.exe.
Adds lib/ and lib/site-packages/ to sys.path, then loads mod_manager_app at runtime.
"""
import runpy
import sys
from pathlib import Path

base = Path(sys.executable).parent
sys.path.insert(0, str(base / "lib" / "site-packages"))
sys.path.insert(0, str(base / "lib"))

runpy.run_module("mod_manager_app", run_name="__main__", alter_sys=True)
