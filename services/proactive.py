"""
Proactive behavior — Юки инициирует общение.

Триггеры:
1. Случайная запись из памяти → рефлексия → сообщение
2. Долгое отсутствие Саши → "тихо было..."
3. Утреннее приветствие (9:00-9:40)
4. Реакция на паттерны (кофе закончился, устал)

Ограничения:
- Не чаще раза в 30-60 минут
- Не ночью (22:00-9:00)
- Не во время глубокой работы или игр
"""

import random
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from core import log
from config import (
    SLEEP_CONSOLIDATION_HOUR_START,
    SLEEP_CONSOLIDATION_HOUR_END,
    MEMORY_BACKEND,
)

# ---------------------------------------------------------------------------
# Proactive state
# ---------------------------------------------------------------------------

_last_proactive_ts: float = 0.0
_proactive_lock = threading.Lock()

_MIN_INTERVAL_SEC = 30 * 60   # 30 минут
_MAX_INTERVAL_SEC = 60 * 60   # 60 минут


def _can_proactive() -> bool:
    """Проверяет можно ли инициировать общение."""
    global _last_proactive_ts

    with _proactive_lock:
        now = time.time()
        elapsed = now - _last_proactive_ts

        # Минимальный интервал
        if elapsed < _MIN_INTERVAL_SEC:
            return False

        # Не ночью
        hour = datetime.now().hour
        if hour >= SLEEP_CONSOLIDATION_HOUR_START or hour < SLEEP_CONSOLIDATION_HOUR_END:
            log.debug(f"[proactive] ночь ({hour}:00), пропускаю")
            return False

        return True


def _mark_proactive() -> None:
    """Отмечает что Юки инициировала общение."""
    global _last_proactive_ts
    with _proactive_lock:
        _last_proactive_ts = time.time()


def time_since_last_proactive() -> float:
    """Секунд с последней инициативы."""
    with _proactive_lock:
        return time.time() - _last_proactive_ts


# ---------------------------------------------------------------------------
# Trigger checks
# ---------------------------------------------------------------------------

class ProactiveResult:
    """Результат проверки триггера."""

    def __init__(self, triggered: bool, context: str = "", prompt: str = ""):
        self.triggered = triggered
        self.context = context  # контекст для LLM
        self.prompt = prompt    # подсказка для генерации фразы


def check_memory_reflection() -> ProactiveResult:
    """
    Триггер 1: Случайная запись из памяти → рефлексия.
    Берёт случайную запись и Юки "вспоминает" о ней.
    """
    try:
        if MEMORY_BACKEND == "hybrid":
            from services.hybrid_memory import get_memory
            memory = get_memory()
            all_entries = memory._vector.get_all()
        else:
            # Fallback: нет vector index
            return ProactiveResult(triggered=False)

        if not all_entries:
            return ProactiveResult(triggered=False)

        # Случайная запись
        entry = random.choice(all_entries)
        
        # 30% шанс что Юки захочет прокомментировать
        if random.random() > 0.3:
            return ProactiveResult(triggered=False)

        log.debug(f"[proactive] memory reflection: {entry.text[:50]}")
        return ProactiveResult(
            triggered=True,
            context="memory_reflection",
            prompt=f"Вспомнила: {entry.text[:100]}. Прокомментируй кратко, 1 фраза.",
        )

    except Exception as e:
        log.debug(f"[proactive] memory reflection error: {e}")
        return ProactiveResult(triggered=False)


def check_long_absence(away_minutes: int = 0) -> ProactiveResult:
    """
    Триггер 2: Долгое отсутствие Саши.
    """
    if away_minutes < 30:
        return ProactiveResult(triggered=False)

    # Шанс зависит от длительности отсутствия
    if away_minutes < 60:
        chance = 0.2
    elif away_minutes < 120:
        chance = 0.4
    else:
        chance = 0.6

    if random.random() > chance:
        return ProactiveResult(triggered=False)

    log.debug(f"[proactive] long absence: {away_minutes} мин")
    return ProactiveResult(
        triggered=True,
        context="long_absence",
        prompt=f"Саша отсутствовал {away_minutes} минут. Скажи что было тихо, 1 фраза.",
    )


def check_morning_greet() -> ProactiveResult:
    """
    Триггер 3: Утреннее приветствие (9:00-9:40).
    """
    now = datetime.now()
    if not (9 <= now.hour < 10):
        return ProactiveResult(triggered=False)

    # 30% шанс утреннего приветствия
    if random.random() > 0.3:
        return ProactiveResult(triggered=False)

    log.debug("[proactive] morning greet")
    return ProactiveResult(
        triggered=True,
        context="morning_greet",
        prompt="Утро, 9:00-9:40. Пожелай доброе утро Саше, 1 фраза.",
    )


def check_pattern_reaction(
    pomo_sessions: int = 0,
    music_playing: bool = False,
    window_title: str = "",
) -> ProactiveResult:
    """
    Триггер 4: Реакция на паттерны.
    - Много помодоро → "отдохни"
    - Долгая работа без перерыва → "перерыв?"
    """
    if pomo_sessions >= 4 and random.random() < 0.3:
        log.debug(f"[proactive] pattern: {pomo_sessions} помодоро, предлагаю перерыв")
        return ProactiveResult(
            triggered=True,
            context="pattern_break",
            prompt=f"Саша сделал {pomo_sessions} помодоро. Предложи отдохнуть, 1 фраза.",
        )

    return ProactiveResult(triggered=False)


# ---------------------------------------------------------------------------
# Main check function
# ---------------------------------------------------------------------------

def check_proactive(
    away_minutes: int = 0,
    pomo_sessions: int = 0,
    music_playing: bool = False,
    window_title: str = "",
) -> Optional[ProactiveResult]:
    """
    Главная функция проверки всех триггеров.
    Вызывать периодически из app polling.

    Returns:
        ProactiveResult если триггер сработал, None иначе
    """
    if not _can_proactive():
        return None

    # Проверяем триггеры по порядку
    triggers = [
        check_morning_greet(),
        check_long_absence(away_minutes),
        check_pattern_reaction(pomo_sessions, music_playing, window_title),
        check_memory_reflection(),
    ]

    for trigger in triggers:
        if trigger.triggered:
            _mark_proactive()
            log.debug(f"[proactive] triggered: {trigger.context}")
            return trigger

    return None


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------

def get_proactive_stats() -> dict:
    """Статистика проактивности."""
    return {
        "last_proactive_sec": time_since_last_proactive(),
        "last_proactive_min": round(time_since_last_proactive() / 60, 1),
        "can_proactive": _can_proactive(),
        "min_interval_min": _MIN_INTERVAL_SEC / 60,
        "max_interval_min": _MAX_INTERVAL_SEC / 60,
    }
