"""
YMP Metadata — парсинг метаданных модулей.

Формат метаданных в начале файла модуля:

    # --- YMP-METADATA ---
    # name: My Cool Mod
    # version: 1.0.0
    # requires: requests, numpy>=1.20
    # optional: pillow
    # --- END-METADATA ---

Использование:
    metadata = ModMetadata(Path("mods/my_mod.py"))
    if metadata.requires:
        print(f"Требуется: {metadata.requires}")
"""

import re
from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass, field

from core import log


@dataclass
class ModMetadata:
    """
    Метаданные модуля.
    
    Attributes:
        file_path: Путь к файлу модуля
        name: Имя модуля (из метаданных или filename)
        version: Версия (из метаданных)
        requires: Список обязательных зависимостей
        optional: Список опциональных зависимостей
        description: Описание модуля
    """
    
    file_path: Path
    name: str = ""
    version: str = "1.0.0"
    requires: List[str] = field(default_factory=list)
    optional: List[str] = field(default_factory=list)
    description: str = ""
    
    # Паттерн для поиска метаданных
    METADATA_PATTERN = re.compile(
        r'#\s*---\s*YMP-METADATA\s*---\s*\n'
        r'(.*?)'
        r'#\s*---\s*END-METADATA\s*---',
        re.DOTALL | re.IGNORECASE
    )
    
    def __post_init__(self):
        if not self.name:
            self.name = self.file_path.stem
        self._parse()
    
    def _parse(self) -> None:
        """Извлекает метаданные из файла модуля."""
        try:
            content = self.file_path.read_text(encoding='utf-8')
        except Exception as e:
            log.debug(f"[ymp.metadata] ошибка чтения {self.file_path}: {e}")
            return
        
        match = self.METADATA_PATTERN.search(content)
        if not match:
            # Нет метаданных — это нормально
            return
        
        metadata_block = match.group(1)
        
        for line in metadata_block.split('\n'):
            line = line.strip()
            
            # Пропускаем пустые строки и комментарии
            if not line or line.startswith('#'):
                # Извлекаем значение если это не тег
                if ':' in line and not line.startswith('# ---'):
                    pass  # Обработаем ниже
                else:
                    continue
            
            # Извлекаем ключ:значение
            if ':' not in line:
                continue
            
            # Убираем ведущий # если есть
            line = line.lstrip('#').strip()
            
            key, value = line.split(':', 1)
            key = key.strip().lower()
            value = value.strip()
            
            if key == 'name':
                self.name = value
            elif key == 'version':
                self.version = value
            elif key == 'requires':
                self.requires = self._parse_dependencies(value)
            elif key == 'optional':
                self.optional = self._parse_dependencies(value)
            elif key == 'description':
                self.description = value
    
    def _parse_dependencies(self, value: str) -> List[str]:
        """
        Парсит строку зависимостей в список.
        
        Пример:
            "requests, numpy>=1.20, pillow" 
            → ["requests", "numpy>=1.20", "pillow"]
        """
        if not value:
            return []
        
        deps = []
        for dep in value.split(','):
            dep = dep.strip()
            if dep:
                deps.append(dep)
        
        return deps
    
    def has_metadata(self) -> bool:
        """Проверяет есть ли метаданные."""
        return bool(self.requires or self.optional or self.description)
    
    def get_packages(self, include_optional: bool = False) -> List[str]:
        """
        Возвращает список пакетов для установки.
        
        Args:
            include_optional: Включать опциональные пакеты
        
        Returns:
            Список имён пакетов (без версий)
        """
        packages = []
        
        for dep in self.requires:
            # Извлекаем имя пакета (без версии)
            pkg_name = re.split(r'[<>=!~]', dep)[0].strip()
            if pkg_name:
                packages.append(pkg_name)
        
        if include_optional:
            for dep in self.optional:
                pkg_name = re.split(r'[<>=!~]', dep)[0].strip()
                if pkg_name and pkg_name not in packages:
                    packages.append(pkg_name)
        
        return packages
    
    def __str__(self) -> str:
        """Возвращает строковое представление."""
        parts = [f"{self.name} v{self.version}"]
        
        if self.requires:
            parts.append(f"requires: {', '.join(self.requires)}")
        
        if self.optional:
            parts.append(f"optional: {', '.join(self.optional)}")
        
        return " | ".join(parts)


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def extract_metadata_from_file(file_path: Path) -> ModMetadata:
    """
    Извлекает метаданные из файла модуля.
    
    Args:
        file_path: Путь к файлу модуля
    
    Returns:
        Объект ModMetadata
    """
    return ModMetadata(file_path)


def check_package_installed(package_name: str) -> bool:
    """
    Проверяет установлен ли пакет.
    
    Args:
        package_name: Имя пакета (без версии)
    
    Returns:
        True если установлен
    """
    import importlib.util
    
    # Нормализуем имя (заменяем - на _)
    normalized = package_name.replace('-', '_').lower()
    
    spec = importlib.util.find_spec(normalized)
    return spec is not None


def check_dependencies(metadata: ModMetadata) -> tuple[bool, List[str]]:
    """
    Проверяет установлены ли все зависимости модуля.
    
    Args:
        metadata: Метаданные модуля
    
    Returns:
        (all_installed, missing_packages)
        - all_installed: True если все установлено
        - missing_packages: Список недостающих пакетов
    """
    missing = []
    
    for dep in metadata.requires:
        # Извлекаем имя пакета (без версии)
        pkg_name = re.split(r'[<>=!~]', dep)[0].strip()
        
        if not check_package_installed(pkg_name):
            missing.append(dep)
    
    return len(missing) == 0, missing


def get_missing_dependencies(mods_dir: Path) -> dict[str, List[str]]:
    """
    Сканирует папку mods/ на предмет недостающих зависимостей.
    
    Args:
        mods_dir: Путь к папке mods/
    
    Returns:
        Словарь {mod_name: [missing_packages]}
    """
    missing_deps = {}
    
    if not mods_dir.exists():
        return missing_deps
    
    for path in mods_dir.glob("*.py"):
        if path.name.startswith("_"):
            continue
        
        metadata = ModMetadata(path)
        
        if metadata.has_metadata():
            all_installed, missing = check_dependencies(metadata)
            
            if not all_installed and missing:
                missing_deps[path.name] = missing
    
    return missing_deps
