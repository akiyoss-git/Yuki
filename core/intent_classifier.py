"""Intent classifier — определяет намерение пользователя по фразе.

Использует маленькую LLM (qwen2.5-0.5b) для классификации команд.
Возвращает намерение + извлечённые сущности (название аниме, трек, и т.д.)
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

# Валидные намерения
VALID_INTENTS = {
    "play_anime",  # Включить аниме
    "play_music",  # Включить музыку
    "search",  # Поискать что-то
    "set_reminder",  # Напомнить
    "add_task",  # Добавить задачу
    "add_diary",  # Записать в дневник
    "weather",  # Узнать погоду
    "control",  # Управление (громкость, пауза, дальше)
    "question",  # Вопрос Юки
    "chat",  # Просто разговор
    "unknown",  # Непонятно
}

# Кэш: normalized_text → intent
_cache: dict[str, dict] = {}
_cache_lock = threading.Lock()

# Системный промпт
SYSTEM_PROMPT = """\
/no_think
Ты классификатор намерений пользователя. Определи что хочет Саша по его фразе.

Возможные намерения (intent):
- play_anime: ВКЛЮЧИТЬ аниме. Только явные команды: "включи", "запусти", "открой", "хочу смотреть". НЕ вопрос "какое аниме посоветуешь".
- play_music: ВКЛЮЧИТЬ музыку/трек. Только явные команды: "включи музыку", "поставь [исполнитель]". НЕ вопрос "какая музыка играет".
- search: НАЙТИ в памяти. "найди про...", "покажи в памяти", "что есть про".
- set_reminder: НАПОМНИТЬ. "напомни [текст]", "поставь напоминание".
- add_task: ЗАДАЧА. "запиши задачу", "надо сделать", "добавь задачу".
- add_diary: ДНЕВНИК. "запиши в дневник", "дневник".
- weather: ПОГОДА. "какая погода", "что за окном", "температура".
- control: УПРАВЛЕНИЕ. "громче", "тише", "пауза", "стоп", "дальше", "следующий", "переключи", "выключи музыку", "выключи звук". НЕ "выключи свет", "выключи [устройство]" — это умный дом.
- question: ВОПРОС Юки. Любые вопросы с "?" или "ты кто", "что делаешь", "как тебя зовут", "ты программа", "ты бот".
- chat: РАЗГОВОР. Приветствия, прощания, благодарности, междометия: "привет", "пока", "спасибо", "доброе утро", "спокойной ночи", "ты молодец", "классно", "угу", "ага", "ладно", "хорошо", "окей", "да", "нет".
- unknown: НЕПОНЯТНО. Короткие фразы без явного намерения.

Возвращай ТОЛЬКО JSON:
{"intent": "<намерение>", "confidence": <0.0-1.0>, "entities": {...}}

Извлекай сущности:
- play_anime: {"title": "название"} если есть название
- play_music: {"artist": "исполнитель"} или {"track": "трек"}
- control: {"action": "louder|quieter|pause|next|stop"}
- set_reminder: {"delay": "через сколько", "text": "что"}
- Остальные: {}

ВАЖНО:
1. Вопросы с "?" → question
2. Приветствия/прощания → chat
3. Только явные команды с глаголами → play_anime/play_music
4. Если не уверен → unknown

Примеры:
- "Включи аниме" → {"intent": "play_anime", "confidence": 0.95}
- "Запусти мадоку" → {"intent": "play_anime", "confidence": 0.9}
- "Какое аниме посоветуешь?" → {"intent": "question", "confidence": 0.9}
- "Люблю аниме" → {"intent": "unknown", "confidence": 0.7}
- "Поставь YOASOBI" → {"intent": "play_music", "confidence": 0.9}
- "Какая музыка играет?" → {"intent": "question", "confidence": 0.9}
- "Громче" → {"intent": "control", "confidence": 0.95}
- "Следующий трек" → {"intent": "control", "confidence": 0.9}
- "Ты кто?" → {"intent": "question", "confidence": 0.95}
- "Привет" → {"intent": "chat", "confidence": 0.9}
- "Доброе утро" → {"intent": "chat", "confidence": 0.9}
- "Спасибо" → {"intent": "chat", "confidence": 0.9}
"""

_client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=10.0)

# Дополнительные параметры для LLM-вызова (например {"think": False} для qwen3 через Ollama)
_LLM_EXTRA_BODY: dict = {}


def _classify_llm(text: str) -> dict:
    """Вызывает LLM для классификации намерения."""
    user_msg = f"Фраза пользователя: {text}\n\nНамерение:"

    try:
        resp = _client.chat.completions.create(
            model=CLASSIFIER_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            max_tokens=CLASSIFIER_MAX_TOKENS,
            temperature=0.1,
            **({"extra_body": _LLM_EXTRA_BODY} if _LLM_EXTRA_BODY else {}),
        )
        raw = resp.choices[0].message.content or '{"intent": "unknown"}'
        raw = raw.strip()

        # Убираем thinking-теги (qwen3 и др.) — полные и обрезанные
        import re as _re
        raw = _re.sub(r"<think>.*?</think>", "", raw, flags=_re.DOTALL).strip()
        raw = _re.sub(r"<think>.*", "", raw, flags=_re.DOTALL).strip()

        # Парсим JSON — ищем первый { на случай любого префикса
        brace_idx = raw.find("{")
        if brace_idx > 0:
            raw = raw[brace_idx:]
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        parsed = json.loads(raw)

        # Валидируем
        intent = parsed.get("intent", "unknown")
        if intent not in VALID_INTENTS:
            intent = "unknown"

        confidence = parsed.get("confidence", 0.5)
        entities = parsed.get("entities", {})

        return {
            "intent": intent,
            "confidence": confidence,
            "entities": entities,
        }

    except Exception as e:
        # Fallback на простые эвристики
        return _fallback_classify(text)


def _fallback_classify(text: str) -> dict:
    """Простая эвристика если LLM недоступна."""
    text_lower = text.lower().strip()

    # Сначала проверяем самые частые команды

    # reminder - "напомни" в начале или "поставь напоминание"
    if text_lower.startswith("напомни ") or text_lower == "напомни":
        return {
            "intent": "set_reminder",
            "confidence": 0.85,
            "entities": {"text": text_lower.replace("напомни", "").strip()}
            if len(text_lower) > 7
            else {},
        }
    if "поставь напоминание" in text_lower:
        return {
            "intent": "set_reminder",
            "confidence": 0.85,
            "entities": {},
        }

    # play_anime - только явные команды с глаголами
    anime_commands = [
        "включи аниме",
        "запусти аниме",
        "покажи аниме",
        "включай аниме",
        "запускай аниме",
        "хочу смотреть аниме",
        "хочу аниме",
        "открой аниме",
        "включи случайное аниме",
        "запусти случайное аниме",
        "рандомное аниме",
        "случайное аниме",
    ]
    if any(k in text_lower for k in anime_commands):
        title = text_lower
        for k in ["включи", "запусти", "покажи", "хочу смотреть", "аниме", "открой"]:
            title = title.replace(k, "").strip()
        return {
            "intent": "play_anime",
            "confidence": 0.8,
            "entities": {"title": title} if title else {},
        }

    # Названия конкретных аниме (мадока и т.д.) — только с глаголом
    anime_titles = ["мадока", "кринжл", "анимего"]
    for title_word in anime_titles:
        if title_word in text_lower:
            # Проверяем что есть глагол
            if any(
                v in text_lower
                for v in ["включи", "запусти", "покажи", "открой", "хочу"]
            ):
                return {
                    "intent": "play_anime",
                    "confidence": 0.85,
                    "entities": {"title": title_word.capitalize()},
                }

    # play_music - "поставь X" где X - исполнитель (но не "напоминание")
    if text_lower.startswith("поставь "):
        artist = text_lower.replace("поставь", "").strip()
        if artist and len(artist) > 1 and artist != "напоминание":
            return {
                "intent": "play_music",
                "confidence": 0.8,
                "entities": {"artist": artist},
            }

    music_keywords = [
        "включи музыку",
        "поставь музыку",
        "хочу музыку",
        "хочу слушать музыку",
        "поставь трек",
        "включи трек",
        "музыка",
        "трек",
        "исполнитель",
    ]
    if any(k in text_lower for k in music_keywords):
        artist = text_lower
        for k in ["включи", "поставь", "хочу", "музыку", "трек"]:
            artist = artist.replace(k, "").strip()
        return {
            "intent": "play_music",
            "confidence": 0.7,
            "entities": {"artist": artist} if artist else {},
        }

    # control
    control_commands = [
        "громче",
        "тише",
        "пауза",
        "стоп",
        "дальше",
        "переключи",
        "следующий трек",
        "следующая песня",
        "следующий",
        "выключи музыку",
        "выключи звук",
        "убери звук",
        "без звука",
    ]
    if any(k in text_lower for k in control_commands):
        action = "pause"
        if "громче" in text_lower or "прибавь" in text_lower:
            action = "louder"
        elif "тише" in text_lower or "убавь" in text_lower:
            action = "quieter"
        elif (
            "дальше" in text_lower
            or "следующ" in text_lower
            or "переключи" in text_lower
        ):
            action = "next"
        return {
            "intent": "control",
            "confidence": 0.9,
            "entities": {"action": action},
        }

    # weather
    if "погод" in text_lower or "температур" in text_lower or "за окном" in text_lower:
        return {"intent": "weather", "confidence": 0.8, "entities": {}}

    # reminder
    if "напомн" in text_lower:
        return {"intent": "set_reminder", "confidence": 0.7, "entities": {}}

    # task
    if "задач" in text_lower or "надо сделать" in text_lower:
        return {"intent": "add_task", "confidence": 0.7, "entities": {}}

    # search
    if (
        "найди" in text_lower
        or "покажи в памяти" in text_lower
        or "что есть про" in text_lower
    ):
        return {"intent": "search", "confidence": 0.7, "entities": {}}

    # diary
    if (
        "дневник" in text_lower
        or "запиши в дневник" in text_lower
        or "запиши этот день" in text_lower
    ):
        return {"intent": "add_diary", "confidence": 0.7, "entities": {}}

    # question - вопросы с "?" или явные вопросы
    question_words = [
        "ты кто",
        "кто ты",
        "что делаешь",
        "как устроена",
        "как тебя зовут",
        "ты программа",
        "ты бот",
        "ты робот",
        "любишь",
        "нравится",
        "смотрел",
        "смотрела",
        "знаешь",
        "слышала",
        "видела",
        "какое",
        "какой",
        "какая",
        "как ",
        "где ",
        "зачем ",
        "почему ",
        "когда ",
        "что ",
    ]
    if text_lower.endswith("?") or any(k in text_lower for k in question_words):
        # Но не если это команда
        if not any(c in text_lower for c in ["включи", "запусти", "поставь", "открой"]):
            return {"intent": "question", "confidence": 0.7, "entities": {}}

    # chat - приветствия, прощания, благодарности, междометия
    chat_phrases = [
        "привет",
        "здравствуй",
        "пока",
        "спасибо",
        "как дела",
        "здорово",
        "доброе утро",
        "спокойной ночи",
        "ты молодец",
        "классно",
        "угу",
        "ага",
        "ладно",
        "хорошо",
        "окей",
        "да",
        "нет",
        "понятно",
        "интересно",
        "звучит хорошо",
        "не знаю",
        "может быть",
        "посмотрим",
        "бывает",
    ]
    if any(k in text_lower for k in chat_phrases):
        return {"intent": "chat", "confidence": 0.7, "entities": {}}

    return {"intent": "unknown", "confidence": 0.5, "entities": {}}


def classify(text: str, use_cache: bool = True) -> dict:
    """
    Определяет намерение по фразе пользователя.

    Args:
        text: Фраза пользователя
        use_cache: Использовать кэш

    Returns:
        dict: {"intent": str, "confidence": float, "entities": dict}
    """
    normalized = text.strip().lower()[:200]

    # Проверяем кэш
    if use_cache:
        with _cache_lock:
            if normalized in _cache:
                return _cache[normalized]

    # Классифицируем
    result = _classify_llm(text)

    # Сохраняем в кэш
    if use_cache:
        with _cache_lock:
            _cache[normalized] = result

    return result


def clear_cache() -> None:
    """Очищает кэш классификатора."""
    with _cache_lock:
        _cache.clear()


def get_cache_stats() -> dict:
    """Возвращает статистику кэша."""
    with _cache_lock:
        return {"size": len(_cache)}


def is_command(text: str) -> bool:
    """Проверяет является ли фраза командой (а не просто разговором)."""
    result = classify(text, use_cache=True)
    return result["intent"] not in {"chat", "unknown", "question"}
