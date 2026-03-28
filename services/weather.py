"""Получение текущей погоды через wttr.in (без API-ключа)."""

import json
import threading
import urllib.request
from typing import Optional

from core import log

_lock    = threading.Lock()
_current: Optional[dict] = None


def _fetch(city: str) -> Optional[dict]:
    try:
        target = city.strip().replace(" ", "+")
        url    = f"https://wttr.in/{target}?format=j1"
        req    = urllib.request.Request(url, headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read())
        c    = data["current_condition"][0]
        desc = c["weatherDesc"][0]["value"].lower()
        return {
            "temp":  int(c["temp_C"]),
            "feels": int(c["FeelsLikeC"]),
            "desc":  desc,
        }
    except Exception as e:
        log.debug(f"[weather] ошибка: {e}")
    return None


def _poll(city: str) -> None:
    global _current
    w = _fetch(city)
    with _lock:
        _current = w
    if w:
        log.debug(f"[weather] {w['temp']}°C, {w['desc']}")


def get_weather() -> Optional[dict]:
    with _lock:
        return _current


def weather_str() -> str:
    """Короткая строка для подстановки в промпт."""
    w = get_weather()
    if not w:
        return ""
    return f"{w['temp']}°C, {w['desc']}"


def start_polling(root, city: str = "", interval_ms: int = 30 * 60_000) -> None:
    threading.Thread(target=lambda: _poll(city), daemon=True).start()

    def _schedule():
        threading.Thread(target=lambda: _poll(city), daemon=True).start()
        root.after(interval_ms, _schedule)

    root.after(interval_ms, _schedule)
