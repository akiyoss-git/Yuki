"""
build_dist.py — сборка дистрибутива Юки.

Что делает:
  1. Компилирует все .py → .pyc в dist/Yuki/lib/
  2. Копирует assets/, memory/, SOUL.md, SOUL.md.default, yuki.conf
  3. Копирует mods/*.ymf (встроенные моды, компилируя .py если нужно)
  4. Запускает PyInstaller для трёх тонких лаунчеров
  5. Копирует lib/site-packages/ из venv

Использование:
    python scripts/build_dist.py
    python scripts/build_dist.py --skip-pyinstaller   # только lib/ и ресурсы
    python scripts/build_dist.py --skip-site-packages # без копирования venv deps
"""
from __future__ import annotations

import argparse
import compileall
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT      = Path(__file__).parent.parent.resolve()
DIST_ROOT = ROOT / "dist" / "Yuki"
LIB_DIR   = DIST_ROOT / "lib"
MODS_SRC  = ROOT / "mods"
MODS_DEST = DIST_ROOT / "mods"
VENV_SITE = ROOT / "venv" / "Lib" / "site-packages"

# Пакеты приложения (не лаунчеры)
APP_PACKAGES = ["core", "services", "mixins", "ui", "server", "client"]
APP_MODULES  = [
    "config.py",
    "main.py",
    "configurer.py",
    "mod_manager_app.py",
]

# Третьесторонние зависимости, которые нужно включить
REQUIRED_PACKAGES = [
    "openai",
    "pyttsx3",
    "vosk",
    "sounddevice",
    "PIL",          # Pillow
    "telegram",     # python-telegram-bot
    "dotenv",       # python-dotenv
    "watchdog",
    "numpy",
    "httpx",
    "anyio",
    "tomllib",      # stdlib 3.11, но на случай 3.10
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clean(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
        print(f"  cleaned: {path}")


def _compile_py(src: Path, dest: Path) -> None:
    """Компилирует src.py → dest (без .py расширения, обычно .pyc)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".pyc", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        py_compile.compile(str(src), cfile=str(tmp_path), doraise=True)
        shutil.move(str(tmp_path), str(dest))
    except py_compile.PyCompileError as e:
        tmp_path.unlink(missing_ok=True)
        print(f"  WARN: compile error {src.name}: {e}")
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _compile_py_to_ymf(src: Path, dest: Path) -> None:
    """Компилирует .py → .ymf (используется для модов)."""
    _compile_py(src, dest)


def _copy_pyc_tree(src_dir: Path, dest_dir: Path) -> int:
    """
    Рекурсивно компилирует все .py из src_dir в dest_dir как .pyc.
    Возвращает количество скомпилированных файлов.
    """
    count = 0
    for py_file in sorted(src_dir.rglob("*.py")):
        rel = py_file.relative_to(src_dir)
        dest_file = dest_dir / rel.with_suffix(".pyc")
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            _compile_py(py_file, dest_file)
            count += 1
        except Exception as e:
            print(f"  WARN: {rel}: {e}")
    return count


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def step_clean():
    print("\n[1] Очищаем dist/Yuki/ ...")
    _clean(DIST_ROOT)
    DIST_ROOT.mkdir(parents=True, exist_ok=True)


def step_compile_lib():
    print("\n[2] Компилируем lib/ ...")

    # Root-level modules
    for mod_name in APP_MODULES:
        src = ROOT / mod_name
        if not src.exists():
            print(f"  SKIP (not found): {mod_name}")
            continue
        dest = LIB_DIR / src.with_suffix(".pyc").name
        dest.parent.mkdir(parents=True, exist_ok=True)
        _compile_py(src, dest)
        print(f"  {mod_name} -> lib/{dest.name}")

    # Sub-packages
    for pkg in APP_PACKAGES:
        src_dir = ROOT / pkg
        if not src_dir.exists():
            print(f"  SKIP package (not found): {pkg}")
            continue
        count = _copy_pyc_tree(src_dir, LIB_DIR / pkg)
        print(f"  {pkg}/ -> lib/{pkg}/ ({count} files)")


def step_compile_mods():
    print("\n[3] Компилируем mods/ ...")
    MODS_DEST.mkdir(parents=True, exist_ok=True)

    # Already compiled .ymf files — copy as-is
    for f in sorted(MODS_SRC.glob("*.ymf")):
        shutil.copy2(f, MODS_DEST / f.name)
        print(f"  {f.name} (copy)")

    # .py mods — compile to .ymf
    for f in sorted(MODS_SRC.glob("*.py")):
        if f.name.startswith("_"):
            continue
        dest = MODS_DEST / f.with_suffix(".ymf").name
        try:
            _compile_py_to_ymf(f, dest)
            print(f"  {f.name} -> {dest.name}")
        except Exception as e:
            print(f"  WARN: {f.name}: {e}")


def step_copy_assets():
    print("\n[4] Копируем ресурсы ...")

    def _copy_dir(src_name: str, dest_name: str | None = None):
        src = ROOT / src_name
        dest = DIST_ROOT / (dest_name or src_name)
        if not src.exists():
            print(f"  SKIP (not found): {src_name}/")
            return
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".topics.json", ".topics.tmp"))
        print(f"  {src_name}/ -> {dest_name or src_name}/")

    def _copy_file(src_name: str, dest_name: str | None = None):
        src = ROOT / src_name
        dest = DIST_ROOT / (dest_name or src_name)
        if not src.exists():
            print(f"  SKIP (not found): {src_name}")
            return
        shutil.copy2(src, dest)
        print(f"  {src_name}")

    _copy_dir("assets")
    _copy_dir("memory")
    _copy_file("SOUL.md")
    _copy_file("SOUL.md.default")

    # models/ — копируем только нужные (без тяжёлой vosk-model-ru-0.42, ~3.5GB)
    models_src = ROOT / "models"
    models_dest = DIST_ROOT / "models"
    _SKIP_MODELS = {"vosk-model-ru-0.42"}
    if models_src.exists():
        models_dest.mkdir(parents=True, exist_ok=True)
        for item in sorted(models_src.iterdir()):
            if item.name in _SKIP_MODELS:
                print(f"  models/{item.name}/ SKIP (heavy, ~3.5GB — скопируй вручную при необходимости)")
                continue
            dest_item = models_dest / item.name
            if item.is_dir():
                shutil.copytree(item, dest_item)
            else:
                shutil.copy2(item, dest_item)
            size_mb = sum(f.stat().st_size for f in item.rglob("*") if f.is_file()) / 1024 / 1024 if item.is_dir() else item.stat().st_size / 1024 / 1024
            print(f"  models/{item.name} ({size_mb:.0f} MB)")
    _copy_file("yuki.conf")


def step_copy_site_packages():
    print("\n[5] Копируем site-packages из venv ...")
    dest = LIB_DIR / "site-packages"

    if not VENV_SITE.exists():
        print(f"  SKIP: {VENV_SITE} не найден")
        print("  Совет: pip install -r requirements.txt --target lib/site-packages")
        return

    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped = 0

    # Пакеты, которые НЕ нужны в dist (тяжёлые ML-зависимости, dev-тулзы)
    _SKIP_PKGS = {
        # build tools
        "pip", "setuptools", "wheel", "pkg_resources", "_distutils_hack",
        "pyinstaller", "pyinstaller_hooks_contrib", "altgraph", "pefile",
        "pywin32_ctypes",
        # heavy ML (опционально — опустятся при advanced wake word)
        "torch", "torchaudio", "torchaudio-0.12.0+cpu.dist-info",
        "pytorch_lightning", "torchmetrics", "lightning_utilities",
        "onnxruntime",
        # HuggingFace ecosystem
        "huggingface_hub", "tokenizers", "transformers",
        "hf_xet", "safetensors",
        # TensorFlow / Keras
        "tensorflow", "keras", "absl_py", "astunparse", "flatbuffers",
        "gast", "google_pasta", "grpcio", "h5py", "keras_applications",
        "keras_preprocessing", "libclang", "ml_dtypes", "opt_einsum",
        "optree", "protobuf", "sentencepiece",
        # testing / dev
        "pytest",
        # heavy data science (не нужны)
        "pandas", "matplotlib", "scipy",  # scipy нужен только для resample в ears
        "contourpy", "cycler", "fonttools", "kiwisolver",
        "mpmath", "sympy", "networkx",
        # misc
        "__pycache__",
    }

    for pkg in sorted(VENV_SITE.iterdir()):
        # Пропускаем .dist-info / .data директории для пропущенных пакетов
        base_name = pkg.name.split("-")[0].lower().replace("_", "-")
        skip = any(
            pkg.name == s or pkg.name.startswith(s + "-") or pkg.name.startswith(s.replace("-", "_") + "-")
            for s in _SKIP_PKGS
        ) or pkg.name in _SKIP_PKGS
        if skip:
            skipped += 1
            continue
        target = dest / pkg.name
        if pkg.is_dir():
            shutil.copytree(pkg, target, dirs_exist_ok=True)
        else:
            shutil.copy2(pkg, target)
        copied += 1

    print(f"  Скопировано: {copied} пакетов (пропущено: {skipped})")


def step_pyinstaller():
    print("\n[6] Сборка thin launchers через PyInstaller ...")

    spec = ROOT / "scripts" / "yuki.spec"
    if spec.exists():
        # PyInstaller очищает distpath при сборке — собираем во временную папку,
        # затем копируем exe в DIST_ROOT (где уже лежат lib/, assets/ и т.д.)
        exe_tmp = ROOT / "build" / "exes"
        print("  Используем yuki.spec ...")
        cmd = [
            sys.executable, "-m", "PyInstaller",
            f"--distpath={exe_tmp}",
            "--workpath=build/pyinstaller",
            "--noconfirm",
            str(spec),
        ]
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if result.returncode != 0:
            print("  ERROR:")
            print(result.stderr[-2000:] if result.stderr else "(no output)")
            return
        # Копируем exe в финальный dist
        for exe in exe_tmp.glob("*.exe"):
            shutil.copy2(exe, DIST_ROOT / exe.name)
            print(f"  OK: {exe.name} ({exe.stat().st_size // 1024 // 1024} MB)")
        return

    # Fallback — сборка по одному (без spec-файла)
    launchers = [
        ("launcher_yuki.py",        "Yuki"),
        ("launcher_configurer.py",  "YukiConfigurer"),
        ("launcher_modmanager.py",  "YukiModManager"),
    ]

    for src_name, exe_name in launchers:
        src = ROOT / "scripts" / src_name
        if not src.exists():
            print(f"  SKIP (not found): {src_name}")
            continue

        hidden = [
            # tkinter (GUI) — нужен всем трём
            "--hidden-import=tkinter",
            "--hidden-import=tkinter.ttk",
            "--hidden-import=tkinter.messagebox",
            "--hidden-import=tkinter.filedialog",
            "--hidden-import=tkinter.simpledialog",
            "--collect-all=tkinter",
            # runpy сам по себе
            "--hidden-import=runpy",
            # ctypes — Windows API (ctypes.wintypes нужен app.py)
            "--hidden-import=ctypes",
            "--hidden-import=ctypes.wintypes",
            "--hidden-import=ctypes.util",
            # стандартные модули
            "--hidden-import=tomllib",
            "--hidden-import=importlib.machinery",
            "--hidden-import=importlib.util",
            "--hidden-import=importlib.metadata",
            "--hidden-import=asyncio",
            "--hidden-import=threading",
            "--hidden-import=queue",
            "--hidden-import=uuid",
            "--hidden-import=base64",
            "--hidden-import=tempfile",
            "--hidden-import=urllib.request",
            "--hidden-import=urllib.parse",
            "--hidden-import=json",
            "--hidden-import=logging",
            "--hidden-import=email",
            "--hidden-import=email.mime.text",
            "--hidden-import=email.mime.multipart",
            # zoneinfo — нужен python-telegram-bot
            "--hidden-import=zoneinfo",
            "--collect-all=zoneinfo",
            # html / http / xml / ssl — telegram, openai, requests
            "--hidden-import=html",
            "--hidden-import=html.parser",
            "--hidden-import=html.entities",
            "--hidden-import=http",
            "--hidden-import=http.client",
            "--hidden-import=http.cookiejar",
            "--hidden-import=xml",
            "--hidden-import=xml.etree.ElementTree",
            "--hidden-import=xml.parsers.expat",
            "--hidden-import=ssl",
            "--hidden-import=socket",
            "--hidden-import=selectors",
            "--hidden-import=hashlib",
            "--hidden-import=hmac",
            # прочие stdlib
            "--hidden-import=decimal",
            "--hidden-import=struct",
            "--hidden-import=codecs",
            "--hidden-import=unicodedata",
            "--hidden-import=dataclasses",
            "--hidden-import=enum",
            "--hidden-import=typing_extensions",
            "--hidden-import=logging.handlers",
            "--hidden-import=urllib.error",
            "--hidden-import=email.mime.base",
            "--hidden-import=email.encoders",
        ]
        cmd = [
            sys.executable, "-m", "PyInstaller",
            "--onefile",
            "--windowed",         # нет консоли
            f"--name={exe_name}",
            f"--distpath={DIST_ROOT}",
            "--workpath=build/pyinstaller",
            "--specpath=build/pyinstaller",
            "--noconfirm",
            *hidden,
            str(src),
        ]
        print(f"  Building {exe_name}.exe ...")
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)

        if result.returncode == 0:
            print(f"  OK: {exe_name}.exe")
        else:
            print(f"  ERROR: {exe_name}.exe")
            print(result.stderr[-2000:] if result.stderr else "(no output)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Сборка дистрибутива Юки")
    parser.add_argument("--skip-pyinstaller",    action="store_true")
    parser.add_argument("--skip-site-packages",  action="store_true")
    parser.add_argument("--no-clean",            action="store_true",
                        help="Не удалять dist/Yuki/ перед сборкой")
    args = parser.parse_args()

    print("=" * 60)
    print(" YukiBuild — сборка дистрибутива")
    print("=" * 60)
    print(f"  ROOT:  {ROOT}")
    print(f"  DIST:  {DIST_ROOT}")

    if not args.no_clean:
        step_clean()
    else:
        DIST_ROOT.mkdir(parents=True, exist_ok=True)

    step_compile_lib()
    step_compile_mods()
    step_copy_assets()

    if not args.skip_site_packages:
        step_copy_site_packages()

    if not args.skip_pyinstaller:
        step_pyinstaller()

    print("\n" + "=" * 60)
    print(f" Готово: {DIST_ROOT}")
    print("=" * 60)

    # Show summary
    if DIST_ROOT.exists():
        total_size = sum(f.stat().st_size for f in DIST_ROOT.rglob("*") if f.is_file())
        print(f" Размер дистрибутива: {total_size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
