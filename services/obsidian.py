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
_EMOTIONS      = VAULT / ".emotions.json"  # Kuni-style emotion history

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
    return {
        "level": 0,
        "total_messages": 0,
        "last_message_ts": 0.0,
        "history": [],
        "trust_facts": {},
        "attachment_style": "neutral",
        "conflicts": [],
    }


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


# ---------------------------------------------------------------------------
# Emotion history (Kuni-style)
# ---------------------------------------------------------------------------

def _load_emotions() -> dict:
    """Загружает данные об эмоциях. Дефолт: baseline=neutral."""
    try:
        if _EMOTIONS.exists():
            return json.loads(_EMOTIONS.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {
        "history": [],
        "baseline": "neutral",
        "mood_streak": [],
        "last_consolidated": "",
    }


def _save_emotions(data: dict) -> None:
    """Сохраняет данные об эмоциях."""
    try:
        _EMOTIONS.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        log.debug(f"[obsidian] ошибка сохранения emotions: {e}")


def save_emotion(
    emotion: str,
    trigger: str,
    intensity: float = 0.5,
    decay_minutes: int = 120,
    related_entries: list[str] = None,
) -> None:
    """
    Сохраняет эмоцию с метаданными (Kuni-style).

    Args:
        emotion: Название эмоции (из VALID_EMOTIONS)
        trigger: Что вызвало эмоцию
        intensity: Интенсивность 0.0-1.0
        decay_minutes: Время затухания в минутах
        related_entries: Связанные записи памяти
    """
    try:
        data = _load_emotions()
        
        entry = {
            "timestamp": datetime.now().isoformat(),
            "emotion": emotion,
            "trigger": trigger,
            "intensity": round(intensity, 2),
            "decay_minutes": decay_minutes,
        }
        if related_entries:
            entry["related_entries"] = related_entries

        data["history"].append(entry)

        # Ограничиваем историю (последние 200 записей)
        if len(data["history"]) > 200:
            data["history"] = data["history"][-200:]

        # Обновляем mood_streak (последние 5 эмоций)
        data["mood_streak"].append(emotion)
        if len(data["mood_streak"]) > 5:
            data["mood_streak"] = data["mood_streak"][-5:]

        # Обновляем baseline на основе streak
        if len(data["mood_streak"]) >= 3:
            positive = {"happy", "pleased", "laughing", "smug"}
            negative = {"angry", "annoyed"}
            streak_set = set(data["mood_streak"][-3:])
            
            if streak_set.issubset(positive):
                data["baseline"] = "happy"
            elif streak_set.issubset(negative):
                data["baseline"] = "annoyed"
            else:
                data["baseline"] = "neutral"

        _save_emotions(data)
        log.debug(
            f"[obsidian] emotion: {emotion} (intensity={intensity:.2f}, trigger={trigger[:40]})"
        )
    except Exception as e:
        log.debug(f"[obsidian] ошибка save_emotion: {e}")


def load_emotion_history(hours: int = 24) -> list[dict]:
    """
    Загружает историю эмоций за последние N часов.

    Returns:
        Список записей эмоций с timestamp, emotion, intensity, trigger
    """
    try:
        from datetime import timedelta, timezone

        data = _load_emotions()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

        recent = []
        for entry in data.get("history", []):
            ts_str = entry.get("timestamp", "")
            try:
                ts = datetime.fromisoformat(ts_str)
                # Если timestamp без timezone, считаем что это local time
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= cutoff:
                    recent.append(entry)
            except (ValueError, TypeError):
                # Невалидный timestamp — пропускаем
                continue

        return recent
    except Exception as e:
        log.debug(f"[obsidian] ошибка load_emotion_history: {e}")
        return []


def get_current_baseline() -> str:
    """Возвращает текущий baseline настроения."""
    try:
        data = _load_emotions()
        return data.get("baseline", "neutral")
    except Exception:
        return "neutral"


def get_emotion_summary(hours: int = 12) -> str:
    """
    Возвращает краткую сводку эмоций для промпта.
    Формат: "baseline=X, последние эмоции: happy(0.7), pleased(0.5)"
    """
    try:
        data = _load_emotions()
        baseline = data.get("baseline", "neutral")
        history = data.get("history", [])[-10:]  # последние 10

        if not history:
            return f"baseline={baseline}, эмоций не было"

        last_emotions = []
        for entry in history[-5:]:
            emotion = entry.get("emotion", "neutral")
            intensity = entry.get("intensity", 0.0)
            last_emotions.append(f"{emotion}({intensity:.1f})")

        return f"baseline={baseline}, последние: {', '.join(last_emotions)}"
    except Exception as e:
        log.debug(f"[obsidian] ошибка get_emotion_summary: {e}")
        return "baseline=neutral"


# ---------------------------------------------------------------------------
# Relationship system (Kuni-style confidence + history)
# ---------------------------------------------------------------------------

def update_relationship_kuni(
    event: str,
    delta: int,
    emotion_at_time: str = "neutral",
) -> dict:
    """
    Обновляет отношения с историей и контекстом (Kuni-style).

    Args:
        event: Описание события ("Саша поделился радостью")
        delta: Изменение уровня (-3..+3)
        emotion_at_time: Эмоция в момент события

    Returns:
        Обновлённые данные отношений
    """
    try:
        data = load_relationship()
        old_level = data["level"]
        
        # Обновляем уровень
        new_level = max(0, min(100, old_level + delta))
        data["level"] = new_level

        # Добавляем запись в историю
        history_entry = {
            "timestamp": datetime.now().isoformat(),
            "event": event,
            "delta": delta,
            "new_level": new_level,
            "emotion_at_time": emotion_at_time,
        }
        data["history"].append(history_entry)

        # Ограничиваем историю (последние 100 записей)
        if len(data["history"]) > 100:
            data["history"] = data["history"][-100:]

        # Обновляем attachment_style на основе уровня
        if new_level >= 80:
            data["attachment_style"] = "warm_trust"
        elif new_level >= 60:
            data["attachment_style"] = "cautious_warmth"
        elif new_level >= 40:
            data["attachment_style"] = "familiar"
        elif new_level >= 20:
            data["attachment_style"] = "distant"
        else:
            data["attachment_style"] = "cold_formal"

        # Обновляем timestamp
        import time as _t
        data["last_message_ts"] = _t.time()
        data["total_messages"] = data.get("total_messages", 0) + 1

        save_relationship(data)
        log.debug(
            f"[obsidian] relationship: {event[:40]} ({delta:+d}), "
            f"level {old_level} → {new_level}"
        )
        return data
    except Exception as e:
        log.debug(f"[obsidian] ошибка update_relationship_kuni: {e}")
        return load_relationship()


def save_trust_fact(
    fact: str,
    confidence: float = 0.5,
    source: str = "dialogue",
) -> None:
    """
    Сохраняет факт с уровнем доверия (Kuni-style).

    Args:
        fact: Факт о Саше ("Саша любит кофе")
        confidence: Доверие 0.0-1.0
        source: Источник ("dialogue", "observation", "confirmed")
    """
    try:
        data = load_relationship()
        if "trust_facts" not in data:
            data["trust_facts"] = {}

        import time as _t
        now_iso = datetime.now().isoformat()

        if fact in data["trust_facts"]:
            # Обновляем существующий факт
            existing = data["trust_facts"][fact]
            old_conf = existing.get("confidence", 0.5)
            # Усредняем с новым confidence
            existing["confidence"] = round((old_conf + confidence) / 2, 2)
            existing["last_verified"] = now_iso
            existing["verification_count"] = existing.get("verification_count", 0) + 1
        else:
            # Новый факт
            data["trust_facts"][fact] = {
                "confidence": round(confidence, 2),
                "first_seen": now_iso,
                "last_verified": now_iso,
                "verification_count": 1,
                "source": source,
            }

        save_relationship(data)
        log.debug(f"[obsidian] trust_fact: {fact[:50]} (conf={confidence:.2f})")
    except Exception as e:
        log.debug(f"[obsidian] ошибка save_trust_fact: {e}")


def log_conflict(
    topic: str,
    impact: int,
    resolution: str = "",
) -> None:
    """
    Записывает конфликт в историю отношений.

    Args:
        topic: Тема конфликта
        impact: Влияние на уровень отношений (отрицательное)
        resolution: Как разрешился (пусто если не разрешён)
    """
    try:
        data = load_relationship()
        if "conflicts" not in data:
            data["conflicts"] = []

        conflict_entry = {
            "date": datetime.now().isoformat(),
            "topic": topic,
            "impact": impact,
            "resolution": resolution,
        }
        data["conflicts"].append(conflict_entry)

        # Ограничиваем историю конфликтов (последние 20)
        if len(data["conflicts"]) > 20:
            data["conflicts"] = data["conflicts"][-20:]

        # Применяем impact к уровню
        old_level = data["level"]
        data["level"] = max(0, min(100, old_level + impact))

        save_relationship(data)
        log.debug(
            f"[obsidian] conflict: {topic[:40]} (impact={impact}, "
            f"level {old_level} → {data['level']})"
        )
    except Exception as e:
        log.debug(f"[obsidian] ошибка log_conflict: {e}")


def get_trust_facts(top_n: int = 10) -> list[dict]:
    """
    Возвращает факты с высоким доверием.

    Returns:
        Список фактов отсортированный по confidence (desc)
    """
    try:
        data = load_relationship()
        facts = data.get("trust_facts", {})
        
        result = []
        for fact, meta in facts.items():
            result.append({
                "fact": fact,
                "confidence": meta.get("confidence", 0.0),
                "last_verified": meta.get("last_verified", ""),
                "verification_count": meta.get("verification_count", 0),
            })

        # Сортируем по confidence (desc)
        result.sort(key=lambda x: x["confidence"], reverse=True)
        return result[:top_n]
    except Exception as e:
        log.debug(f"[obsidian] ошибка get_trust_facts: {e}")
        return []


def get_relationship_summary() -> str:
    """
    Возвращает краткую сводку отношений для промпта.
    """
    try:
        data = load_relationship()
        level = data.get("level", 0)
        attachment = data.get("attachment_style", "neutral")
        history = data.get("history", [])[-5:]
        conflicts = data.get("conflicts", [])[-3:]

        lines = [f"Уровень: {level}/100, Стиль: {attachment}"]

        if history:
            lines.append("Последние события:")
            for entry in history[-3:]:
                ts = entry.get("timestamp", "")[:16]
                event = entry.get("event", "")[:50]
                delta = entry.get("delta", 0)
                lines.append(f"  - {ts}: {event} ({delta:+d})")

        if conflicts:
            lines.append("Недавние конфликты:")
            for c in conflicts[-2:]:
                topic = c.get("topic", "")[:50]
                impact = c.get("impact", 0)
                resolved = "разрешён" if c.get("resolution") else "не разрешён"
                lines.append(f"  - {topic} ({impact}, {resolved})")

        return "\n".join(lines)
    except Exception as e:
        log.debug(f"[obsidian] ошибка get_relationship_summary: {e}")
        return "Уровень: 0/100, Стиль: neutral"

