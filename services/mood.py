"""Влияние недавних реакций Юки на её текущий тон."""
from datetime import datetime, timezone


def active(history, now=None):
    now = now or datetime.now(timezone.utc)
    result = []
    for row in history:
        try:
            stamp = datetime.fromisoformat(row["timestamp"]).astimezone(timezone.utc)
            age = (now - stamp).total_seconds()
            lifetime = float(row.get("decay_minutes", 120)) * 60
            if not 0 <= age < lifetime:
                continue
            strength = float(row.get("intensity", .5)) * (1 - age / lifetime)
            if strength > 0:
                result.append((row["emotion"], min(strength, 1)))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return result


def baseline(reactions):
    if len(reactions) < 3:
        return "neutral"
    last = reactions[-3:]
    if any(strength < .1 for _, strength in last):
        return "neutral"
    names = {name for name, _ in last}
    for mood, group in (
        ("happy", {"happy", "pleased", "laughing", "smug", "excited", "love", "wink"}),
        ("annoyed", {"angry", "annoyed"}),
        ("sad", {"sad", "crying"}),
        ("tired", {"tired", "sleepy"}),
    ):
        if names <= group:
            return mood
    return "neutral"
