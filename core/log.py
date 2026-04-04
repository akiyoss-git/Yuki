"""Structured logging with per-type files and rotation.

Log files: logs/{type}/{type}.log
Rotation:  at 1000 lines → {type}.log.0 → {type}.log.1 → {type}.log.2
"""

import datetime
from pathlib import Path

from config import LOGS_DIR as _LOG_DIR

_MAX_LINES = 1000
_MAX_BACKS = 3  # keeps .0 .1 .2

# in-memory line counters per type (populated lazily)
_counters: dict[str, int] = {}

# tag (first word inside []) → log type folder/file name
_TYPE_MAP: dict[str, str] = {
    "llm": "llm",
    "memory": "llm",
    "music": "music",
    "obsidian": "music",
    "watch": "watch",
    "playing": "watch",
    "pomo": "pomo",
    "hotkey": "hotkey",
    "tg": "tg",
    "reminder": "reminder",
    "sleep": "away",
    "away": "away",
    "blink": "blink",
    "touch": "touch",
    "mods": "mods",
    "youtube": "mods",
    "anime": "mods",
    "commands": "mods",
    "ysh": "mods",
    "ears": "ears",
    "weather": "weather",
    "auto": "phrase",  # [auto phrase]
    "birthday": "reminder",
}


def _detect_type(msg: str) -> str:
    if msg.startswith("["):
        end = msg.find("]")
        tag = msg[1:end] if end > 0 else msg[1:30]
        first = tag.split()[0].lower().rstrip("]") if tag.strip() else ""
        return _TYPE_MAP.get(first, "misc")
    return "misc"


def _log_file(log_type: str) -> Path:
    folder = _LOG_DIR / log_type
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{log_type}.log"


def _count_lines(path: Path) -> int:
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except Exception:
        return 0


def _rotate(path: Path) -> None:
    """Shift backups and move current → .0"""
    name = path.name
    for i in range(_MAX_BACKS - 1, 0, -1):
        src = path.with_name(f"{name}.{i - 1}")
        dst = path.with_name(f"{name}.{i}")
        if src.exists():
            # Используем replace вместо rename для перезаписи существующего файла
            src.replace(dst)
    if path.exists():
        path.replace(path.with_name(f"{name}.0"))


def debug(msg: str) -> None:
    log_type = _detect_type(msg)
    path = _log_file(log_type)

    if log_type not in _counters:
        _counters[log_type] = _count_lines(path)

    if _counters[log_type] >= _MAX_LINES:
        _rotate(path)
        _counters[log_type] = 0

    with path.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%H:%M:%S} {msg}\n")
    _counters[log_type] += 1


warning = debug
info = debug
error = debug
