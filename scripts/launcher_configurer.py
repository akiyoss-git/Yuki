"""
Thin launcher for YukiConfigurer.exe.
Adds lib/ and lib/site-packages/ to sys.path, then loads configurer at runtime.
"""
import runpy
import sys
from pathlib import Path

base = Path(sys.executable).parent
sys.path.insert(0, str(base / "lib" / "site-packages"))
sys.path.insert(0, str(base / "lib"))

runpy.run_module("configurer", run_name="__main__", alter_sys=True)
