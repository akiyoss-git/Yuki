# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Yuki thin launchers.
Uses runpy to avoid bundling app code — all app logic lives in lib/.
Third-party deps are bundled into Yuki.exe; Configurer/ModManager only need stdlib.
"""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules, collect_data_files

ROOT = Path(SPECPATH).parent  # project root

# ---------------------------------------------------------------------------
# Collect third-party packages for Yuki.exe
# ---------------------------------------------------------------------------

def _collect(*packages):
    datas, binaries, hiddenimports = [], [], []
    for pkg in packages:
        d, b, h = collect_all(pkg)
        datas      += d
        binaries   += b
        hiddenimports += h
    return datas, binaries, hiddenimports

yuki_datas, yuki_binaries, yuki_third_party = _collect(
    "PIL",
    "openai",
    "requests",
    "sounddevice",
    "soundfile",
    "numpy",
    "keyboard",
    "pyttsx3",
    "telegram",
    "watchdog",
)

# pywin32 — pyttsx3 needs win32com, win32api, pywintypes
yuki_third_party += collect_submodules("win32com")
yuki_third_party += collect_submodules("win32api")
yuki_third_party += ["pywintypes", "win32api", "win32con", "win32com",
                      "win32com.client", "win32com.shell"]
yuki_datas += collect_data_files("win32com")

# Stdlib hidden imports (runpy hides transitive imports from static analysis)
STDLIB_HIDDEN = [
    # --- GUI ---
    "tkinter", "tkinter.ttk", "tkinter.messagebox",
    "tkinter.filedialog", "tkinter.simpledialog", "tkinter.colorchooser",
    "tkinter.font", "tkinter.scrolledtext", "tkinter.constants",
    "_tkinter",
    # --- Windows / ctypes ---
    "ctypes", "ctypes.wintypes", "ctypes.util", "ctypes._endian",
    "winreg", "msvcrt", "nt", "_winapi",
    # --- Concurrency ---
    "asyncio", "asyncio.events", "asyncio.tasks", "asyncio.futures",
    "asyncio.streams", "asyncio.subprocess", "asyncio.queues",
    "asyncio.locks", "asyncio.exceptions", "asyncio.runners",
    "asyncio.windows_events", "asyncio.windows_utils",
    "threading", "queue", "multiprocessing", "concurrent.futures",
    "concurrent.futures.thread", "concurrent.futures.process",
    # --- Network / HTTP ---
    "socket", "ssl", "selectors", "select",
    "http", "http.client", "http.server", "http.cookiejar", "http.cookies",
    "urllib", "urllib.request", "urllib.parse", "urllib.error",
    "urllib.response", "urllib.robotparser",
    "email", "email.mime", "email.mime.text", "email.mime.multipart",
    "email.mime.base", "email.mime.application", "email.encoders",
    "email.header", "email.utils", "email.charset", "email.message",
    "email.generator", "email.parser",
    "html", "html.parser", "html.entities",
    "xml", "xml.etree", "xml.etree.ElementTree", "xml.parsers.expat",
    # --- Data / serialization ---
    "json", "json.decoder", "json.encoder",
    "csv", "struct", "pickle", "shelve", "dbm",
    "base64", "binascii", "codecs", "unicodedata",
    "hashlib", "hmac", "secrets",
    "zlib", "gzip", "bz2", "lzma", "zipfile", "tarfile",
    # --- File / OS ---
    "pathlib", "os", "os.path", "shutil", "glob", "fnmatch",
    "tempfile", "stat", "io", "shlex",
    "subprocess", "signal",
    # --- Time ---
    "datetime", "time", "calendar",
    "zoneinfo", "zoneinfo._tzdata",
    # --- Stdlib misc ---
    "importlib", "importlib.util", "importlib.machinery",
    "importlib.metadata", "importlib.resources", "importlib.abc",
    "importlib_metadata", "importlib_resources",
    "runpy", "tomllib",
    "logging", "logging.handlers", "logging.config",
    "traceback", "inspect", "ast", "dis",
    "types", "typing", "typing_extensions",
    "abc", "copy", "weakref", "gc",
    "functools", "itertools", "operator",
    "collections", "collections.abc",
    "dataclasses", "enum", "re",
    "string", "textwrap", "difflib", "pprint",
    "math", "cmath", "decimal", "fractions", "numbers",
    "random", "statistics",
    "uuid", "warnings", "contextlib",
    "sys", "builtins", "site",
    "platform", "locale", "gettext",
    "argparse", "getopt", "configparser",
    "encodings", "encodings.utf_8", "encodings.utf_16",
    "encodings.cp1251", "encodings.cp1252", "encodings.ascii",
    "encodings.latin_1",
    # --- sqlite ---
    "sqlite3", "sqlite3.dbapi2",
    # --- audio ---
    "wave", "audioop", "sunau", "aifc", "chunk",
]

# -----------------------------------------------------------------------
# Yuki.exe — bundles all third-party deps
# -----------------------------------------------------------------------
yuki_a = Analysis(
    [str(ROOT / "scripts" / "launcher_yuki.py")],
    pathex=[str(ROOT)],
    binaries=yuki_binaries,
    datas=yuki_datas,
    hiddenimports=STDLIB_HIDDEN + yuki_third_party,
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": "no"}},
    runtime_hooks=[],
    excludes=["torch", "torchaudio", "onnxruntime", "tensorflow",
              "pandas", "matplotlib", "scipy", "sklearn",
              "huggingface_hub", "transformers", "tokenizers"],
    noarchive=False,
)
yuki_pyz = PYZ(yuki_a.pure)
yuki_exe = EXE(
    yuki_pyz,
    yuki_a.scripts,
    yuki_a.binaries,
    yuki_a.zipfiles,
    yuki_a.datas,
    [],
    name="Yuki",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)

# -----------------------------------------------------------------------
# YukiConfigurer.exe — only tkinter + stdlib
# -----------------------------------------------------------------------
cfg_a = Analysis(
    [str(ROOT / "scripts" / "launcher_configurer.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=STDLIB_HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "torchaudio", "onnxruntime", "tensorflow", "pandas"],
    noarchive=False,
)
cfg_pyz = PYZ(cfg_a.pure)
cfg_exe = EXE(
    cfg_pyz,
    cfg_a.scripts,
    cfg_a.binaries,
    cfg_a.zipfiles,
    cfg_a.datas,
    [],
    name="YukiConfigurer",
    debug=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
)

# -----------------------------------------------------------------------
# YukiModManager.exe — only tkinter + stdlib
# -----------------------------------------------------------------------
mgr_a = Analysis(
    [str(ROOT / "scripts" / "launcher_modmanager.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=STDLIB_HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "torchaudio", "onnxruntime", "tensorflow", "pandas"],
    noarchive=False,
)
mgr_pyz = PYZ(mgr_a.pure)
mgr_exe = EXE(
    mgr_pyz,
    mgr_a.scripts,
    mgr_a.binaries,
    mgr_a.zipfiles,
    mgr_a.datas,
    [],
    name="YukiModManager",
    debug=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
)
