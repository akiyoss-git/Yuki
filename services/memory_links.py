"""
Генерация перекрёстных ссылок, история памяти, поиск релевантных записей.
"""

import json
import re
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional

from config import MEMORY_DIR as VAULT
MOC_FILE = VAULT / "00 MOC.md"
HISTORY_FILE = VAULT / ".memory_history.json"

# Статические разделы
STATIC_SECTIONS = {
    "личное": "01 Личное",
    "работа": "02 Работа и технологии",
    "технологии": "02 Работа и технологии",
    "программ": "02 Работа и технологии",
    "код": "02 Работа и технологии",
    "музыка": "03 Музыка",
    "трек": "03 Музыка",
    "песн": "03 Музыка",
    "исполнитель": "03 Музыка",
    "аниме": "04 Аниме",
    "сериал": "04 Аниме",
    "фильм": "04 Аниме",
    "смотрит": "04 Аниме",
    "игры": "05 Игры",
    "играет": "05 Игры",
    "здоровье": "06 Здоровье",
    "сон": "06 Здоровье",
    "лекарств": "06 Здоровье",
    "таблет": "06 Здоровье",
    "юки": "07 Отношение к Юки",
    "отношени": "07 Отношение к Юки",
    "чувств": "07 Отношение к Юки",
    "ласков": "07 Отношение к Юки",
    "прозвищ": "07 Отношение к Юки",
}

# Паттерны для авто-создания подразделов
DYNAMIC_SECTION_PATTERNS = {
    "Привычки": ["привычк", "регулярн", "каждый день", "постоянно", "всегда"],
    "Предпочтения": ["предпочитает", "любит", "не любит", "нравится", "не нравится"],
    "Навыки": ["умеет", "навык", "владеет", "научился"],
    "События": ["случилось", "произошло", "впервые", "случай"],
    "Проекты": ["проект", "задача", "делает"],
}


def find_section_mentions(text: str) -> list[str]:
    """
    Ищет упоминания статических разделов в тексте.
    Возвращает список [[ссылок]].
    """
    text_lower = text.lower()
    links = []
    
    for keyword, section in STATIC_SECTIONS.items():
        if keyword in text_lower:
            links.append(f"[[{section}]]")
    
    return list(set(links))


def find_dynamic_sections(text: str) -> list[str]:
    """
    Ищет потенциальные новые подразделы в тексте.
    Возвращает список тем для новых файлов.
    """
    text_lower = text.lower()
    found = []
    
    for section_name, keywords in DYNAMIC_SECTION_PATTERNS.items():
        for kw in keywords:
            if kw in text_lower:
                found.append(section_name)
                break
    
    return list(set(found))


def get_relevant_sections(observations: list[str], top_n: int = 3) -> dict[str, str]:
    """
    Алгоритмически находит релевантные разделы для наблюдений.
    Загружает только релевантные разделы (экономия токенов).
    
    Args:
        observations: Список наблюдений
        top_n: Сколько лучших разделов вернуть
    
    Returns:
        Словарь {имя_файла: содержимое_первые_1000_символов}
    """
    # Считаем релевантность по ключевым словам
    section_scores = {}
    obs_text = " ".join(observations).lower()
    
    for keyword, section in STATIC_SECTIONS.items():
        if keyword in obs_text:
            section_scores[section] = section_scores.get(section, 0) + 1
    
    # Сортируем по релевантности
    sorted_sections = sorted(section_scores.items(), key=lambda x: x[1], reverse=True)
    
    # Загружаем только топ-N релевантных разделов
    relevant_content = {}
    for section_name, _ in sorted_sections[:top_n]:
        section_file = VAULT / f"{section_name}.md"
        if section_file.exists():
            content = section_file.read_text(encoding="utf-8")
            # Берём первые 1000 символов для контекста
            relevant_content[section_file.name] = content[:1000]
    
    # Всегда добавляем MOC для общей структуры
    if MOC_FILE.exists():
        relevant_content["00 MOC.md"] = MOC_FILE.read_text(encoding="utf-8")[:500]
    
    return relevant_content


def insert_links_to_text(text: str, links: list[str]) -> str:
    """
    Добавляет ссылки в конец текста как блок "Связанные разделы".
    """
    if not links:
        return text
    
    links_block = "\n\n## Связанные разделы\n\n" + "\n".join(f"- {link}" for link in sorted(links))
    return text + links_block


def update_moc_timestamp() -> None:
    """
    Обновляет дату последнего обновления в MOC-файле.
    """
    if not MOC_FILE.exists():
        return
    
    content = MOC_FILE.read_text(encoding="utf-8")
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    
    # Заменяем {{date}} {{time}} на актуальные
    content = re.sub(
        r"\{\{date\}\} \{\{time\}\}",
        now,
        content,
        flags=re.IGNORECASE
    )
    
    MOC_FILE.write_text(content, encoding="utf-8")


def get_section_file(section_name: str) -> Path:
    """
    Возвращает путь к файлу раздела по имени.
    Если файла нет — создаёт новый (для динамических подразделов).
    """
    # Проверяем статические разделы
    static_file = VAULT / f"{section_name}.md"
    if static_file.exists():
        return static_file
    
    # Для динамических подразделов — создаём новый файл
    # Нормализуем имя для filename
    safe_name = re.sub(r"[^\w\s-]", "", section_name).strip().replace(" ", "_")
    dynamic_file = VAULT / f"_{safe_name}.md"
    
    if not dynamic_file.exists():
        # Создаём с заголовком
        dynamic_file.write_text(
            f"# {section_name}\n\n> **Авто-раздел** — создано {datetime.now().strftime('%d.%m.%Y')}\n\n",
            encoding="utf-8"
        )
    
    return dynamic_file


# ---------------------------------------------------------------------------
# History tracking
# ---------------------------------------------------------------------------

def load_history() -> list[dict]:
    """Загружает историю изменений памяти."""
    if not HISTORY_FILE.exists():
        return []
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_history_entry(section: str, content: str, links: list[str], reason: str = "auto") -> None:
    """
    Сохраняет запись в историю изменений.
    
    Args:
        section: Имя раздела
        content: Добавленный контент
        links: Перекрёстные ссылки
        reason: Причина изменения ("auto", "user", "llm")
    """
    history = load_history()
    history.append({
        "timestamp": datetime.now().isoformat(),
        "section": section,
        "content": content[:200],  # Первые 200 символов
        "links": links,
        "reason": reason,
    })
    
    # Храним последние 100 записей
    history = history[-100:]
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def get_history_for_context(hours: int = 24) -> list[dict]:
    """
    Возвращает историю изменений за последние N часов.
    Для LLM контекста.
    """
    history = load_history()
    cutoff = datetime.now().timestamp() - (hours * 3600)
    
    return [
        h for h in history
        if datetime.fromisoformat(h["timestamp"]).timestamp() > cutoff
    ]


# ---------------------------------------------------------------------------
# Retroactive link updates
# ---------------------------------------------------------------------------

def update_retroactive_links(new_content: str, new_links: list[str]) -> None:
    """
    Обновляет ссылки ретроспективно — добавляет обратные ссылки в старые записи.
    
    Если новый факт упоминает старый раздел — в старый раздел добавляется
    ссылка на новый.
    """
    # Извлекаем ключевые слова из нового контента
    keywords = extract_keywords(new_content)
    
    # Ищем разделы которые упоминаются
    mentioned_sections = find_section_mentions(new_content)
    
    # Для каждого упомянутого раздела — добавляем обратную ссылку
    for link in mentioned_sections:
        section_name = link.strip("[]")
        section_file = VAULT / f"{section_name}.md"
        
        if section_file.exists():
            add_backlink(section_file, new_content, new_links)


def extract_keywords(text: str, max_keywords: int = 5) -> list[str]:
    """
    Извлекает ключевые слова из текста для поиска.
    """
    # Простая экстракция: существительные длиной 4+ символа
    words = re.findall(r"\b[а-яa-z]{4,}\b", text.lower())
    
    # Стоп-слова
    stopwords = {
        "этот", "такой", "который", "быть", "стать", "очень", "просто", "потом",
        "что", "как", "так", "себя", "свой", "своей", "своего", "своему",
        "этом", "этому", "этими", "этих", "этой", "эту", "эти", "этот",
    }
    keywords = [w for w in words if w not in stopwords]
    
    return keywords[:max_keywords]


def add_backlink(file_path: Path, new_content: str, new_links: list[str]) -> None:
    """
    Добавляет обратную ссылку в файл.
    """
    content = file_path.read_text(encoding="utf-8")
    
    # Проверяем есть уже блок "Обратные ссылки"
    if "## Обратные ссылки" not in content:
        # Создаём новый блок в конце
        backlink_section = f"\n\n## Обратные ссылки\n\n- [[{datetime.now().strftime('%Y-%m-%d')}]] {new_content[:100]}...\n"
        content += backlink_section
    else:
        # Добавляем в существующий блок
        lines = content.split("\n")
        new_lines = []
        in_backlinks = False
        backlink_added = False
        
        for line in lines:
            new_lines.append(line)
            if line.startswith("## Обратные ссылки"):
                in_backlinks = True
            elif in_backlinks and line.startswith("- [["):
                continue  # Перезаписываем
            elif in_backlinks and line.strip() == "" and not backlink_added:
                new_lines.append(f"- [[{datetime.now().strftime('%Y-%m-%d')}]] {new_content[:100]}...")
                backlink_added = True
                in_backlinks = False
        
        content = "\n".join(new_lines)
    
    file_path.write_text(content, encoding="utf-8")
