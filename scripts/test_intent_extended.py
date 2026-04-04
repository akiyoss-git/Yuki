#!/usr/bin/env python3
"""Расширенный тест intent-классификатора с реальными фразами."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.intent_classifier import classify

# Реальные фразы из использования
TEST_CASES = [
    # === АНИМЕ ===
    ("Включи аниме", "play_anime"),
    ("Запусти аниме", "play_anime"),
    ("Открой аниме", "play_anime"),
    ("Хочу аниме", "play_anime"),
    ("Хочу смотреть аниме", "play_anime"),
    ("Случайное аниме", "play_anime"),
    ("Рандомное аниме", "play_anime"),
    ("Включи случайное аниме", "play_anime"),
    ("Запусти мадоку", "play_anime"),
    ("Включи девочку волшебницу мадоку", "play_anime"),
    ("Открой аниме на анилибрии", "play_anime"),
    # Аниме - разговоры (НЕ команды)
    ("Аниме", "unknown"),
    ("Люблю аниме", "unknown"),
    ("Смотрел аниме вчера", "unknown"),
    ("Какое аниме посоветуешь", "unknown"),
    ("Ты любишь аниме?", "question"),
    ("Какое аниме ты смотришь?", "question"),
    ("Расскажи про аниме", "unknown"),
    ("Аниме это искусство", "unknown"),
    # === МУЗЫКА ===
    ("Включи музыку", "play_music"),
    ("Поставь музыку", "play_music"),
    ("Хочу музыку", "play_music"),
    ("Поставь YOASOBI", "play_music"),
    ("Включи музыку Ghost", "play_music"),
    ("Хочу слушать музыку", "play_music"),
    ("Включи трек", "play_music"),
    # Музыка - разговоры (НЕ команды)
    ("Музыка", "unknown"),
    ("Люблю музыку", "unknown"),
    ("Какая музыка играет?", "question"),
    ("Тебе нравится эта музыка?", "question"),
    # === УПРАВЛЕНИЕ ===
    ("Громче", "control"),
    ("Тише", "control"),
    ("Пауза", "control"),
    ("Стоп", "control"),
    ("Дальше", "control"),
    ("Следующий трек", "control"),
    ("Переключи", "control"),
    # === ПОГОДА ===
    ("Какая погода?", "weather"),
    ("Что там за окном?", "weather"),
    ("Погода за окном", "weather"),
    ("Температура на улице", "weather"),
    ("Какая температура?", "weather"),
    ("На улице холодно?", "question"),
    # === НАПОМИНАНИЯ ===
    ("Напомни выпить воду", "set_reminder"),
    ("Напомни через 5 минут", "set_reminder"),
    ("Поставь напоминание", "set_reminder"),
    ("Напомни сделать задачу", "set_reminder"),
    ("Напомни позвонить", "set_reminder"),
    # Напоминания - разговоры (НЕ команды)
    ("Напоминания", "unknown"),
    ("У меня много напоминаний", "unknown"),
    # === ЗАДАЧИ ===
    ("Запиши задачу купить хлеб", "add_task"),
    ("Надо сделать уборку", "add_task"),
    ("Добавь задачу позвонить маме", "add_task"),
    ("Задача", "unknown"),
    # === ПОИСК ===
    ("Найди про музыку в памяти", "search"),
    ("Что есть про аниме", "search"),
    ("Покажи в памяти записи", "search"),
    ("Найди", "unknown"),
    # === ДНЕВНИК ===
    ("Запиши в дневник", "add_diary"),
    ("Дневник", "add_diary"),
    ("Запиши этот день", "add_diary"),
    # === ВОПРОСЫ ===
    ("Ты кто?", "question"),
    ("Что делаешь?", "question"),
    ("Как устроена?", "question"),
    ("Кто ты такая?", "question"),
    ("Как тебя зовут?", "question"),
    ("Ты программа?", "question"),
    ("Ты бот?", "question"),
    # === РАЗГОВОР ===
    ("Привет", "chat"),
    ("Как дела?", "chat"),
    ("Спасибо", "chat"),
    ("Здорово", "chat"),
    ("Пока", "chat"),
    ("Доброе утро", "chat"),
    ("Спокойной ночи", "chat"),
    ("Ты молодец", "chat"),
    ("Классно", "chat"),
    ("Угу", "chat"),
    ("Ага", "chat"),
    ("Понятно", "chat"),
    ("Интересно", "chat"),
    ("Звучит хорошо", "chat"),
    ("Не знаю", "chat"),
    ("Может быть", "chat"),
    ("Посмотрим", "chat"),
    ("Ладно", "chat"),
    ("Хорошо", "chat"),
    ("Окей", "chat"),
    ("Да", "chat"),
    ("Нет", "chat"),
    # === НЕИЗВЕСТНОЕ ===
    ("Блаблабла непонятное", "unknown"),
    ("Кхм кхм", "unknown"),
    ("...", "unknown"),
    ("", "unknown"),
    # === СЛОЖНЫЕ СЛУЧАИ ===
    ("Юки включи аниме пожалуйста", "play_anime"),
    ("Можешь включить музыку?", "play_music"),
    ("Сделай потише", "control"),
    ("Прибавь звук", "control"),
    ("Убавь громкость", "control"),
    ("Выключи музыку", "control"),  # скорее pause
    ("Перестань", "control"),
    ("Заткнись", "chat"),  # грубо, но не команда
    ("Молчи", "chat"),
    ("Поспи немного", "chat"),  # не команда
    ("Иди поспи", "chat"),
    ("Спи", "chat"),
]


def main():
    print("🧪 Расширенный тест intent-классификатора\n")
    print("=" * 80)

    passed = 0
    failed = 0
    failed_cases = []

    by_intent = {}

    for text, expected in TEST_CASES:
        result = classify(text)
        intent = result["intent"]
        confidence = result["confidence"]

        # Группируем по intent
        if expected not in by_intent:
            by_intent[expected] = {"total": 0, "passed": 0}
        by_intent[expected]["total"] += 1

        ok = intent == expected
        if ok:
            passed += 1
            by_intent[expected]["passed"] += 1
        else:
            failed += 1
            failed_cases.append((text, expected, intent, confidence))

    # Вывод результатов
    print(
        f"📊 Результаты: {passed}/{passed + failed} passed ({100 * passed / (passed + failed):.1f}%)\n"
    )

    # По категориям
    print("По категориям:")
    for intent, stats in sorted(by_intent.items()):
        pct = 100 * stats["passed"] / stats["total"] if stats["total"] > 0 else 0
        bar = "█" * int(pct / 10)
        print(
            f"  {intent:15} {stats['passed']:3}/{stats['total']:3} ({pct:5.1f}%) {bar}"
        )

    # Ошибки
    if failed_cases:
        print(f"\n❌ Ошибки ({len(failed_cases)}):")
        for text, expected, actual, conf in failed_cases[:20]:  # первые 20
            print(
                f"  '{text[:50]}' → {actual:15} (ожидалось: {expected}, conf={conf:.2f})"
            )

    print("\n" + "=" * 80)
    print("✅ Готово!")


if __name__ == "__main__":
    main()
