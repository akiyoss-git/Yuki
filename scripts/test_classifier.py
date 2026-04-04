#!/usr/bin/env python3
"""Тест контекст-классификатора."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.context_classifier import classify, clear_cache, get_cache_stats

TEST_CASES = [
    # (title, exe, expected_context)
    ("Visual Studio Code", "code.exe", "working"),
    ("main.py - Visual Studio Code", "code.exe", "working"),
    ("YouTube - anime opening 1920x1080", "chrome.exe", "watching"),
    ("Яндекс.Музыка — YOASOBI", "chrome.exe", "music"),
    ("Spotify - Ghost", "spotify.exe", "music"),
    ("Steam", "steam.exe", "playing"),
    ("Hearthstone", "hearthstone.exe", "playing"),
    ("VK | лента новостей", "firefox.exe", "distracted"),
    ("Reddit - front page", "chrome.exe", "distracted"),
    ("Kinopoisk - Бегущий по лезвию", "chrome.exe", "watching"),
    ("HDRezka - аниме", "chrome.exe", "watching"),
    ("Telegram", "telegram.exe", "telegram"),
    ("Рабочий стол", "explorer.exe", "idle"),
    ("Проводник", "explorer.exe", "idle"),
    ("Ollama App", "ollama app.exe", "working"),
    ("Terminal - Python", "windowsterminal.exe", "working"),
    ("Crunchyroll - Episode 5", "chrome.exe", "watching"),
    ("Netflix", "chrome.exe", "watching"),
    ("Pikabu - свежие", "chrome.exe", "distracted"),
    ("Яндекс.Музыка", "yandex.exe", "music"),
    ("Lineage II", "lineageii.exe", "playing"),
]


def main():
    print("🧪 Тест контекст-классификатора\n")
    print("=" * 70)

    passed = 0
    failed = 0

    for title, exe, expected in TEST_CASES:
        result = classify(title, exe, use_cache=False)
        status = "✅" if result == expected else "❌"

        if result == expected:
            passed += 1
        else:
            failed += 1

        print(
            f"{status} '{title[:40]:40}' + {exe:20} → {result:12} (ожидалось: {expected})"
        )

    print("=" * 70)
    print(f"\n📊 Результаты: {passed} passed, {failed} failed")

    stats = get_cache_stats()
    print(f"💾 Кэш: {stats['size']} записей")

    # Тест кэша
    print("\n🔄 Тест кэша...")
    clear_cache()
    r1 = classify("Visual Studio Code", "code.exe")
    r2 = classify("Visual Studio Code", "code.exe")
    stats = get_cache_stats()
    print(f"   Первый вызов: {r1}, второй: {r2}, кэш: {stats['size']} записей")
    print(f"   {'✅' if r1 == r2 else '❌'} Кэш работает")

    print("\n✅ Готово!")


if __name__ == "__main__":
    main()
