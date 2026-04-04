"""Context classifier — определяет контекст Саши по окну и процессу.

Использует маленькую LLM (qwen2.5-0.5b) для классификации.
Кэширует результаты по (window_title, exe) для экономии токенов.
"""

import json
import threading
from typing import Optional

import openai

from config import (
    API_KEY,
    BASE_URL,
    CLASSIFIER_MAX_TOKENS,
    CLASSIFIER_MODEL,
)

# Валидные контексты
VALID_CONTEXTS = {
    "working",  # Работа: код, браузер с документацией, терминал
    "distracted",  # Развлечения: соцсети, игры, YouTube (не образовательный)
    "watching",  # Видео: кино, аниме, стримы
    "playing",  # Игра: запущена игра
    "music",  # Музыка: Яндекс.Музыка, Spotify и т.д.
    "idle",  # Бездействие: рабочий стол, проводник
    "telegram",  # Telegram (отдельно для диалогов)
}

# Кэш: (window_title, exe) → context
_cache: dict[tuple[str, str], str] = {}
_cache_lock = threading.Lock()

# Системный промпт
SYSTEM_PROMPT = """\
Ты классификатор контекста пользователя. Определи чем занят Саша по окну и процессу.

Возможные контексты:
- working: код, IDE (VS Code), терминал (Windows Terminal, PowerShell, cmd), браузер с документацией/Stack Overflow, рабочий проект, Ollama
- distracted: соцсети (VK, Reddit, Pikabu), YouTube (развлекательный), игры в браузере
- watching: кино, аниме, сериалы (Netflix, Crunchyroll, Kinopoisk, HDRezka)
- playing: запущена игра (Steam, Hearthstone, Lineage II)
- music: музыкальные сервисы (Яндекс.Музыка, Spotify, YouTube Music)
- idle: рабочий стол, проводник, пустое окно
- telegram: мессенджер Telegram

Возвращай ТОЛЬКО JSON: {"context": "<контекст>", "confidence": <0.0-1.0>}

Примеры:
- "Visual Studio Code", "code.exe" → {"context": "working", "confidence": 0.95}
- "YouTube - anime opening", "chrome.exe" → {"context": "watching", "confidence": 0.9}
- "Яндекс.Музыка", "chrome.exe" → {"context": "music", "confidence": 0.95}
- "Steam", "steam.exe" → {"context": "playing", "confidence": 0.9}
- "VK | лента", "firefox.exe" → {"context": "distracted", "confidence": 0.85}
- "Рабочий стол", "explorer.exe" → {"context": "idle", "confidence": 0.9}
- "Terminal - Python", "windowsterminal.exe" → {"context": "working", "confidence": 0.9}
- "Ollama App", "ollama app.exe" → {"context": "working", "confidence": 0.85}
"""

_client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=10.0)


def _classify_llm(window_title: str, exe: str, window_minutes: int) -> str:
    """Вызывает LLM для классификации."""
    user_msg = f"""\
Окно: "{window_title}"
Процесс: {exe}
Время в окне: {window_minutes} мин

Контекст:"""

    try:
        resp = _client.chat.completions.create(
            model=CLASSIFIER_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            max_tokens=CLASSIFIER_MAX_TOKENS,
            temperature=0.1,
        )
        raw = resp.choices[0].message.content or '{"context": "idle"}'
        raw = raw.strip()

        # Парсим JSON
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        parsed = json.loads(raw)
        context = parsed.get("context", "idle")

        # Валидируем контекст
        if context not in VALID_CONTEXTS:
            context = "idle"

        return context

    except Exception as e:
        # Fallback на простые эвристики
        return _fallback_classify(window_title, exe)


def _fallback_classify(window_title: str, exe: str) -> str:
    """Простая эвристика если LLM недоступна."""
    title_lower = window_title.lower()
    exe_lower = exe.lower()

    # Работа
    work_exes = {
        "code.exe",
        "python.exe",
        "pythonw.exe",
        "terminal.exe",
        "windowsterminal.exe",
        "powershell.exe",
        "cmd.exe",
        "ollama app.exe",
        "ollama.exe",
    }
    if exe_lower in work_exes:
        return "working"

    # Музыка
    music_keywords = ["яндекс.музыка", "yandex music", "spotify", "apple music"]
    if any(k in title_lower for k in music_keywords):
        return "music"

    # Видео
    watch_keywords = [
        "netflix",
        "crunchyroll",
        "kinopoisk",
        "кинопоиск",
        "anime",
        "аниме",
        "hdrezka",
    ]
    if any(k in title_lower for k in watch_keywords):
        return "watching"

    # Игры
    if exe_lower in {"steam.exe", "hearthstone.exe", "lineageii.exe"}:
        return "playing"

    # Telegram
    if exe_lower in {"telegram.exe", "nextcloudtalk.exe"}:
        return "telegram"

    # Соцсети / развлечения
    if any(k in title_lower for k in ["vk", "reddit", "pikabu", "9gag"]):
        return "distracted"

    return "idle"


def classify(
    window_title: str,
    exe: str,
    window_minutes: int = 0,
    use_cache: bool = True,
) -> str:
    """
    Определяет контекст по окну и процессу.

    Args:
        window_title: Заголовок окна
        exe: Имя процесса
        window_minutes: Сколько минут в этом окне
        use_cache: Использовать кэш

    Returns:
        Строка контекста: working, distracted, watching, playing, music, idle, telegram
    """
    # Нормализуем
    title = (window_title or "").strip()[:200]
    exe_name = (exe or "").strip().lower()

    # Проверяем кэш
    cache_key = (title.lower(), exe_name)
    if use_cache:
        with _cache_lock:
            if cache_key in _cache:
                return _cache[cache_key]

    # Классифицируем
    context = _classify_llm(title, exe_name, window_minutes)

    # Сохраняем в кэш
    if use_cache:
        with _cache_lock:
            _cache[cache_key] = context

    return context


def clear_cache() -> None:
    """Очищает кэш классификатора."""
    with _cache_lock:
        _cache.clear()


def get_cache_stats() -> dict:
    """Возвращает статистику кэша."""
    with _cache_lock:
        return {"size": len(_cache)}
