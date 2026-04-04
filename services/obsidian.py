"""Obsidian vault integration — задачи, идеи, музыкальный рейтинг, дневник, дни рождения."""

import json
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from core import log

import config as _cfg

def _vault_path() -> Path:
    """Возвращает путь к vault в зависимости от backend."""
    if _cfg.MEMORY_BACKEND == "obsidian" and _cfg.MEMORY_OBSIDIAN_PATH:
        return Path(_cfg.MEMORY_OBSIDIAN_PATH)
    return _cfg.MEMORY_DIR

VAULT        = _vault_path()
_TASKS       = VAULT / "Задачи"
_IDEAS       = VAULT / "Идеи"
_DIARY_DIR   = VAULT / "Дневник"
_MEMORY      = VAULT / "Память.md"
_MUSIC_MD    = VAULT / "Музыка.md"
_MUSIC_DB    = VAULT / ".music_ticks.json"
_WATCH_MD    = VAULT / "Видео.md"
_WATCH_DB    = VAULT / ".watch_ticks.json"
_PLAY_MD     = VAULT / "Игры.md"
_PLAY_DB     = VAULT / ".play_ticks.json"
_REMINDERS     = VAULT / ".reminders.json"
_BIRTHDAYS     = VAULT / ".birthdays.json"
_POMO_STATS    = VAULT / ".pomo_stats.json"
_MOOD_FILE     = VAULT / ".mood.json"
_RELATIONSHIP  = VAULT / ".relationship.json"

# Новые пути для структурированной памяти
_MOC_FILE      = VAULT / "00 MOC.md"
_HISTORY_FILE  = VAULT / ".memory_history.json"

TICKS_PER_POINT       = 3
WATCH_TICKS_PER_STAR  = 15   # 15 × 30s = 7.5 мин → ★

# Callback когда трек набирает новую ★
_milestone_cb: Optional[Callable[[str, str, int], None]] = None


def set_milestone_callback(cb: Callable[[str, str, int], None]) -> None:
    global _milestone_cb
    _milestone_cb = cb


def init_vault() -> None:
    """Создаёт структуру vault и мигрирует старый memory.md если нужно."""
    VAULT.mkdir(parents=True, exist_ok=True)
    _TASKS.mkdir(exist_ok=True)
    _IDEAS.mkdir(exist_ok=True)
    _DIARY_DIR.mkdir(exist_ok=True)

    if not _MEMORY.exists():
        old = _cfg.BASE_DIR / "memory.md"
        content = old.read_text(encoding="utf-8") if old.exists() else "# Память Юки\n\n"
        _MEMORY.write_text(content, encoding="utf-8")
        log.debug("[obsidian] vault инициализирован")

    if not _MUSIC_MD.exists():
        _MUSIC_MD.write_text(
            "# Музыка Саши\n\n| Исполнитель | Трек | ★ |\n|---|---|---|\n",
            encoding="utf-8",
        )
    if not _WATCH_MD.exists():
        _WATCH_MD.write_text(
            "# Видео Саши\n\n| Название | ★ |\n|---|---|\n",
            encoding="utf-8",
        )
    if not _PLAY_MD.exists():
        _PLAY_MD.write_text(
            "# Игры Саши\n\n| Игра | ★ | Тиков |\n|---|---|---|\n",
            encoding="utf-8",
        )


# ---------------------------------------------------------------------------
# Tasks / Ideas
# ---------------------------------------------------------------------------

def add_task(text: str, context: str = None) -> None:
    """
    Добавляет задачу с перекрёстными ссылками на контекст.
    
    Args:
        text: Текст задачи
        context: Контекст для генерации ссылок (например, "работа код проект")
    """
    try:
        _TASKS.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H-%M")
        path = _TASKS / f"{ts}.md"
        
        # Генерируем ссылки на основе контекста
        links = []
        if context:
            from services import memory_links
            links = memory_links.find_section_mentions(context)
        
        # Формируем контент
        content = f"# Задача\n\n- [ ] {text}\n\n"
        
        if links:
            content += "\n---\n\n**Связанные разделы:**\n" + "\n".join(
                f"- [[{link}]]" for link in links
            )
            content += "\n\n"
        
        content += f"*записано Юки {ts}*\n"
        
        path.write_text(content, encoding="utf-8")
        log.debug(f"[obsidian] задача: {text[:60]}")
    except Exception as e:
        log.debug(f"[obsidian] ошибка задачи: {e}")


def add_idea(text: str, context: str = None) -> None:
    """
    Добавляет идею с перекрёстными ссылками на контекст.
    
    Args:
        text: Текст идеи
        context: Контекст для генерации ссылок (например, "работа технологии проект")
    """
    try:
        _IDEAS.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H-%M")
        path = _IDEAS / f"{ts}.md"
        
        # Генерируем ссылки на основе контекста
        links = []
        if context:
            from services import memory_links
            links = memory_links.find_section_mentions(context)
        
        # Формируем контент
        content = f"# Идея\n\n{text}\n\n"
        
        if links:
            content += "\n---\n\n**Связанные разделы:**\n" + "\n".join(
                f"- [[{link}]]" for link in links
            )
            content += "\n\n"
        
        content += f"*записано Юки {ts}*\n"
        
        path.write_text(content, encoding="utf-8")
        log.debug(f"[obsidian] идея: {text[:60]}")
    except Exception as e:
        log.debug(f"[obsidian] ошибка идеи: {e}")


def get_recent_notes(n: int = 3) -> str:
    """Возвращает краткий контекст из последних задач и идей (для LLM)."""
    parts = []
    for folder, label in [(_TASKS, "задача"), (_IDEAS, "идея")]:
        if not folder.exists():
            continue
        files = sorted(folder.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)[:n]
        for f in files:
            try:
                lines = [
                    l.strip().lstrip("- []").strip()
                    for l in f.read_text(encoding="utf-8").splitlines()
                    if l.strip() and not l.startswith("#") and not l.startswith("*")
                ]
                if lines:
                    parts.append(f"[{label}] {lines[0][:80]}")
            except Exception:
                pass
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Diary
# ---------------------------------------------------------------------------

def write_diary(text: str, links: list[str] = None) -> None:
    """
    Записывает дневник с перекрёстными ссылками.
    
    Args:
        text: Текст дневника
        links: Список ссылок для добавления (например, ["03 Музыка", "06 Здоровье"])
    """
    try:
        _DIARY_DIR.mkdir(exist_ok=True)
        date = datetime.now().strftime("%Y-%m-%d")
        path = _DIARY_DIR / f"{date}.md"
        
        # Формируем контент с ссылками
        content = f"# {date}\n\n{text}\n"
        
        if links:
            # Добавляем блок ссылок
            links_section = "\n---\n\n**Связанные разделы:**\n" + "\n".join(
                f"- [[{link}]]" for link in links
            )
            content += links_section
        
        # Добавляем мета-информацию
        content += f"\n\n*записано Юки {datetime.now().strftime('%H:%M')}*\n"
        
        path.write_text(content, encoding="utf-8")
        log.debug(f"[obsidian] дневник: {date}")
    except Exception as e:
        log.debug(f"[obsidian] ошибка дневника: {e}")


def diary_written_today() -> bool:
    date = datetime.now().strftime("%Y-%m-%d")
    return (_DIARY_DIR / f"{date}.md").exists()


# ---------------------------------------------------------------------------
# Birthdays
# ---------------------------------------------------------------------------

def load_birthdays() -> list[dict]:
    try:
        if _BIRTHDAYS.exists():
            return json.loads(_BIRTHDAYS.read_text(encoding="utf-8"))
    except Exception:
        pass
    return []


def save_birthday(name: str, month: int, day: int) -> None:
    try:
        bdays = [b for b in load_birthdays() if b["name"].lower() != name.lower()]
        bdays.append({"name": name, "month": month, "day": day})
        _BIRTHDAYS.write_text(json.dumps(bdays, ensure_ascii=False, indent=2), encoding="utf-8")
        log.debug(f"[obsidian] день рождения: {name} {day}.{month:02d}")
    except Exception as e:
        log.debug(f"[obsidian] ошибка дня рождения: {e}")


def get_todays_birthdays() -> list[str]:
    now = datetime.now()
    return [b["name"] for b in load_birthdays() if b["month"] == now.month and b["day"] == now.day]


# ---------------------------------------------------------------------------
# Pomodoro stats
# ---------------------------------------------------------------------------

def load_pomo_today() -> int:
    try:
        if _POMO_STATS.exists():
            data  = json.loads(_POMO_STATS.read_text(encoding="utf-8"))
            today = datetime.now().strftime("%Y-%m-%d")
            if data.get("date") == today:
                return int(data.get("sessions", 0))
    except Exception:
        pass
    return 0


def save_mood(emotion: str) -> None:
    try:
        import time as _t
        _MOOD_FILE.write_text(
            json.dumps({"emotion": emotion, "ts": _t.time()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def load_mood(max_age_min: int = 30) -> str:
    """Загружает сохранённое настроение. Если прошло больше max_age_min — возвращает neutral."""
    try:
        import time as _t
        if _MOOD_FILE.exists():
            data = json.loads(_MOOD_FILE.read_text(encoding="utf-8"))
            if _t.time() - data.get("ts", 0) < max_age_min * 60:
                return data.get("emotion", "neutral")
    except Exception:
        pass
    return "neutral"


def save_pomo_today(sessions: int) -> None:
    try:
        today = datetime.now().strftime("%Y-%m-%d")
        _POMO_STATS.write_text(
            json.dumps({"date": today, "sessions": sessions}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        log.debug(f"[obsidian] ошибка pomo stats: {e}")


# ---------------------------------------------------------------------------
# Music rating
# ---------------------------------------------------------------------------

def _load_music_db() -> dict:
    try:
        if _MUSIC_DB.exists():
            return json.loads(_MUSIC_DB.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_music_db(db: dict) -> None:
    _MUSIC_DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def _rewrite_music_md(db: dict) -> None:
    rows  = sorted(db.values(), key=lambda x: x["ticks"], reverse=True)
    lines = ["# Музыка Саши\n\n", "| Исполнитель | Трек | ★ | Тиков |\n", "|---|---|---|---|\n"]
    for r in rows:
        score = r["ticks"] // TICKS_PER_POINT
        if score > 0:
            lines.append(f"| {r['artist']} | {r['title']} | {'★' * score} | {r['ticks']} |\n")
    _MUSIC_MD.write_text("".join(lines), encoding="utf-8")


def record_music_tick(artist: str, title: str) -> None:
    try:
        db        = _load_music_db()
        key       = f"{artist}|||{title}"
        entry     = db.get(key, {"artist": artist, "title": title, "ticks": 0})
        old_score = entry["ticks"] // TICKS_PER_POINT
        entry["ticks"] += 1
        new_score = entry["ticks"] // TICKS_PER_POINT
        db[key]   = entry
        _save_music_db(db)
        if new_score != old_score:
            _rewrite_music_md(db)
            log.debug(f"[obsidian] {artist} — {title}: {new_score}★")
            if _milestone_cb:
                _milestone_cb(artist, title, new_score)
    except Exception as e:
        log.debug(f"[obsidian] ошибка музыки: {e}")


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------

def save_reminder(rid: str, text: str, fire_at: float) -> None:
    try:
        db = load_reminders()
        db = [r for r in db if r["id"] != rid]
        db.append({"id": rid, "text": text, "fire_at": fire_at})
        _REMINDERS.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.debug(f"[obsidian] ошибка save_reminder: {e}")


def load_reminders() -> list[dict]:
    try:
        if _REMINDERS.exists():
            data = json.loads(_REMINDERS.read_text(encoding="utf-8"))
            # Поддержка обоих форматов: список напрямую и {"reminders": [...]}
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                return data.get("reminders", [])
    except Exception:
        pass
    return []


def remove_reminder(rid: str) -> None:
    try:
        db = [r for r in load_reminders() if r["id"] != rid]
        _REMINDERS.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.debug(f"[obsidian] ошибка remove_reminder: {e}")


# ---------------------------------------------------------------------------
# Watch rating
# ---------------------------------------------------------------------------

def _load_watch_db() -> dict:
    try:
        if _WATCH_DB.exists():
            return json.loads(_WATCH_DB.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_watch_db(db: dict) -> None:
    _WATCH_DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def _rewrite_watch_md(db: dict) -> None:
    rows  = sorted(db.values(), key=lambda x: x["ticks"], reverse=True)
    lines = ["# Видео Саши\n\n", "| Название | ★ | Тиков |\n", "|---|---|---|\n"]
    for r in rows:
        score = r["ticks"] // WATCH_TICKS_PER_STAR
        if score > 0:
            lines.append(f"| {r['title']} | {'★' * score} | {r['ticks']} |\n")
    _WATCH_MD.write_text("".join(lines), encoding="utf-8")


def record_watch_tick(title: str) -> bool:
    """Записывает тик просмотра. Возвращает True если набрана новая ★."""
    try:
        db        = _load_watch_db()
        entry     = db.get(title, {"title": title, "ticks": 0})
        old_score = entry["ticks"] // WATCH_TICKS_PER_STAR
        entry["ticks"] += 1
        new_score = entry["ticks"] // WATCH_TICKS_PER_STAR
        db[title] = entry
        _save_watch_db(db)
        if new_score != old_score:
            _rewrite_watch_md(db)
            log.debug(f"[obsidian] watch {title[:50]}: {new_score}★")
            return True
    except Exception as e:
        log.debug(f"[obsidian] ошибка watch: {e}")
    return False


# ---------------------------------------------------------------------------
# Play (games) rating
# ---------------------------------------------------------------------------

def _load_play_db() -> dict:
    try:
        if _PLAY_DB.exists():
            return json.loads(_PLAY_DB.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _rewrite_play_md(db: dict) -> None:
    rows  = sorted(db.values(), key=lambda x: x["ticks"], reverse=True)
    lines = ["# Игры Саши\n\n", "| Игра | ★ | Тиков |\n", "|---|---|---|\n"]
    for r in rows:
        score = r["ticks"] // WATCH_TICKS_PER_STAR
        if score > 0:
            lines.append(f"| {r['title']} | {'★' * score} | {r['ticks']} |\n")
    _PLAY_MD.write_text("".join(lines), encoding="utf-8")


def load_relationship() -> dict:
    """Загружает данные об отношениях. Дефолт: level=0."""
    try:
        if _RELATIONSHIP.exists():
            return json.loads(_RELATIONSHIP.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"level": 0, "total_messages": 0, "last_message_ts": 0.0}


def save_relationship(data: dict) -> None:
    """Сохраняет данные об отношениях."""
    try:
        _RELATIONSHIP.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log.debug(f"[obsidian] ошибка сохранения relationship: {e}")


def record_play_tick(title: str) -> bool:
    """Записывает тик игровой сессии. Возвращает True если набрана новая ★."""
    try:
        db        = _load_play_db()
        entry     = db.get(title, {"title": title, "ticks": 0})
        old_score = entry["ticks"] // WATCH_TICKS_PER_STAR
        entry["ticks"] += 1
        new_score = entry["ticks"] // WATCH_TICKS_PER_STAR
        db[title] = entry
        _PLAY_DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        if new_score != old_score:
            _rewrite_play_md(db)
            log.debug(f"[obsidian] play {title[:50]}: {new_score}★")
            return True
    except Exception as e:
        log.debug(f"[obsidian] ошибка play: {e}")
    return False
