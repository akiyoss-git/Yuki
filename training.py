"""Логирование данных для fine-tune Юки.

Пишет JSONL файлы в training_data/:
- dialogues.jsonl — диалоги
- phrases.jsonl — одиночные фразы
- diary.jsonl — дневниковые записи
- memory.jsonl — обновления памяти
"""

import json
import threading
from datetime import datetime
from pathlib import Path

from config import BASE_DIR

TRAINING_DIR = BASE_DIR / "training_data"
TRAINING_DIR.mkdir(parents=True, exist_ok=True)

_lock = threading.Lock()


def _write_jsonl(filename: str, data: dict) -> None:
    """Записывает одну JSONL строку в файл."""
    path = TRAINING_DIR / filename
    with _lock:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False) + "\n")


def log_dialogue(
    system: str,
    chat_history: list,
    user_message: str,
    response_text: str,
    response_emotion: str,
    context: str,
) -> None:
    """Логирует диалоговый обмен."""
    data = {
        "timestamp": datetime.now().isoformat(),
        "type": "dialogue",
        "context": context,
        "system": system,
        "history": chat_history,
        "user": user_message,
        "assistant": json.dumps(
            {"t": response_text, "e": response_emotion}, ensure_ascii=False
        ),
    }
    _write_jsonl("dialogues.jsonl", data)


def log_phrase(
    system: str,
    context: str,
    user_prompt: str,
    response_text: str,
    response_emotion: str,
) -> None:
    """Логирует одиночную фразу (авто-фразу Юки)."""
    data = {
        "timestamp": datetime.now().isoformat(),
        "type": "phrase",
        "context": context,
        "system": system,
        "user": user_prompt,
        "assistant": json.dumps(
            {"t": response_text, "e": response_emotion}, ensure_ascii=False
        ),
    }
    _write_jsonl("phrases.jsonl", data)


def log_diary(
    system: str,
    user_prompt: str,
    diary_text: str,
) -> None:
    """Логирует дневниковую запись."""
    data = {
        "timestamp": datetime.now().isoformat(),
        "type": "diary",
        "system": system,
        "user": user_prompt,
        "assistant": diary_text,
    }
    _write_jsonl("diary.jsonl", data)


def log_memory_update(
    section: str,
    content: str,
    links: list,
    is_new_section: bool,
    observations: list,
) -> None:
    """Логирует обновление памяти."""
    data = {
        "timestamp": datetime.now().isoformat(),
        "type": "memory",
        "section": section,
        "content": content,
        "links": links,
        "is_new_section": is_new_section,
        "observations": observations,
    }
    _write_jsonl("memory.jsonl", data)
