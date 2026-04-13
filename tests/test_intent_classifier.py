"""Integration tests for intent_classifier using local qwen3:8b via Ollama.

Run with:
    pytest tests/test_intent_classifier.py -v

Requires Ollama running at localhost:11434 with qwen3:8b pulled.
Tests are skipped automatically if Ollama is unavailable.
"""

import pytest
import openai

# ---------------------------------------------------------------------------
# Availability check
# ---------------------------------------------------------------------------

def _ollama_available() -> bool:
    try:
        client = openai.OpenAI(
            base_url="http://localhost:11434/v1/",
            api_key="ollama",
            timeout=3.0,
        )
        client.models.list()
        return True
    except Exception:
        return False


requires_ollama = pytest.mark.skipif(
    not _ollama_available(),
    reason="Ollama not available at localhost:11434",
)

# ---------------------------------------------------------------------------
# Fixture: patch classifier to use qwen3:8b locally
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def patch_classifier(monkeypatch):
    import core.intent_classifier as clf

    # qwen3:8b использует ~420 токенов на внутренний thinking даже с think=False,
    # поэтому нужен большой max_tokens и длинный timeout
    ollama_client = openai.OpenAI(
        base_url="http://localhost:11434/v1/",
        api_key="ollama",
        timeout=120.0,
    )
    monkeypatch.setattr(clf, "_client", ollama_client)
    monkeypatch.setattr(clf, "CLASSIFIER_MODEL", "qwen3:8b")
    monkeypatch.setattr(clf, "CLASSIFIER_MAX_TOKENS", 600)
    monkeypatch.setattr(clf, "_LLM_EXTRA_BODY", {"think": False})
    clf.clear_cache()
    yield
    clf.clear_cache()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def classify(text: str) -> dict:
    from core.intent_classifier import classify as _classify
    return _classify(text, use_cache=False)


# ---------------------------------------------------------------------------
# play_anime
# ---------------------------------------------------------------------------

@requires_ollama
class TestPlayAnime:
    def test_direct_command(self):
        r = classify("Включи аниме")
        assert r["intent"] == "play_anime", r

    def test_informal_lets_watch(self):
        # "Давай посмотрим аниме" — неоднозначная фраза без явного глагола команды.
        # Допустимы play_anime или chat (но не question/weather/etc.)
        r = classify("Давай посмотрим аниме")
        assert r["intent"] in ("play_anime", "chat", "unknown"), r
        # При этом НЕ должна быть совсем посторонней командой
        assert r["intent"] not in ("weather", "control", "play_music", "set_reminder"), r

    def test_launch_verb(self):
        r = classify("Запусти аниме")
        assert r["intent"] == "play_anime", r

    def test_with_title_extracts_entity(self):
        r = classify("Запусти мадоку")
        assert r["intent"] == "play_anime", r
        assert r["entities"].get("title"), r

    def test_random_anime(self):
        r = classify("Включи случайное аниме")
        assert r["intent"] == "play_anime", r

    def test_question_is_not_command(self):
        # "Какое аниме посоветуешь?" — это вопрос, не команда
        r = classify("Какое аниме посоветуешь?")
        assert r["intent"] != "play_anime", r

    def test_love_statement_is_not_command(self):
        r = classify("Люблю аниме")
        assert r["intent"] != "play_anime", r


# ---------------------------------------------------------------------------
# play_music
# ---------------------------------------------------------------------------

@requires_ollama
class TestPlayMusic:
    def test_direct_music(self):
        r = classify("Включи музыку")
        assert r["intent"] == "play_music", r

    def test_put_artist(self):
        r = classify("Поставь YOASOBI")
        assert r["intent"] == "play_music", r
        assert r["entities"].get("artist"), r

    def test_what_is_playing_is_question(self):
        r = classify("Какая музыка сейчас играет?")
        assert r["intent"] != "play_music", r


# ---------------------------------------------------------------------------
# control
# ---------------------------------------------------------------------------

@requires_ollama
class TestControl:
    def test_louder(self):
        r = classify("Громче")
        assert r["intent"] == "control", r
        assert r["entities"].get("action") == "louder", r

    def test_quieter(self):
        r = classify("Тише")
        assert r["intent"] == "control", r
        assert r["entities"].get("action") == "quieter", r

    def test_pause(self):
        r = classify("Пауза")
        assert r["intent"] == "control", r

    def test_next_track(self):
        r = classify("Следующий трек")
        assert r["intent"] == "control", r
        assert r["entities"].get("action") == "next", r

    def test_next_short(self):
        r = classify("Дальше")
        assert r["intent"] == "control", r


# ---------------------------------------------------------------------------
# weather
# ---------------------------------------------------------------------------

@requires_ollama
class TestWeather:
    def test_whats_the_weather(self):
        r = classify("Какая погода?")
        assert r["intent"] == "weather", r

    def test_outside(self):
        r = classify("Что там за окном?")
        assert r["intent"] == "weather", r

    def test_temperature(self):
        r = classify("Какая температура сейчас?")
        assert r["intent"] == "weather", r


# ---------------------------------------------------------------------------
# set_reminder
# ---------------------------------------------------------------------------

@requires_ollama
class TestReminder:
    def test_remind_me(self):
        r = classify("Напомни выпить таблетки")
        assert r["intent"] == "set_reminder", r

    def test_set_reminder(self):
        r = classify("Поставь напоминание через час")
        assert r["intent"] == "set_reminder", r


# ---------------------------------------------------------------------------
# chat
# ---------------------------------------------------------------------------

@requires_ollama
class TestChat:
    def test_hello(self):
        r = classify("Привет")
        assert r["intent"] == "chat", r

    def test_good_morning(self):
        r = classify("Доброе утро")
        assert r["intent"] == "chat", r

    def test_thanks(self):
        r = classify("Спасибо")
        assert r["intent"] == "chat", r

    def test_good_night(self):
        r = classify("Спокойной ночи")
        assert r["intent"] == "chat", r


# ---------------------------------------------------------------------------
# question
# ---------------------------------------------------------------------------

@requires_ollama
class TestQuestion:
    def test_who_are_you(self):
        r = classify("Ты кто?")
        assert r["intent"] == "question", r

    def test_what_are_you_doing(self):
        r = classify("Что делаешь?")
        assert r["intent"] == "question", r

    def test_are_you_a_bot(self):
        r = classify("Ты бот?")
        assert r["intent"] == "question", r


# ---------------------------------------------------------------------------
# is_command helper
# ---------------------------------------------------------------------------

@requires_ollama
class TestIsCommand:
    def test_anime_is_command(self):
        from core.intent_classifier import is_command
        assert is_command("Включи аниме") is True

    def test_hello_is_not_command(self):
        from core.intent_classifier import is_command
        assert is_command("Привет") is False

    def test_question_is_not_command(self):
        from core.intent_classifier import is_command
        assert is_command("Как дела?") is False


# ---------------------------------------------------------------------------
# confidence threshold
# ---------------------------------------------------------------------------

@requires_ollama
class TestConfidence:
    def test_clear_commands_have_high_confidence(self):
        cases = [
            "Включи аниме",
            "Громче",
            "Привет",
        ]
        for phrase in cases:
            r = classify(phrase)
            assert r["confidence"] >= 0.6, f"{phrase!r} → confidence={r['confidence']}"

    def test_result_structure(self):
        r = classify("Включи музыку")
        assert "intent" in r
        assert "confidence" in r
        assert "entities" in r
        assert isinstance(r["confidence"], float)
        assert 0.0 <= r["confidence"] <= 1.0
