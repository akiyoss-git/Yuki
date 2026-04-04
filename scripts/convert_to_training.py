#!/usr/bin/env python3
"""Конвертер логов Юки в формат для файнтюна.

Читает старые JSONL файлы из training_data/ и конвертирует в единый формат.
Также генерирует статистику и рекомендации.
"""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

# Добавляем корень проекта в path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import BASE_DIR

TRAINING_DIR = BASE_DIR / "training_data"
OUTPUT_DIR = BASE_DIR / "training_data" / "converted"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

EMOTIONS = {
    "neutral",
    "happy",
    "annoyed",
    "angry",
    "smug",
    "smirk",
    "deadpan",
    "sleepy",
    "pleased",
    "laughing",
    "surprised",
}


def parse_assistant_json(assistant_str: str) -> dict | None:
    """Парсит JSON из assistant поля."""
    try:
        # Пробуем прямой парсинг
        return json.loads(assistant_str)
    except json.JSONDecodeError:
        # Пробуем найти JSON внутри строки
        match = re.search(r"\{[^{}]+\}", assistant_str)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
    return None


def convert_dialogues() -> list[dict]:
    """Конвертирует dialogues.jsonl в стандартный формат."""
    converted = []
    source_file = TRAINING_DIR / "dialogues.jsonl"

    if not source_file.exists():
        print(f"❌ {source_file} не найден")
        return converted

    with source_file.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"⚠️  Строка {line_num}: JSON ошибка — {e}")
                continue

            # Извлекаем ответ
            assistant_raw = data.get("assistant", "")
            assistant_parsed = parse_assistant_json(assistant_raw)

            if not assistant_parsed:
                print(f"⚠️  Строка {line_num}: не распарсен assistant")
                continue

            text = assistant_parsed.get("t", "")
            emotion = assistant_parsed.get("e", "neutral")

            if not text:
                continue

            # Нормализуем эмоцию
            if emotion not in EMOTIONS:
                emotion = "neutral"

            # Формируем стандартный формат
            converted.append(
                {
                    "timestamp": data.get("ts", data.get("timestamp", "")),
                    "type": "dialogue",
                    "context": data.get(
                        "context_hint", data.get("context", "dialogue_reply")
                    ),
                    "system": data.get("system", ""),
                    "history": data.get("history", []),
                    "user": data.get("user", ""),
                    "assistant_text": text,
                    "assistant_emotion": emotion,
                }
            )

    print(f"✅ dialogues.jsonl: {len(converted)} записей")
    return converted


def convert_phrases() -> list[dict]:
    """Конвертирует phrases.jsonl в стандартный формат."""
    converted = []
    source_file = TRAINING_DIR / "phrases.jsonl"

    if not source_file.exists():
        print(f"❌ {source_file} не найден")
        return converted

    with source_file.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"⚠️  Строка {line_num}: JSON ошибка — {e}")
                continue

            assistant_raw = data.get("assistant", "")
            assistant_parsed = parse_assistant_json(assistant_raw)

            if not assistant_parsed:
                print(f"⚠️  Строка {line_num}: не распарсен assistant")
                continue

            text = assistant_parsed.get("t", "")
            emotion = assistant_parsed.get("e", "neutral")

            if not text:
                continue

            if emotion not in EMOTIONS:
                emotion = "neutral"

            converted.append(
                {
                    "timestamp": data.get("ts", data.get("timestamp", "")),
                    "type": "phrase",
                    "context": data.get("context", "idle"),
                    "system": data.get("system", ""),
                    "user": data.get("user", "(фоновый контекст)"),
                    "assistant_text": text,
                    "assistant_emotion": emotion,
                }
            )

    print(f"✅ phrases.jsonl: {len(converted)} записей")
    return converted


def convert_diary() -> list[dict]:
    """Конвертирует diary.jsonl в стандартный формат."""
    converted = []
    source_file = TRAINING_DIR / "diary.jsonl"

    if not source_file.exists():
        print(f"❌ {source_file} не найден")
        return converted

    with source_file.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"⚠️  Строка {line_num}: JSON ошибка — {e}")
                continue

            converted.append(
                {
                    "timestamp": data.get("ts", data.get("timestamp", "")),
                    "type": "diary",
                    "system": data.get("system", ""),
                    "user": data.get("user", ""),
                    "assistant_text": data.get("assistant", ""),
                }
            )

    print(f"✅ diary.jsonl: {len(converted)} записей")
    return converted


def convert_memory() -> list[dict]:
    """Конвертирует memory.jsonl в стандартный формат."""
    converted = []
    source_file = TRAINING_DIR / "memory.jsonl"

    if not source_file.exists():
        print(f"❌ {source_file} не найден")
        return converted

    with source_file.open(encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"⚠️  Строка {line_num}: JSON ошибка — {e}")
                continue

            converted.append(
                {
                    "timestamp": data.get("ts", data.get("timestamp", "")),
                    "type": "memory",
                    "system": data.get("system", ""),
                    "user": data.get("user", ""),
                    "assistant_text": data.get("assistant", ""),
                    "section": data.get("section", ""),
                }
            )

    print(f"✅ memory.jsonl: {len(converted)} записей")
    return converted


def analyze_data(all_dialogues: list, all_phrases: list) -> None:
    """Анализирует данные и выводит статистику."""
    print("\n" + "=" * 50)
    print("📊 СТАТИСТИКА")
    print("=" * 50)

    # Эмоции в диалогах
    dialogue_emotions = Counter(d["assistant_emotion"] for d in all_dialogues)
    print(f"\n💬 Диалоги ({len(all_dialogues)}):")
    for emotion, count in dialogue_emotions.most_common():
        bar = "█" * (count // 5)
        print(f"   {emotion:12} {count:4} {bar}")

    # Эмоции в фразах
    phrase_emotions = Counter(p["assistant_emotion"] for p in all_phrases)
    print(f"\n🎯 Фразы ({len(all_phrases)}):")
    for emotion, count in phrase_emotions.most_common():
        bar = "█" * (count // 5)
        print(f"   {emotion:12} {count:4} {bar}")

    # Контексты
    dialogue_contexts = Counter(d["context"] for d in all_dialogues)
    print(f"\n📁 Контексты диалогов:")
    for ctx, count in dialogue_contexts.most_common(10):
        bar = "█" * (count // 10)
        print(f"   {ctx:20} {count:4} {bar}")

    phrase_contexts = Counter(p["context"] for p in all_phrases)
    print(f"\n📁 Контексты фраз:")
    for ctx, count in phrase_contexts.most_common(10):
        bar = "█" * (count // 5)
        print(f"   {ctx:20} {count:4} {bar}")

    # Рекомендации
    print("\n" + "=" * 50)
    print("📋 РЕКОМЕНДАЦИИ")
    print("=" * 50)

    total_dialogues = len(all_dialogues)
    total_phrases = len(all_phrases)

    if total_dialogues < 500:
        need = 500 - total_dialogues
        print(f"\n⚠️  Диалоги: нужно ещё ~{need} примеров (сейчас {total_dialogues})")
    else:
        print(f"\n✅ Диалоги: достаточно ({total_dialogues})")

    if total_phrases < 200:
        need = 200 - total_phrases
        print(f"⚠️  Фразы: нужно ещё ~{need} примеров (сейчас {total_phrases})")
    else:
        print(f"✅ Фразы: достаточно ({total_phrases})")

    # Проверка разнообразия эмоций
    if len(dialogue_emotions) < 8:
        missing = EMOTIONS - set(dialogue_emotions.keys())
        if missing:
            print(f"⚠️  Мало разнообразия эмоций: нет {', '.join(missing)}")

    # Проверка контекстов
    if len(phrase_contexts) < 5:
        print(f"⚠️  Мало разнообразия контекстов для фраз")


def save_converted(dialogues: list, phrases: list, diary: list, memory: list) -> None:
    """Сохраняет конвертированные данные."""
    # Сохраняем в едином формате
    with (OUTPUT_DIR / "dialogues_converted.jsonl").open("w", encoding="utf-8") as f:
        for d in dialogues:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    with (OUTPUT_DIR / "phrases_converted.jsonl").open("w", encoding="utf-8") as f:
        for p in phrases:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    with (OUTPUT_DIR / "diary_converted.jsonl").open("w", encoding="utf-8") as f:
        for d in diary:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    with (OUTPUT_DIR / "memory_converted.jsonl").open("w", encoding="utf-8") as f:
        for m in memory:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    print(f"\n💾 Сохранено в {OUTPUT_DIR}")


def main():
    print("🔄 Конвертация training data...\n")

    dialogues = convert_dialogues()
    phrases = convert_phrases()
    diary = convert_diary()
    memory = convert_memory()

    analyze_data(dialogues, phrases)
    save_converted(dialogues, phrases, diary, memory)

    print("\n✅ Готово!")


if __name__ == "__main__":
    main()
