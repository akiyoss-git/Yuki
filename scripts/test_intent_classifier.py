#!/usr/bin/env python3
"""Тест intent-классификатора."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.intent_classifier import classify, clear_cache, get_cache_stats, is_command

TEST_CASES = [
    # (фраза, expected_intent, expected_entity_key)
    ("Включи девочку волшебницу мадоку", "play_anime", "title"),
    ("Запусти аниме Пластиковые воспоминания", "play_anime", "title"),
    ("Хочу смотреть аниме", "play_anime", None),
    ("Поставь YOASOBI", "play_music", "artist"),
    ("Включи музыку Ghost", "play_music", "artist"),
    ("Хочу слушать музыку", "play_music", None),
    ("Громче", "control", "action"),
    ("Тише", "control", "action"),
    ("Пауза", "control", "action"),
    ("Какая погода?", "weather", None),
    ("Что там за окном?", "weather", None),
    ("Напомни выпить воду через 30 минут", "set_reminder", "text"),
    ("Поставь напоминание", "set_reminder", None),
    ("Запиши задачу купить хлеб", "add_task", None),
    ("Найди про музыку в памяти", "search", None),
    ("Ты кто?", "question", None),
    ("Что делаешь?", "question", None),
    ("Привет", "chat", None),
    ("Как дела?", "chat", None),
    ("Спасибо", "chat", None),
    ("Блаблабла непонятное", "unknown", None),
]


def main():
    print("🧪 Тест intent-классификатора\n")
    print("=" * 80)

    passed = 0
    failed = 0

    for text, expected_intent, expected_entity in TEST_CASES:
        result = classify(text, use_cache=False)
        intent_ok = result["intent"] == expected_intent
        entity_ok = expected_entity is None or expected_entity in result.get(
            "entities", {}
        )

        status = "✅" if (intent_ok and entity_ok) else "❌"

        if intent_ok and entity_ok:
            passed += 1
        else:
            failed += 1

        entities_str = str(result.get("entities", {}))[:40]
        print(
            f"{status} '{text[:50]:50}' → {result['intent']:15} (ожидалось: {expected_intent})"
        )
        if result["entities"]:
            print(f"   entities: {entities_str}")

    print("=" * 80)
    print(f"\n📊 Результаты: {passed} passed, {failed} failed")

    # Тест is_command
    print("\n🔄 Тест is_command()...")
    command_tests = [
        ("Включи аниме", True),
        ("Громче", True),
        ("Привет", False),
        ("Как дела?", False),
        ("Поставь напоминание", True),
    ]
    for text, expected in command_tests:
        result = is_command(text)
        status = "✅" if result == expected else "❌"
        print(f"   {status} '{text}' → {result} (ожидалось: {expected})")

    # Тест кэша
    print("\n💾 Тест кэша...")
    clear_cache()
    r1 = classify("Включи аниме")
    r2 = classify("Включи аниме")
    stats = get_cache_stats()
    print(
        f"   Первый вызов: {r1['intent']}, второй: {r2['intent']}, кэш: {stats['size']} записей"
    )
    print(f"   {'✅' if r1 == r2 else '❌'} Кэш работает")

    print("\n✅ Готово!")


if __name__ == "__main__":
    main()
