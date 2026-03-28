#!/usr/bin/env python
"""
YMP Install — установка зависимостей для модулей Юки.

Использование:
    python scripts/ymp-install.py --check     # Проверить что нужно
    python scripts/ymp-install.py --all       # Установить всё
    python scripts/ymp-install.py --list      # Показать все модули
    python scripts/ymp-install.py my_mod.py   # Установить для модуля

Примеры:
    # Проверить какие модули требуют зависимости
    python scripts/ymp-install.py --check
    
    # Установить все недостающие зависимости
    python scripts/ymp-install.py --all
    
    # Установить зависимости для конкретного модуля
    python scripts/ymp-install.py weather_mod.py
    
    # Установить с флагом upgrade
    python scripts/ymp-install.py --all --upgrade
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

# Путь к папке проекта
PROJECT_ROOT = Path(__file__).parent.parent
MODS_DIR = PROJECT_ROOT / "mods"
MISSING_DEPS_FILE = MODS_DIR / ".missing_deps.json"

# Добавляем проект в sys.path для импорта
sys.path.insert(0, str(PROJECT_ROOT))


def load_missing_deps() -> dict:
    """Загружает недостающие зависимости из файла."""
    if not MISSING_DEPS_FILE.exists():
        return {}
    
    try:
        data = json.loads(MISSING_DEPS_FILE.read_text(encoding='utf-8'))
        return data.get("missing", {})
    except Exception as e:
        print(f"⚠️  Ошибка чтения {MISSING_DEPS_FILE}: {e}")
        return {}


def save_missing_deps(data: dict) -> None:
    """Сохраняет недостающие зависимости в файл."""
    try:
        MISSING_DEPS_FILE.write_text(
            json.dumps({"missing": data}, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
    except Exception as e:
        print(f"⚠️  Ошибка сохранения: {e}")


def install_packages(packages: list[str], upgrade: bool = False) -> bool:
    """
    Устанавливает пакеты через pip.
    
    Args:
        packages: Список пакетов для установки
        upgrade: Обновлять ли существующие пакеты
    
    Returns:
        True если успешно
    """
    if not packages:
        return True
    
    cmd = [sys.executable, "-m", "pip", "install"]
    
    if upgrade:
        cmd.append("--upgrade")
    
    cmd.extend(packages)
    
    print(f"📦 Установка: {', '.join(packages)}")
    
    try:
        result = subprocess.run(cmd, check=True, capture_output=False)
        return result.returncode == 0
    except subprocess.CalledProcessError as e:
        print(f"❌ Ошибка установки: {e}")
        return False
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        return False


def check_mod_metadata(mod_path: Path) -> tuple[list[str], list[str]]:
    """
    Проверяет метаданные модуля.
    
    Returns:
        (required, optional) — списки зависимостей
    """
    from core.ymp_metadata import ModMetadata
    
    if not mod_path.exists():
        return [], []
    
    metadata = ModMetadata(mod_path)
    return metadata.requires, metadata.optional


def cmd_check(args) -> int:
    """Проверяет какие модули требуют зависимости."""
    missing = load_missing_deps()
    
    if not missing:
        print("✅ Все зависимости установлены")
        return 0
    
    print(f"❌ Требуются зависимости для {len(missing)} модулей:\n")
    
    for mod_name, packages in sorted(missing.items()):
        print(f"  📄 {mod_name}")
        for pkg in packages:
            print(f"     - {pkg}")
        print()
    
    print("Установить всё: python scripts/ymp-install.py --all")
    return 1


def cmd_install_all(args) -> int:
    """Устанавливает все недостающие зависимости."""
    missing = load_missing_deps()
    
    if not missing:
        print("✅ Нечего устанавливать")
        return 0
    
    # Собираем все пакеты
    all_packages = []
    for packages in missing.values():
        all_packages.extend(packages)
    
    # Удаляем дубликаты
    unique_packages = list(dict.fromkeys(all_packages))
    
    print(f"📦 Установка {len(unique_packages)} пакетов для {len(missing)} модулей...\n")
    
    success = install_packages(unique_packages, upgrade=args.upgrade)
    
    if success:
        print("\n✅ Готово! Перезапустите Юки для загрузки модулей.")
        print("   Или: ПКМ по Юки → 📦 Модули → 🔄 Перезагрузить все")
        
        # Очищаем файл если всё установилось
        save_missing_deps({})
        return 0
    else:
        print("\n⚠️  Некоторые пакеты не установились")
        return 1


def cmd_install_mod(args) -> int:
    """Устанавливает зависимости для конкретного модуля."""
    mod_name = args.mod
    
    # Проверяем в missing_deps
    missing = load_missing_deps()
    
    if mod_name in missing:
        packages = missing[mod_name]
        print(f"📦 Установка зависимостей для {mod_name}...")
        
        success = install_packages(packages, upgrade=args.upgrade)
        
        if success:
            print(f"✅ {mod_name} готов!")
            # Удаляем из missing
            del missing[mod_name]
            save_missing_deps(missing)
            return 0
        else:
            return 1
    
    # Проверяем напрямую в файле
    mod_path = MODS_DIR / mod_name
    
    if not mod_path.exists():
        # Пробуем с .py
        mod_path = MODS_DIR / f"{mod_name}.py"
    
    if mod_path.exists():
        required, optional = check_mod_metadata(mod_path)
        
        if not required:
            print(f"✅ {mod_name} не требует зависимостей")
            return 0
        
        print(f"📦 Установка зависимостей для {mod_name}...")
        success = install_packages(required, upgrade=args.upgrade)
        
        if success:
            print(f"✅ {mod_name} готов!")
            return 0
        else:
            return 1
    
    print(f"❌ Модуль не найден: {mod_name}")
    return 1


def cmd_list(args) -> int:
    """Показывает список всех модулей."""
    if not MODS_DIR.exists():
        print("❌ Папка mods/ не найдена")
        return 1
    
    print("📦 Модули в mods/:\n")
    
    py_files = sorted(MODS_DIR.glob("*.py"))
    
    if not py_files:
        print("   (пусто)")
        return 0
    
    missing = load_missing_deps()
    
    for path in py_files:
        if path.name.startswith("_"):
            continue
        
        status = "✅"
        if path.name in missing:
            status = "⚠️ "
        
        print(f"  {status} {path.name}")
    
    print(f"\nВсего: {len(py_files)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="YMP Install — установка зависимостей для модулей Юки",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  %(prog)s --check           Проверить что нужно
  %(prog)s --all             Установить всё
  %(prog)s --list            Показать все модули
  %(prog)s weather_mod.py    Установить для модуля
        """
    )
    
    parser.add_argument(
        '--upgrade', '-U',
        action='store_true',
        help='Обновлять существующие пакеты'
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Команда')
    
    # --check
    check_parser = subparsers.add_parser('check', help='Проверить зависимости')
    check_parser.set_defaults(func=cmd_check)
    
    # --all
    all_parser = subparsers.add_parser('all', help='Установить все зависимости')
    all_parser.set_defaults(func=cmd_install_all)
    
    # --list
    list_parser = subparsers.add_parser('list', help='Показать список модулей')
    list_parser.set_defaults(func=cmd_list)
    
    # mod_name
    mod_parser = subparsers.add_parser('mod', help='Установить для модуля')
    mod_parser.add_argument('mod', help='Имя модуля (файл .py)')
    mod_parser.set_defaults(func=cmd_install_mod)
    
    # Алиасы для удобства
    parser.add_argument('--check', action='store_const', const='check', dest='command', help='Проверить зависимости')
    parser.add_argument('--all', action='store_const', const='all', dest='command', help='Установить все зависимости')
    parser.add_argument('--list', action='store_const', const='list', dest='command', help='Показать список модулей')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 0
    
    # Вызываем соответствующую функцию
    if args.command == 'check':
        return cmd_check(args)
    elif args.command == 'all':
        return cmd_install_all(args)
    elif args.command == 'list':
        return cmd_list(args)
    elif args.command == 'mod':
        return cmd_install_mod(args)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
