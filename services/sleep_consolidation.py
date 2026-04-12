"""
Sleep consolidation — имитация человеческого сна для Юки.

Во время сна (22:00–9:00):
1. Загружаются записи из vector index + pending buffer
2. Сортируются: 80% новые, 20% случайные старые
3. LLM получает пакет записей и инструкцию консолидации
4. Результат: merge/split/discard + confidence adjustment
5. Обновлённые записи вставляются обратно в vector index

Архитектура:
- Вызывается автоматически в час сна (config.SLEEP_CONSOLIDATION_HOUR_START)
- Использует тяжёлую модель (qwen3:8b) для качественного анализа
- Работает в фоновом потоке, не блокирует основное приложение
"""

import json
import math
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import openai

from core import log
from config import (
    MEMORY_DIR,
    SLEEP_CONSOLIDATION_HOUR_START,
    SLEEP_CONSOLIDATION_HOUR_END,
    SLEEP_MAX_CONSOLIDATION_TIME,
    SLEEP_CONSOLIDATION_MODEL,
    SLEEP_RECENT_WEIGHT,
    SLEEP_MAX_CHUNK_CHARS,
    SLEEP_MIN_CONFIDENCE_DROP,
    # LLM settings для консолидации
    LIGHTRAG_LLM_BASE_URL,
    LIGHTRAG_LLM_API_KEY,
)

# ---------------------------------------------------------------------------
# Промпт консолидатора
# ---------------------------------------------------------------------------

SLEEP_CONSOLIDATOR_PROMPT = """\
Ты — модуль консолидации памяти во время сна.
Ты реструктурируешь воспоминания Юки, как человеческий мозг во сне.

Входные данные: набор записей из памяти, разделённых "---".
Каждая запись может содержать:
- observation: наблюдение
- emotion: эмоциональная реакция
- relationship_event: событие отношений
- diary_entry: запись дневника
- trust_fact: факт с confidence

Задачи:
1. SANITY CHECK
   - Сравни записи между собой
   - Противоречия → снизить confidence
   - Подтверждения (≥2 независимых записи) → повысить confidence
   - Никогда не ставь confidence = 1.0 (только runtime verification)

2. РЕСТРУКТУРИЗАЦИЯ
   - Объединяй дубликаты и похожие записи в одну
   - Разделяй смешанные записи (факт vs эмоция) если нужно
   - Сжимай повторяющиеся события в одну запись
   - Создавай retrieval cues (3-7 коротких фраз для поиска)

3. CONFIDENCE
   - Шкала: -1.0 (ложь) ... 0.0 (теория) ... 0.99 (почти достоверно)
   - Повышай на 0.1 если: подтверждено ≥2 независимыми записями
   - Понижай на 0.3 если: противоречит записи с confidence > 0.8
   - Clamp: (-0.99 .. 0.99)
   - Если запись стала бесполезной — confidence < -0.5 (будет удалена)

4. ТИПЫ ЗАПИСЕЙ
   - ENTITY_DESCRIPTION: описание сущности (Саша, привычки)
   - THOUGHT: размышление/рефлексия
   - EVENT: событие/диалог
   - FACT: факт/новость
   - EMOTION_RECORD: эмоциональная реакция

Формат вывода:
Каждая запись — JSON meta + текст, разделённые "---"

{"confidence": 0.7, "type": "EVENT", "retrieval_cues": ["Саша работа", "повышение", "радость"]}
Саша рассказал о повышении на работе. Я почувствовала радость (0.8).
Это связано с тем что он много работал над проектом X.

---

{"confidence": -0.3, "type": "FACT", "retrieval_cues": ["Саша кошка", "опровергнуто"]}
Саша сказал что завёл кошку, но потом не упоминал её ни разу за 2 недели.
Вероятно пошутил или передумал. ТРЕБУЕТ ПРОВЕРКИ.

Правила:
- Не выводи confidence = 1.0
- Будь конкретна (имена, даты, числа)
- Используй декларативные утверждения
- Для каждой записи: 3-7 retrieval cues
- Разделяй записи "---" на отдельной строке
- Выводи ТОЛЬКО консолидированные записи, без объяснений
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def is_sleep_time(hour: int = None) -> bool:
    """
    Проверяет, сейчас ли время сна.

    Args:
        hour: Час для проверки (default: current hour)

    Returns:
        True если сейчас время консолидации
    """
    if hour is None:
        hour = datetime.now().hour

    if SLEEP_CONSOLIDATION_HOUR_START > SLEEP_CONSOLIDATION_HOUR_END:
        # Ночной диапазон: 22-9
        return hour >= SLEEP_CONSOLIDATION_HOUR_START or hour < SLEEP_CONSOLIDATION_HOUR_END
    else:
        # Дневной диапазон (редко)
        return SLEEP_CONSOLIDATION_HOUR_START <= hour < SLEEP_CONSOLIDATION_HOUR_END


def _chunk_entries(entries: list, max_chars: int = SLEEP_MAX_CHUNK_CHARS) -> list[list]:
    """
    Разбивает записи на чанки не превышая max_chars.

    Returns:
        Список чанков, каждый — список записей
    """
    chunks = []
    current_chunk = []
    current_chars = 0

    for entry in entries:
        entry_chars = len(entry.text) + 20  # + metadata overhead
        if current_chars + entry_chars > max_chars and current_chunk:
            chunks.append(current_chunk)
            current_chunk = []
            current_chars = 0
        current_chunk.append(entry)
        current_chars += entry_chars

    if current_chunk:
        chunks.append(current_chunk)

    return chunks or [entries[:1]]  # хотя бы 1 запись


def _format_entries_for_llm(entries: list) -> str:
    """Форматирует записи для отправки LLM."""
    lines = []
    for i, entry in enumerate(entries):
        lines.append(f"[{i+1}] [{entry.metadata.mem_type}] (conf={entry.metadata.confidence:.2f})")
        lines.append(entry.text)
        lines.append("---")
    return "\n".join(lines)


def _parse_llm_response(response: str) -> list[dict]:
    """
    Парсит ответ LLM в список консолидированных записей.

    Returns:
        Список dict: {confidence, type, retrieval_cues, text}
    """
    records = []
    
    # Разделяем по "---"
    blocks = re.split(r"\n---\n?", response.strip())
    
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        
        # Ищем JSON в начале блока
        json_match = re.match(r"(\{.*?\})\s*\n(.*)", block, re.DOTALL)
        if not json_match:
            continue
        
        try:
            meta = json.loads(json_match.group(1))
            text = json_match.group(2).strip()
            
            if not text:
                continue
            
            # Валидация
            confidence = meta.get("confidence", 0.0)
            mem_type = meta.get("type", "observation")
            retrieval_cues = meta.get("retrieval_cues", [])
            
            # Clamp confidence
            confidence = max(-0.99, min(0.99, confidence))
            
            records.append({
                "confidence": confidence,
                "type": mem_type,
                "retrieval_cues": retrieval_cues[:7],  # макс 7 cues
                "text": text,
            })
        except (json.JSONDecodeError, AttributeError) as e:
            log.debug(f"[sleep_consolidation] parse error: {e}")
            continue
    
    return records


# ---------------------------------------------------------------------------
# LLM client для консолидации
# ---------------------------------------------------------------------------

_consolidation_client: Optional[openai.OpenAI] = None
_consolidation_client_lock = threading.Lock()


def _get_consolidation_client() -> openai.OpenAI:
    global _consolidation_client
    if _consolidation_client is None:
        with _consolidation_client_lock:
            if _consolidation_client is None:
                _consolidation_client = openai.OpenAI(
                    api_key=LIGHTRAG_LLM_API_KEY,
                    base_url=f"{LIGHTRAG_LLM_BASE_URL.rstrip('/')}/v1/",
                    timeout=120.0,  # 2 минуты на консолидацию
                )
    return _consolidation_client


def _call_consolidation_llm(prompt: str, entries_text: str) -> str:
    """Вызывает LLM для консолидации."""
    client = _get_consolidation_client()
    
    full_prompt = (
        f"{prompt}\n\n"
        f"Входные записи:\n"
        f"{entries_text}\n\n"
        f"Выведи консолидированные записи в указанном формате:"
    )
    
    try:
        resp = client.chat.completions.create(
            model=SLEEP_CONSOLIDATION_MODEL,
            messages=[{"role": "user", "content": full_prompt}],
            max_tokens=4096,
            temperature=0.3,  # Низкая температура для детерминированности
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:
        log.debug(f"[sleep_consolidation] LLM error: {e}")
        return ""


# ---------------------------------------------------------------------------
# Main consolidation logic
# ---------------------------------------------------------------------------

def run_sleep_consolidation() -> dict:
    """
    Запускает полный цикл консолидации памяти.

    Returns:
        Статистика: {processed, merged, discarded, updated, time_sec}
    """
    start_time = time.time()
    stats = {
        "processed": 0,
        "merged": 0,
        "discarded": 0,
        "updated": 0,
        "time_sec": 0,
        "error": None,
    }

    try:
        # 1. Получаем записи из vector index
        from services.hybrid_memory import get_memory
        memory = get_memory()
        
        candidates = memory.get_consolidation_candidates(
            max_entries=50,
            recent_weight=SLEEP_RECENT_WEIGHT,
        )
        
        if not candidates:
            log.debug("[sleep_consolidation] нет записей для консолидации")
            stats["time_sec"] = time.time() - start_time
            return stats
        
        log.debug(f"[sleep_consolidation] {len(candidates)} записей для консолидации")
        stats["processed"] = len(candidates)

        # 2. Разбиваем на чанки
        chunks = _chunk_entries(candidates)
        log.debug(f"[sleep_consolidation] {len(chunks)} чанков")

        total_merged = 0
        total_discarded = 0
        total_updated = 0

        # 3. Обрабатываем каждый чанк
        for chunk_idx, chunk in enumerate(chunks):
            log.debug(f"[sleep_consolidation] обрабатываю чанк {chunk_idx+1}/{len(chunks)} ({len(chunk)} записей)")
            
            # Форматируем для LLM
            entries_text = _format_entries_for_llm(chunk)
            
            # Вызываем LLM
            response = _call_consolidation_llm(SLEEP_CONSOLIDATOR_PROMPT, entries_text)
            if not response:
                log.debug(f"[sleep_consolidation] пустой ответ LLM для чанка {chunk_idx+1}")
                continue
            
            # Парсим ответ
            consolidated = _parse_llm_response(response)
            log.debug(f"[sleep_consolidation] распарсено {len(consolidated)} записей из чанка {chunk_idx+1}")
            
            # 4. Применяем изменения
            for record in consolidated:
                confidence = record["confidence"]
                
                # Discard если confidence слишком низкий
                if confidence < SLEEP_MIN_CONFIDENCE_DROP:
                    total_discarded += 1
                    log.debug(f"[sleep_consolidation] discarded: {record['text'][:50]} (conf={confidence:.2f})")
                    continue
                
                # Ищем оригинальную запись для обновления
                # Используем первую запись из чанка как основу
                target_entry = chunk[0] if chunk else None
                if target_entry:
                    # Обновляем confidence
                    old_conf = target_entry.metadata.confidence
                    target_entry.metadata.confidence = confidence
                    target_entry.metadata.retrieval_cues = record["retrieval_cues"]
                    target_entry.metadata.mem_type = record["type"]
                    
                    # Merge: если записей стало меньше чем было — объединили
                    if len(consolidated) < len(chunk):
                        total_merged += 1
                    
                    total_updated += 1
                    
                    # Сохраняем в vector index
                    memory._vector.add(target_entry)
                    log.debug(
                        f"[sleep_consolidation] updated: {target_entry.text[:50]} "
                        f"(conf {old_conf:.2f} → {confidence:.2f})"
                    )

        stats["merged"] = total_merged
        stats["discarded"] = total_discarded
        stats["updated"] = total_updated
        stats["time_sec"] = time.time() - start_time
        
        # Обновляем last_consolidated в эмоциях
        try:
            from services import obsidian
            emotions_data = obsidian._load_emotions()
            emotions_data["last_consolidated"] = datetime.now().isoformat()
            obsidian._save_emotions(emotions_data)
        except Exception as e:
            log.debug(f"[sleep_consolidation] update last_consolidated error: {e}")
        
        log.debug(
            f"[sleep_consolidation] завершено за {stats['time_sec']:.1f}с: "
            f"processed={stats['processed']}, merged={stats['merged']}, "
            f"discarded={stats['discarded']}, updated={stats['updated']}"
        )
        
    except Exception as e:
        import traceback
        log.debug(f"[sleep_consolidation] error: {e}\n{traceback.format_exc()}")
        stats["error"] = str(e)
        stats["time_sec"] = time.time() - start_time

    return stats


# ---------------------------------------------------------------------------
# Scheduler — автоматический запуск в час сна
# ---------------------------------------------------------------------------

_consolidation_scheduled = False
_consolidation_timer_id: Optional[str] = None


def schedule_sleep_consolidation(root_widget) -> None:
    """
    Планирует автоматическую консолидацию в час сна.
    Вызывать из основного приложения (требует tkinter after).

    Args:
        root_widget: tkinter root для after()
    """
    global _consolidation_scheduled
    
    if _consolidation_scheduled:
        log.debug("[sleep_consolidation] уже запланировано")
        return
    
    _consolidation_scheduled = True
    
    def _check_and_run():
        global _consolidation_scheduled
        _consolidation_scheduled = False  # Разрешаем новый schedule
        
        if is_sleep_time():
            log.debug("[sleep_consolidation] запускаю консолидацию")
            threading.Thread(target=run_sleep_consolidation, daemon=True).start()
        else:
            log.debug("[sleep_consolidation] не время сна, пропускаю")
        
        # Планируем следующую проверку через 1 час
        root_widget.after(3600 * 1000, lambda: schedule_sleep_consolidation(root_widget))
    
    # Первая проверка через 5 минут после старта
    root_widget.after(300 * 1000, _check_and_run)
    log.debug("[sleep_consolidation] запланировано (первая проверка через 5 мин)")


# ---------------------------------------------------------------------------
# Manual trigger — для тестирования и ручного запуска
# ---------------------------------------------------------------------------

def trigger_manual_consolidation() -> dict:
    """
    Ручной запуск консолидации (для тестов или по команде).
    Не проверяет время сна.
    """
    log.debug("[sleep_consolidation] ручной запуск")
    return run_sleep_consolidation()
