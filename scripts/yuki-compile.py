#!/usr/bin/env python
"""
Yuki Mod Compiler — компилятор модов для Юки.

Использование:
    python scripts/yuki-compile.py my_mod.py              # Компилировать один файл
    python scripts/yuki-compile.py my_mod.py --output mods/  # С указанием папки
    python scripts/yuki-compile.py --all                  # Компилировать все .py в mods/
    python scripts/yuki-compile.py --watch                # Следить за изменениями

Автоматически:
- Копирует .pyc файл в mods/ с расширением .ymf
- Перезагружает модуль если Юки запущена
"""

import argparse
import py_compile
import shutil
import sys
import time
from pathlib import Path
from datetime import datetime

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False

# Пути
PROJECT_ROOT = Path(__file__).parent.parent
MODS_DIR = PROJECT_ROOT / "mods"
DIST_MODS_DIR = PROJECT_ROOT / "dist" / "Yuki" / "mods"


class ModCompiler:
    """Компилятор модов."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose

    def compile(self, py_file: Path, output_dir: Path = None) -> Path:
        """
        Компилирует .py файл в .ymf.

        Args:
            py_file: Путь к .py файлу
            output_dir: Папка для вывода (по умолчанию mods/)

        Returns:
            Путь к .ymf файлу или None если ошибка
        """
        if not py_file.exists():
            print(f"❌ Файл не найден: {py_file}")
            return None

        if py_file.name.startswith("_"):
            if self.verbose:
                print(f"⏭  Пропущен: {py_file.name} (начинается с _)")
            return None

        output_dir = output_dir or MODS_DIR
        ymf_file = output_dir / f"{py_file.stem}.ymf"

        try:
            # Компилируем
            py_compile.compile(str(py_file), cfile=str(ymf_file), optimize=2)

            if self.verbose:
                print(f"✅ {py_file.name} → {ymf_file.name}")

            # Копируем в dist если существует
            dist_ymf = DIST_MODS_DIR / f"{py_file.stem}.ymf"
            if DIST_MODS_DIR.exists():
                shutil.copy2(ymf_file, dist_ymf)
                if self.verbose:
                    print(f"   └─→ скопировано в dist/")

            return ymf_file

        except Exception as e:
            print(f"❌ Ошибка компиляции {py_file.name}: {e}")
            return None

    def compile_all(self, output_dir: Path = None) -> int:
        """
        Компилирует все .py файлы в mods/.

        Returns:
            Количество скомпилированных файлов
        """
        count = 0

        for py_file in MODS_DIR.glob("*.py"):
            if self.compile(py_file, output_dir):
                count += 1

        return count


class ModWatcher(FileSystemEventHandler):
    """Следит за изменениями в mods/ и автоматически компилирует."""

    def __init__(self, compiler: ModCompiler):
        super().__init__()
        self.compiler = compiler
        self.last_modified = {}

    def on_modified(self, event):
        if event.is_directory:
            return

        if event.src_path.endswith(".py"):
            py_file = Path(event.src_path)

            # Debounce - не компилировать слишком часто
            now = time.time()
            if py_file in self.last_modified:
                if now - self.last_modified[py_file] < 1.0:
                    return

            self.last_modified[py_file] = now
            print(f"\n📝 Изменение: {py_file.name}")
            self.compiler.compile(py_file)


def main():
    parser = argparse.ArgumentParser(
        description="Yuki Mod Compiler — компилятор модов для Юки"
    )
    parser.add_argument(
        "file",
        nargs="?",
        type=Path,
        help=".py файл для компиляции"
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Папка для вывода (по умолчанию mods/)"
    )
    parser.add_argument(
        "--all", "-a",
        action="store_true",
        help="Компилировать все .py файлы в mods/"
    )
    parser.add_argument(
        "--watch", "-w",
        action="store_true",
        help="Следить за изменениями и компилировать автоматически"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Подробный вывод"
    )

    args = parser.parse_args()

    compiler = ModCompiler(verbose=args.verbose)

    # --all: компилировать всё
    if args.all:
        print(f"🔨 Компиляция всех модов в {MODS_DIR}...")
        count = compiler.compile_all(args.output)
        print(f"✅ Готово: {count} мод(ов)")
        return 0

    # --watch: следить за изменениями
    if args.watch:
        if not WATCHDOG_AVAILABLE:
            print("❌ watchdog не установлен: pip install watchdog")
            return 1

        print(f"👁  Наблюдение за {MODS_DIR}...")
        print("   Нажмите Ctrl+C для остановки")

        # Сначала компилируем всё
        compiler.compile_all(args.output)

        # Запускаем watcher
        watcher = ModWatcher(compiler)
        observer = Observer()
        observer.schedule(watcher, str(MODS_DIR), recursive=False)
        observer.start()

        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            observer.stop()
            observer.join()
            print("\n👋 Остановлено")
        return 0

    # Один файл
    if args.file:
        if not args.file.exists():
            print(f"❌ Файл не найден: {args.file}")
            return 1

        result = compiler.compile(args.file, args.output)
        return 0 if result else 1

    # Нет аргументов
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
