# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for Yuki thin launchers.
Uses runpy to avoid bundling app code — all app logic lives in lib/.
Hidden imports cover the full stdlib chain that runpy hides from analysis.
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent  # project root

# All stdlib modules that the app's import chain needs but PyInstaller misses
# because runpy hides transitive imports from static analysis.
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
    "readline", "rlcompleter",
    "encodings", "encodings.utf_8", "encodings.utf_16",
    "encodings.cp1251", "encodings.cp1252", "encodings.ascii",
    "encodings.latin_1",
    # --- sqlite (telegram uses it) ---
    "sqlite3", "sqlite3.dbapi2",
    # --- audio (ears.ymf) ---
    "wave", "audioop", "sunau", "aifc", "chunk",
    "sndhdr", "ossaudiodev",
]

# -----------------------------------------------------------------------
# Yuki.exe
# -----------------------------------------------------------------------
yuki_a = Analysis(
    [str(ROOT / "scripts" / "launcher_yuki.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=STDLIB_HIDDEN,
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": "no"}},
    runtime_hooks=[],
    excludes=["torch", "torchaudio", "onnxruntime", "tensorflow",
              "pandas", "matplotlib", "PIL._imaging"],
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
# YukiConfigurer.exe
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
# YukiModManager.exe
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
