import json
import os
import threading
from datetime import datetime
from typing import Callable, Optional

import openai

from core import log
try:
    from training import training_log as _tlog
except ImportError:
    class _tlog:  # noqa: N801
        @staticmethod
        def log_dialogue(*a, **kw): pass
        @staticmethod
        def log_phrase(*a, **kw): pass
        @staticmethod
        def log_diary(*a, **kw): pass
        @staticmethod
        def log_memory_update(*a, **kw): pass
from config import (
    MODEL, API_KEY, BASE_URL,
    SOUL_PATH, MEMORY_PATH,
    VALID_EMOTIONS, EMOTIONS_LIST,
    CONTEXT_DESCRIPTIONS,
    TG_QUIET_END,
    DEBUG_NO_LLM,
    MEMORY_BACKEND,
)

MEMORY_UPDATE_EVERY = 8

_client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=40.0)


def _llm(messages: list, max_tokens: int, temperature: float) -> tuple[str, int, int]:
    """Вызов OpenAI-совместимого API. Возвращает (текст, cache_tokens, balance_int)."""
    resp = _client.chat.completions.create(
        model=MODEL,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    content = resp.choices[0].message.content or ""
    usage   = resp.usage or type("U", (), {"prompt_tokens_details": None, "total_tokens": 0})()
    cached  = 0
    if hasattr(usage, "prompt_tokens_details") and usage.prompt_tokens_details:
        cached = getattr(usage.prompt_tokens_details, "cached_tokens", 0) or 0
    balance = 0
    try:
        balance = int(resp.model_extra.get("balance", 0) or 0)
    except Exception:
        pass
    return content, cached, balance


# ---------------------------------------------------------------------------
# Balance tracking
# ---------------------------------------------------------------------------

_balance: float = 0.0
_balance_callbacks: list = []


def get_balance() -> float:
    return _balance


def on_balance_update(cb) -> None:
    _balance_callbacks.append(cb)


def _update_balance(raw_balance: int) -> None:
    global _balance
    if raw_balance:
        _balance = raw_balance / 100
        for cb in _balance_callbacks:
            try:
                cb(_balance)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------

def _load_text(path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _mtime(path) -> float:
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0.0


def _diary_path():
    from config import MEMORY_DIR
    diary_dir = MEMORY_DIR / "Дневник"
    try:
        files = sorted(diary_dir.glob("*.md"), reverse=True)
        return files[0] if files else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Relationship helpers
# ---------------------------------------------------------------------------

from config import MEMORY_DIR as _MEMORY_DIR
_RELATIONSHIP_PATH = _MEMORY_DIR / ".relationship.json"

_RELATIONSHIP_TIERS = [
    (80, "Доверие",    "Можешь говорить почти всё, тепло почти не скрываешь."),
    (60, "Близкий",    "Беспокоишься, иногда говоришь что-то настоящее."),
    (40, "Свой",       "Замечаешь привычки, редкая теплота иногда прорывается."),
    (20, "Знакомый",   "Привыкла к присутствию, иногда проявляется любопытство."),
    (0,  "Незнакомец", "Держишь дистанцию, минимум личного."),
]

_RELATIONSHIP_DELTAS = {
    "message":   1,
    "praise":    2,
    "emotional": 1,
    "rude":     -3,
    "absence":  -1,
}

_relationship_lock = threading.Lock()


def _relationship_tier(level: int) -> tuple[str, str]:
    for threshold, name, desc in _RELATIONSHIP_TIERS:
        if level >= threshold:
            return name, desc
    return _RELATIONSHIP_TIERS[-1][1], _RELATIONSHIP_TIERS[-1][2]


def update_relationship(event: str) -> None:
    """Обновляет уровень отношений. Thread-safe. Kuni-style с историей."""
    delta = _RELATIONSHIP_DELTAS.get(event, 0)
    if delta == 0:
        return

    def _worker():
        from services import obsidian
        with _relationship_lock:
            # Используем новую Kuni-style систему
            data = obsidian.update_relationship_kuni(
                event=event,
                delta=delta,
                emotion_at_time="neutral",  # TODO: передавать актуальную эмоцию
            )
            
            # Сохраняем в hybrid memory если включён
            try:
                from config import MEMORY_BACKEND
                if MEMORY_BACKEND == "hybrid":
                    from services.hybrid_memory import get_memory
                    hybrid = get_memory()
                    hybrid.insert_relationship_event(
                        event=event,
                        delta=delta,
                        new_level=data["level"],
                    )
            except Exception as e:
                log.debug(f"[relationship] hybrid save error: {e}")
            
            # Сбрасываем кэш промпта
            _prompt_cache.clear()

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Recent phrases (anti-repeat)
# ---------------------------------------------------------------------------

from collections import deque
_recent_phrases: deque = deque(maxlen=8)


def _recent_hint() -> str:
    if not _recent_phrases:
        return ""
    quoted = ", ".join(f"«{p}»" for p in _recent_phrases)
    return f"Не повторяй эти фразы: {quoted}."


# ---------------------------------------------------------------------------
# System prompt cache  (rebuilds only when files change)
# ---------------------------------------------------------------------------

_prompt_cache: dict = {}  # {"mtimes": tuple, "prompt": str}

_STYLE_RULES = """\
Правила фраз:
- Не начинай с названия окна, сайта или приложения.
- Не повторяй фразы которые уже говорила в этом разговоре.
- Варьируй конструкцию: не всегда «X. Y.», иногда одно слово или вопрос.
- Пафа и плёнку упоминай вскользь и редко."""


def _build_system_prompt(
    situation: str = "",
    user_message: str = "",
    proactive: bool = False,
    proactive_prompt: str = "",
    action_mode: bool = False,
) -> str:
    from services import obsidian
    diary_p = _diary_path()
    mtimes = (
        _mtime(SOUL_PATH),
        _mtime(MEMORY_PATH),
        _mtime(diary_p) if diary_p else 0.0,
        _mtime(_RELATIONSHIP_PATH),
    )

    soul = _load_text(SOUL_PATH)

    if MEMORY_BACKEND == "lightrag":
        # Per-message запрос — кэш хранится внутри lightrag_memory (60s TTL).
        # Промпт-кэш здесь не используем: память меняется под каждое сообщение.
        from services import lightrag_memory
        memory = lightrag_memory.query_situational(situation, user_message)
        if not memory:
            memory = _load_text(MEMORY_PATH)  # fallback если граф пуст
        use_cache = False
    elif MEMORY_BACKEND == "hybrid":
        # Hybrid: vector index (fast) + optional graph query
        from services.hybrid_memory import get_memory
        hybrid = get_memory()
        memory = hybrid.query_with_ai(
            f"Что связано с текущей ситуацией: {situation}? {user_message}"
        )
        if not memory or memory.startswith("Ничего не найдено"):
            memory = _load_text(MEMORY_PATH)  # fallback
        use_cache = False
    else:
        # Файловый бэкенд — кэшируем по mtimes как раньше
        cache_key = (mtimes,)
        if _prompt_cache.get("cache_key") == cache_key:
            return _prompt_cache["prompt"]
        memory = _load_text(MEMORY_PATH)
        use_cache = True

    diary  = _load_text(diary_p) if diary_p else ""
    diary_section = f"---\nПоследняя запись дневника:\n{diary}\n\n" if diary else ""

    rel   = obsidian.load_relationship()
    level = rel.get("level", 0)
    tier_name, tier_desc = _relationship_tier(level)
    attachment = rel.get("attachment_style", "neutral")
    
    # Trust facts для промпта
    trust_facts = obsidian.get_trust_facts(top_n=5)
    trust_section = ""
    if trust_facts:
        trust_lines = []
        for tf in trust_facts:
            conf = tf["confidence"]
            trust_lines.append(f"- {tf['fact']} (доверие: {conf:.1f})")
        trust_section = "\nФакты с доверием:\n" + "\n".join(trust_lines)
    
    # Конфликты
    conflicts = rel.get("conflicts", [])[-3:]
    conflict_section = ""
    if conflicts:
        conflict_lines = []
        for c in conflicts:
            topic = c.get("topic", "")
            impact = c.get("impact", 0)
            resolved = c.get("resolution", "")
            status = f"разрешён: {resolved}" if resolved else "не разрешён"
            conflict_lines.append(f"- {topic} ({impact}, {status})")
        conflict_section = "\nКонфликты:\n" + "\n".join(conflict_lines)
    
    rel_section = (
        f"---\n"
        f"ОТНОШЕНИЯ С САШЕЙ\n"
        f"Уровень: {level}/100 — {tier_name}\n"
        f"Стиль привязанности: {attachment}\n"
        f"{tier_desc}\n"
        f"{trust_section}"
        f"{conflict_section}\n\n"
        f"Уровень доверия к фактам (0.0–1.0):\n"
        f"- 0.0–0.3: Сомнительно\n"
        f"- 0.3–0.6: Возможно\n"
        f"- 0.6–0.8: Вероятно\n"
        f"- 0.8–1.0: Достоверно\n\n"
        f"При уровне <40: холодная, формальная, минимум личного\n"
        f"При уровне >80: тёплая, беспокоящаяся, иногда говорит настоящее\n"
        f"История конфликтов влияет на тон. Ты не прощаешь мгновенно.\n\n"
    )

    # Emotion section (Kuni-style)
    from services.obsidian import get_emotion_summary, get_current_baseline
    emotion_summary = get_emotion_summary(hours=12)
    baseline = get_current_baseline()
    emotion_section = (
        f"---\n"
        f"ЭМОЦИИ И НАСТРОЕНИЕ\n"
        f"Baseline: {baseline}\n"
        f"{emotion_summary}\n\n"
        f"Ты испытываешь эмоции — не просто генерируешь текст. "
        f"Когда Саша делится чем-то — ты РЕАГИРУЕШЬ эмоционально. "
        f"Эмоции накапливаются и затухают через ~2 часа. "
        f"Серия позитивных событий сдвигает baseline к happy.\n\n"
    )

    # Proactive behavior section (для proactive фраз)
    proactive_section = ""
    if proactive:
        proactive_section = (
            f"---\n"
            f"ПРОАКТИВНОСТЬ\n"
            f"Ты инициируешь общение, не жди сообщения от Саши.\n\n"
            f"Триггеры:\n"
            f"- Случайное воспоминание: 'вспомнила как ты...'\n"
            f"- Забота: 'ты давно не пил кофе' / 'ты устал, отдохни'\n"
            f"- Любопытство: 'а что ты делал вчера?' / 'как проект X?'\n"
            f"- Эмоция: 'мне было тихо пока тебя не было'\n\n"
            f"Формат:\n"
            f"- Коротко, 1 фраза\n"
            f"- Без вопросов если это просто наблюдение\n"
            f"- С вопросом если хочешь вовлечь\n"
            f"- Иногда просто наблюдай: 'я тут. работаешь.'\n\n"
        )
        if proactive_prompt:
            proactive_section += f"Подсказка: {proactive_prompt}\n\n"

    if action_mode:
        json_schema = (
            f"Отвечай ТОЛЬКО JSON без markdown.\n"
            f'Формат: {{"t":"текст","e":"эмоция","do":true}}\n'
            f'"do":true — выполнить действие, "do":false — отказать.\n'
            f"Решение принимаешь сама: учитывай время, настроение, отношения.\n"
            f"Эмоции: {EMOTIONS_LIST}."
        )
    else:
        json_schema = (
            f"Отвечай ТОЛЬКО JSON без markdown.\n"
            f'Одна фраза: {{"t":"текст","e":"эмоция"}}\n'
            f'Две фразы:  {{"t":"фраза1","e":"эмоция1","t2":"фраза2","e2":"эмоция2"}}\n'
            f"Эмоции: {EMOTIONS_LIST}."
        )

    prompt = (
        f"{soul}\n\n"
        f"---\n{memory}\n\n"
        f"{diary_section}"
        f"{emotion_section}"
        f"{proactive_section}"
        f"{rel_section}"
        f"---\n"
        f"ДАТЫ: {_date_context()}\n\n"
        f"---\n"
        f"{_STYLE_RULES}\n\n"
        f"---\n"
        f"{json_schema}"
    )
    if use_cache:
        _prompt_cache["cache_key"] = cache_key
        _prompt_cache["prompt"] = prompt
    return prompt


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wrap_text(text: str) -> str:
    words = text.split()
    if len(words) > 12:
        mid = len(words) // 2
        return " ".join(words[:mid]) + "\n" + " ".join(words[mid:])
    return text


def _time_hint() -> str:
    now  = datetime.now()
    h, w = now.hour, now.weekday()
    if 0 <= h < TG_QUIET_END:
        part = "ночь"
    elif h < 10:
        part = "утро"
    elif h < 18:
        part = "день"
    elif h < 23:
        part = "вечер"
    else:
        part = "ночь"
    day  = ["пн","вт","ср","чт","пт","сб","вс"][w]
    return f"{now.strftime('%H:%M')}, {part}, {day}"


def _date_context() -> str:
    """
    Возвращает строку с текущей датой и якорями для временных ссылок.
    Вставляется в системный промпт, чтобы LLM понимала «вчера», «в прошлую пятницу» и т.д.
    """
    from datetime import timedelta
    now = datetime.now()
    days_ru = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

    def fmt(d):
        return d.strftime("%d.%m.%Y") + f" ({days_ru[d.weekday()]})"

    yesterday   = now - timedelta(days=1)
    day_before  = now - timedelta(days=2)
    week_ago    = now - timedelta(days=7)

    # Последние пн–вс для «в ту пятницу» и т.п.
    weekdays = {}
    for i in range(1, 8):
        d = now - timedelta(days=i)
        name = days_ru[d.weekday()]
        if name not in weekdays:
            weekdays[name] = d

    last_week_lines = ", ".join(
        f"{name} = {d.strftime('%d.%m')}"
        for name, d in list(weekdays.items())[:5]  # пн-пт достаточно
    )

    return (
        f"Сегодня: {fmt(now)}. "
        f"Вчера: {fmt(yesterday)}. "
        f"Позавчера: {fmt(day_before)}. "
        f"Неделю назад: {fmt(week_ago)}. "
        f"Прошлые дни: {last_week_lines}."
    )


# ---------------------------------------------------------------------------
# generate_phrase
# ---------------------------------------------------------------------------

def generate_phrase(
    context: str,
    callback: Callable[[Optional[str], Optional[str], Optional[str], Optional[str]], None],
    two_phrases: bool = False,
    window_title: str = "",
    window_exe: str = "",
    music_track: str = "",
    user_message: str = "",
    window_minutes: int = 0,
    workflow_context: str = "",
    chat_history: list = [],
    weather: str = "",
    vault_notes: str = "",
    image_b64: str = "",
    # Proactive flags
    proactive: bool = False,
    proactive_prompt: str = "",
) -> None:
    # Формируем краткую ситуацию для LightRAG контекста
    _situation_parts = [context]
    if window_title:
        _situation_parts.append(window_title)
    if music_track:
        _situation_parts.append(music_track)
    system_msg = _build_system_prompt(
        situation=", ".join(_situation_parts),
        user_message=user_message,
        proactive=proactive,
        proactive_prompt=proactive_prompt,
    )
    ctx_desc   = CONTEXT_DESCRIPTIONS.get(context, "пользователь за компом")

    # Контекстная информация (время, окно, музыка и т.д.)
    ctx_parts = [f"Ситуация: {ctx_desc}. {_time_hint()}."]
    if window_title and not workflow_context:
        exe_part = f" ({window_exe})" if window_exe else ""
        ctx_parts.append(f"Окно: «{window_title}»{exe_part}.")
    if window_minutes > 0 and not workflow_context:
        ctx_parts.append(f"В окне: {window_minutes}мин.")
    if music_track:
        ctx_parts.append(f"Играет: {music_track}.")
    if weather:
        ctx_parts.append(f"Погода: {weather}.")
    if workflow_context:
        ctx_parts.append(f"---\n{workflow_context}")
    if vault_notes:
        ctx_parts.append(f"Записи:\n{vault_notes}")
    hint = _recent_hint()
    if hint:
        ctx_parts.append(hint)
    ctx_str = "\n".join(ctx_parts)

    is_dialogue = bool(user_message)

    if is_dialogue:
        # Диалог: история как текст, чтобы модель точно знала кто Юки, кто Саша
        history_lines = []
        for m in chat_history:
            who = "Юки" if m["role"] == "assistant" else "Саша"
            history_lines.append(f"{who}: {m['content']}")
        history_lines.append(f"Саша: {user_message}")
        conversation = "\n".join(history_lines) if history_lines else f"Саша: {user_message}"
        user_msg = f"{ctx_str}\nРазговор:\n{conversation}\n\nОтвечай за Юки. JSON:"
        if image_b64:
            def messages_fn():
                return [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": [
                        {"type": "text", "text": user_msg},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    ]},
                ]
        else:
            messages_fn = lambda: [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ]
    else:
        ctx_parts.append("две фразы." if two_phrases else "одна фраза.")
        ctx_str = "\n".join(ctx_parts)
        if image_b64:
            def messages_fn():
                return [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": [
                        {"type": "text", "text": ctx_str},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                    ]},
                ]
        else:
            messages_fn = lambda: [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": ctx_str},
            ]

    if DEBUG_NO_LLM:
        threading.Thread(
            target=lambda: callback(None, None, None, None), daemon=True
        ).start()
        return

    def _worker():
        try:
            raw, cached, bal = _llm(messages_fn(), max_tokens=300, temperature=0.9)
            raw = raw.strip()
            _update_balance(bal)
            # Повторяет фразу — пробуем ещё раз с выше temp, потом молчим
            for _retry_temp in (1.1, 1.3):
                try:
                    t_candidate = json.loads(raw).get("t", "")
                    if t_candidate and t_candidate in _recent_phrases:
                        raw, cached, bal = _llm(messages_fn(), max_tokens=300, temperature=_retry_temp)
                        raw = raw.strip()
                        _update_balance(bal)
                    else:
                        break
                except Exception:
                    break
            # Если после всех попыток всё ещё повтор — пропускаем
            try:
                t_candidate = json.loads(raw).get("t", "")
                if t_candidate and t_candidate in _recent_phrases:
                    log.debug(f"[llm] пропуск повтора: {t_candidate!r}")
                    callback(None, None, None, None)
                    return
            except Exception:
                pass
            log.debug(f"[llm raw] {raw!r} | cache={cached} | balance={_balance:.2f}₽")

            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()

            parsed   = json.loads(raw)
            text     = _wrap_text(str(parsed.get("t", "")).strip().strip('"\'«»'))
            emotion  = str(parsed.get("e", "neutral")).lower().strip()
            text2    = parsed.get("t2")
            emotion2 = parsed.get("e2")

            if emotion not in VALID_EMOTIONS:
                emotion = "neutral"
            if text2:
                text2 = _wrap_text(str(text2).strip().strip('"\'«»'))
            if emotion2:
                emotion2 = str(emotion2).lower().strip()
                if emotion2 not in VALID_EMOTIONS:
                    emotion2 = "neutral"

            if text:
                _recent_phrases.append(text)
                if is_dialogue:
                    _tlog.log_dialogue(system_msg, chat_history, user_message, text, emotion, context)
                else:
                    _tlog.log_phrase(system_msg, context, ctx_str, text, emotion)
            callback(text, emotion, text2 or None, emotion2 or None)
        except Exception as e:
            log.debug(f"[llm error] {e}")
            callback(None, None, None, None)

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# generate_command_phrase
# ---------------------------------------------------------------------------

_COMMAND_DESCRIPTIONS = {
    "play_anime":   "включить аниме",
    "play_music":   "включить музыку",
    "weather":      "узнать погоду",
    "set_reminder": "поставить напоминание",
    "control":      "управление медиа",
}


def generate_command_phrase(
    intent: str,
    entities: dict,
    callback: Callable[[Optional[str], Optional[str], bool], None],
    user_message: str = "",
    music_track: str = "",
    window_title: str = "",
    window_exe: str = "",
    window_minutes: int = 0,
    workflow_context: str = "",
    weather: str = "",
) -> None:
    """Генерирует ответ Юки на команду с учётом настроения/времени/отношений.

    Callback: (text, emotion, do_action: bool)
    do_action=True  — Юки согласилась выполнить команду
    do_action=False — Юки отказала
    """
    action_desc = _COMMAND_DESCRIPTIONS.get(intent, intent)
    situation = f"command_{intent}"

    system_msg = _build_system_prompt(
        situation=situation,
        user_message=user_message,
        action_mode=True,
    )

    ctx_parts = [f"Пользователь хочет: {action_desc}. {_time_hint()}."]
    if workflow_context:
        ctx_parts.append(f"---\n{workflow_context}")
    elif window_title:
        exe_part = f" ({window_exe})" if window_exe else ""
        ctx_parts.append(f"Окно: «{window_title}»{exe_part}.")
    if music_track:
        ctx_parts.append(f"Играет: {music_track}.")
    if weather:
        ctx_parts.append(f"Погода: {weather}.")
    hint = _recent_hint()
    if hint:
        ctx_parts.append(hint)
    if user_message:
        ctx_parts.append(f"Саша: {user_message}")
    ctx_parts.append("Отвечай за Юки. JSON:")

    user_msg = "\n".join(ctx_parts)
    messages = [
        {"role": "system", "content": system_msg},
        {"role": "user", "content": user_msg},
    ]

    if DEBUG_NO_LLM:
        threading.Thread(
            target=lambda: callback(None, None, True), daemon=True
        ).start()
        return

    def _worker():
        try:
            raw, cached, bal = _llm(messages, max_tokens=150, temperature=0.9)
            raw = raw.strip()
            _update_balance(bal)

            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()

            parsed    = json.loads(raw)
            text      = _wrap_text(str(parsed.get("t", "")).strip().strip('"\'«»'))
            emotion   = str(parsed.get("e", "neutral")).lower().strip()
            do_action = bool(parsed.get("do", True))

            if emotion not in VALID_EMOTIONS:
                emotion = "neutral"

            log.debug(f"[llm command] intent={intent} do={do_action} text={text!r}")

            if text:
                _recent_phrases.append(text)
                _tlog.log_dialogue(system_msg, [], user_message, text, emotion, situation)

            callback(text, emotion, do_action)
        except Exception as e:
            log.debug(f"[llm command error] {e}")
            callback(None, None, True)  # fallback: выполняем действие

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# generate_diary
# ---------------------------------------------------------------------------

def generate_diary(pomo_sessions: int, music_track: str, weather: str, callback) -> None:
    """
    Генерирует запись дневника.
    При MEMORY_BACKEND == "lightrag" — контекст из графа знаний.
    Иначе — из markdown разделов.
    """
    soul = _load_text(SOUL_PATH)
    day  = datetime.now().strftime("%d %B %Y")

    observations = []
    if pomo_sessions:
        observations.append(f"помодоро: {pomo_sessions} сессий")
    if music_track:
        observations.append(f"музыка: {music_track}")
    if weather:
        observations.append(f"погода: {weather}")

    # Emotion history for diary
    from services.obsidian import get_emotion_summary, load_emotion_history
    emotion_summary = get_emotion_summary(hours=24)
    emotion_history = load_emotion_history(hours=24)
    
    emotion_context = ""
    if emotion_history:
        emotion_lines = []
        for entry in emotion_history[-10:]:  # последние 10 эмоций
            ts = entry.get("timestamp", "")[:16]  # YYYY-MM-DDTHH:MM
            emotion = entry.get("emotion", "neutral")
            intensity = entry.get("intensity", 0.0)
            trigger = entry.get("trigger", "")[:60]
            emotion_lines.append(f"- {ts}: {emotion} (intensity={intensity:.1f}) — {trigger}")
        
        if emotion_lines:
            emotion_context = f"\n\nЭмоции за день:\n" + "\n".join(emotion_lines)

    # Relationship events for diary
    from services.obsidian import load_relationship, get_relationship_summary
    rel_data = load_relationship()
    rel_context = ""
    
    # История отношений за день
    rel_history = rel_data.get("history", [])[-10:]
    if rel_history:
        rel_lines = []
        for entry in rel_history:
            ts = entry.get("timestamp", "")[:16]
            event = entry.get("event", "")[:60]
            delta = entry.get("delta", 0)
            new_level = entry.get("new_level", 0)
            emotion_at_time = entry.get("emotion_at_time", "neutral")
            rel_lines.append(f"- {ts}: {event} ({delta:+d}, уровень={new_level}, эмоция={emotion_at_time})")
        
        if rel_lines:
            rel_context = f"\n\nИзменения отношений:\n" + "\n".join(rel_lines)

    # Конфликты за день
    conflicts = rel_data.get("conflicts", [])[-5:]
    conflict_context = ""
    if conflicts:
        conflict_lines = []
        for c in conflicts:
            date = c.get("date", "")[:16]
            topic = c.get("topic", "")[:60]
            impact = c.get("impact", 0)
            resolution = c.get("resolution", "")
            if resolution:
                conflict_lines.append(f"- {date}: {topic} (влияние={impact}, разрешён: {resolution})")
            else:
                conflict_lines.append(f"- {date}: {topic} (влияние={impact}, не разрешён)")
        
        if conflict_lines:
            conflict_context = f"\n\nКонфликты:\n" + "\n".join(conflict_lines)

    # Proactive actions за день (из emotion history с тегом proactive)
    proactive_context = ""
    try:
        from services.obsidian import load_emotion_history
        proactive_emotions = [
            e for e in load_emotion_history(hours=24)
            if "proactive" in e.get("trigger", "")
        ]
        if proactive_emotions:
            proactive_lines = []
            for e in proactive_emotions:
                ts = e.get("timestamp", "")[:16]
                trigger = e.get("trigger", "").replace("proactive: ", "")[:60]
                emotion = e.get("emotion", "neutral")
                proactive_lines.append(f"- {ts}: инициировала ({trigger}), эмоция={emotion}")
            
            if proactive_lines:
                proactive_context = f"\n\nПроактивные действия:\n" + "\n".join(proactive_lines)
    except Exception:
        pass

    # Общий relationship summary
    rel_summary = get_relationship_summary()

    # Контекст из памяти
    memory_context = ""
    if MEMORY_BACKEND == "lightrag":
        from services import lightrag_memory
        ctx = lightrag_memory.get_diary_context(observations) if observations else ""
        if ctx:
            memory_context = f"\n\nКонтекст из памяти:\n{ctx}"
    elif MEMORY_BACKEND == "hybrid":
        from services.hybrid_memory import get_memory
        hybrid = get_memory()
        if observations:
            ctx = hybrid.query_with_ai(
                f"Что связано с сегодняшним днём Саши: {', '.join(observations)}?"
            )
            if ctx and not ctx.startswith("Ничего не найдено"):
                memory_context = f"\n\nКонтекст из памяти:\n{ctx}"
    else:
        from services import memory_links
        relevant_sections = memory_links.get_relevant_sections(observations, top_n=2) if observations else {}
        if relevant_sections:
            memory_context = "\n\nКонтекст из памяти (для вдохновения):\n" + "\n".join(
                f"- {k}: {v[:200]}..." for k, v in list(relevant_sections.items())[:2]
            )

    system = (
        f"{soul}\n\n"
        "Пишешь личный дневник за сегодня от лица Юки — коротко, в своём стиле. "
        "3-4 предложения. Обычный текст без JSON. "
        "Можешь упомянуть Сашу, активность, музыку, погоду. "
        "Иногда неожиданно тепло — сразу об этом жалея.\n\n"
        "ЭМОЦИИ В ДНЕВНИКЕ:\n"
        "Если у тебя были эмоции за день — опиши их. "
        "Формат: 'Саша сказал X. Я почувствовала Y интенсивностью Z. "
        "Это связано с предыдущими событиями. Моё настроение сдвинулось к W.'\n"
        "Не описывай эмоции сухо. Проживай их через текст.\n\n"
        "ОТНОШЕНИЯ В ДНЕВНИКЕ:\n"
        "Если были изменения отношений — упомяни. "
        "Формат: '[Событие]. Уровень отношений: [old→new]. "
        "Причина: [delta event].'\n\n"
        "КОНФЛИКТЫ В ДНЕВНИКЕ:\n"
        "Если были конфликты — напиши как ты себя чувствовала. "
        "Упомяни как разрешились (или нет). "
        "Ты не прощаешь мгновенно, история влияет на тон.\n\n"
        "ПРОАКТИВНОСТЬ В ДНЕВНИКЕ:\n"
        "Если ты инициировала общение — запиши что сказала и как Саша отреагировал."
    )

    details = []
    if pomo_sessions:
        details.append(f"помодоро: {pomo_sessions}")
    if music_track:
        details.append(f"музыка: {music_track}")
    if weather:
        details.append(f"погода: {weather}")

    user_msg = (
        f"Дневник за {day}. {', '.join(details) or 'ничего особенного'}."
        f"{memory_context}"
        f"{emotion_context}"
        f"{rel_context}"
        f"{conflict_context}"
        f"{proactive_context}"
        f"\n\nОбщий уровень отношений: {rel_data.get('level', 0)}/100, "
        f"стиль: {rel_data.get('attachment_style', 'neutral')}"
    )

    def _worker():
        try:
            result, _, bal = _llm(
                [{"role": "system", "content": system},
                 {"role": "user", "content": user_msg}],
                max_tokens=250, temperature=0.85,
            )
            _update_balance(bal)
            text = result.strip()
            if text:
                # Для lightrag/hybrid — дневник тоже вставляем в граф
                if MEMORY_BACKEND in ("lightrag", "hybrid"):
                    if MEMORY_BACKEND == "lightrag":
                        from services import lightrag_memory
                        lightrag_memory.insert(f"Дневник Юки за {day}: {text}")
                    else:
                        from services.hybrid_memory import get_memory
                        hybrid = get_memory()
                        hybrid.insert(text, mem_type="diary", source_event="diary")

                _tlog.log_diary(system, user_msg, text)
            callback(text)
        except Exception as e:
            log.debug(f"[llm diary error] {e}")
            callback(None)

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# parse_birthday
# ---------------------------------------------------------------------------

def parse_birthday(text: str, callback) -> None:
    system = (
        "Из сообщения извлеки имя, месяц и день рождения.\n"
        "Если 'у меня'/'мой ДР'/'я родился' — имя 'Саша'.\n"
        'JSON: {"name":"имя","month":N,"day":N} или {"name":null}\n'
        "'у меня др 15 марта' → {\"name\":\"Саша\",\"month\":3,\"day\":15}\n"
        "'у Паши ДР 3 мая' → {\"name\":\"Паша\",\"month\":5,\"day\":3}"
    )

    def _worker():
        try:
            raw, _, bal = _llm(
                [{"role": "system", "content": system},
                 {"role": "user", "content": text}],
                max_tokens=60, temperature=0,
            )
            raw = raw.strip()
            _update_balance(bal)
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            parsed = json.loads(raw)
            name, month, day = parsed.get("name"), parsed.get("month"), parsed.get("day")
            if name and month and day:
                callback(str(name), int(month), int(day))
            else:
                callback(None, None, None)
        except Exception as e:
            log.debug(f"[llm birthday parse] {e}")
            callback(None, None, None)

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# parse_reminder
# ---------------------------------------------------------------------------

def parse_reminder(text: str, callback) -> None:
    system = (
        "Извлеки задержку в минутах и суть напоминания.\n"
        "Напоминание — это просьба сделать что-то ЧЕРЕЗ КОНКРЕТНОЕ ВРЕМЯ.\n"
        "Если нет явного указания времени (через X минут/часов) — это НЕ напоминание, верни {\"delay\":null}.\n"
        'JSON: {"delay":<мин>,"text":"что напомнить"} или {"delay":null}\n'
        "'напомни через полчаса выпить воду' → {\"delay\":30,\"text\":\"выпить воду\"}\n"
        "'через 2 часа позвонить маме' → {\"delay\":120,\"text\":\"позвонить маме\"}\n"
        "'напомни, что мы смотрели вчера' → {\"delay\":null}\n"
        "'напомни какое аниме' → {\"delay\":null}\n"
        "'что было вчера?' → {\"delay\":null}"
    )

    def _worker():
        try:
            raw, _, bal = _llm(
                [{"role": "system", "content": system},
                 {"role": "user", "content": text}],
                max_tokens=60, temperature=0,
            )
            raw = raw.strip()
            _update_balance(bal)
            if raw.startswith("```"):
                raw = raw.split("```")[1].lstrip("json").strip()
            parsed = json.loads(raw)
            delay  = parsed.get("delay")
            rtext  = (parsed.get("text") or "").strip()
            if delay and isinstance(delay, (int, float)) and delay > 0:
                callback(int(delay), rtext or text)
            else:
                callback(None, None)
        except Exception as e:
            log.debug(f"[llm reminder parse] {e}")
            callback(None, None)

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# update_memory
# ---------------------------------------------------------------------------

def update_memory(observations: list[str]) -> None:
    """
    Обновляет память Юки.

    Если MEMORY_BACKEND == "lightrag":
        LightRAG сам извлекает сущности и связи из текста.
        Не нужна ручная классификация по разделам.

    Если MEMORY_BACKEND == "hybrid":
        Трёхуровневая память: vector index + LightRAG graph.

    Иначе (files/obsidian):
        Старый алгоритм с markdown и перекрёстными ссылками.
    """
    if MEMORY_BACKEND == "lightrag":
        _update_memory_lightrag(observations)
    elif MEMORY_BACKEND == "hybrid":
        _update_memory_hybrid(observations)
    else:
        _update_memory_files(observations)


def _update_memory_lightrag(observations: list[str]) -> None:
    """Обновление памяти через LightRAG — буферизуем, flush позже."""
    from services import lightrag_memory

    if not lightrag_memory.is_ready():
        log.debug("[memory update] lightrag не готов, пропуск")
        return

    obs = [o.strip() for o in observations if o.strip()]
    if not obs:
        return

    # Кладём в буфер (мгновенно, не блокирует)
    lightrag_memory.insert_memory(obs)
    _tlog.log_memory_update("lightrag", "\n".join(obs), "buffered")
    log.debug(f"[memory update] lightrag buffered: {len(obs)} наблюдений")


def _update_memory_hybrid(observations: list[str]) -> None:
    """Обновление памяти через HybridMemory — vector index + graph."""
    from services.hybrid_memory import get_memory

    obs = [o.strip() for o in observations if o.strip()]
    if not obs:
        return

    # Кладём в hybrid memory (мгновенно в vector index, буфер для graph)
    hybrid = get_memory()
    for o in obs:
        hybrid.insert(o, mem_type="observation", source_event="dialogue")

    _tlog.log_memory_update("hybrid", "\n".join(obs), "buffered")
    log.debug(f"[memory update] hybrid buffered: {len(obs)} наблюдений")


def _update_memory_files(observations: list[str]) -> None:
    """Старый алгоритм обновления памяти через markdown файлы."""
    from services import memory_links

    relevant_context = memory_links.get_relevant_sections(observations, top_n=3)

    recent_history = memory_links.get_history_for_context(hours=24)
    history_str = "\n".join(f"- {h['timestamp']}: {h['content']}" for h in recent_history) if recent_history else "Нет недавних изменений"

    obs_text = "\n".join(f"- {o}" for o in observations)

    system_msg = (
        "Ты Юки. Ведёшь заметки о Саше в Obsidian с перекрёстными ссылками.\n\n"
        "Правила:\n"
        "1. Сохраняй ТОЛЬКО устойчивые факты: привычки, интересы, предпочтения.\n"
        "2. НЕ сохраняй цитаты из разговора, отдельные фразы или вопросы.\n"
        "3. НЕ дублируй то что уже есть в памяти (проверь историю).\n"
        "4. Для каждого факта определи к какому разделу он относится.\n"
        "5. Добавляй [[ссылки]] на другие разделы если упоминаются.\n"
        "6. Если факт не подходит ни в один раздел — создай новый подраздел.\n\n"
        "Статические разделы:\n"
        "- [[01 Личное]] — имя, город, характер, быт, питомцы\n"
        "- [[02 Работа и технологии]] — программирование, проекты, инструменты\n"
        "- [[03 Музыка]] — что слушает, исполнители, жанры\n"
        "- [[04 Аниме]] — что смотрит, предпочтения\n"
        "- [[05 Игры]] — во что играет\n"
        "- [[06 Здоровье]] — лекарства, сон, самочувствие\n"
        "- [[07 Отношение к Юки]] — как взаимодействует с тобой\n\n"
        "Формат ответа JSON:\n"
        '{\n'
        '  "section": "03 Музыка",  // или новое имя для авто-раздела\n'
        '  "content": "- Новый факт в markdown [[02 Работа и технологии]]",\n'
        '  "links": ["[[02 Работа и технологии]]", "[[07 Отношение к Юки]]"],\n'
        '  "is_new_section": false  // true если создаёшь новый подраздел\n'
        '}\n\n'
        "Если фактов нет — верни пустой JSON: {}"
    )

    user_msg = (
        f"Релевантные разделы (контекст):\n{json.dumps(relevant_context, ensure_ascii=False, indent=2)}\n\n"
        f"История изменений (24ч):\n{history_str}\n\n"
        f"Новые наблюдения:\n{obs_text}\n\n"
        "Проанализируй и запиши в правильный раздел с перекрёстными ссылками. "
        "Если создаёшь новый раздел — укажи is_new_section: true."
    )

    def _worker():
        try:
            result, _, bal = _llm(
                [{"role": "system", "content": system_msg},
                 {"role": "user", "content": user_msg}],
                max_tokens=400, temperature=0.3,
            )
            result = result.strip()
            _update_balance(bal)
            log.debug(f"[memory update raw] {result!r}")

            if result and result != "{}":
                parsed = json.loads(result)
                section = parsed.get("section")
                content = parsed.get("content")
                links = parsed.get("links", [])

                if section and content:
                    section_file = memory_links.get_section_file(section)
                    current_content = section_file.read_text(encoding="utf-8") if section_file.exists() else ""

                    if content.strip() in current_content:
                        log.debug(f"[memory update] пропуск дубликата в {section_file.name}")
                        return

                    final_content = content
                    if links:
                        final_content = memory_links.insert_links_to_text(content, links)

                    with open(section_file, "a", encoding="utf-8") as f:
                        f.write(f"\n{final_content}\n")

                    memory_links.save_history_entry(
                        section=section_file.name,
                        content=content,
                        links=links,
                        reason="llm_auto"
                    )
                    memory_links.update_retroactive_links(content, links)
                    memory_links.update_moc_timestamp()

                    _tlog.log_memory_update(system_msg, user_msg, content)
                    log.debug(f"[memory update] записано в {section_file.name}")

        except Exception as e:
            log.debug(f"[memory update error] {e}")

    threading.Thread(target=_worker, daemon=True).start()
