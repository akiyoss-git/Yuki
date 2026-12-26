"""
test_es_bridge.py — Тестирует Ren'Py bridge для endless_summer мода.

Запуск:
    python -m pytest tests/test_es_bridge.py

Что проверяет:
1. Чтение yuki_game_state.json
2. Дедупликацию состояний (не обрабатывать тот же слайд дважды)
3. Извлечение имён персонажей из тегов Ren'Py
4. Формирование промпта для LLM
"""

import sys
import json
import time
from pathlib import Path

import pytest
from unittest.mock import MagicMock
from mods import endless_summer as game


@pytest.fixture(autouse=True)
def isolated_game(tmp_path, monkeypatch):
    monkeypatch.setattr("config.MODEL", "test-model", raising=False)
    monkeypatch.setattr(game, "_GAME_STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(game, "_SESSION_FILE", tmp_path / "session.jsonl")
    monkeypatch.setattr(game, "_game_log", [])
    monkeypatch.setattr(game, "_known_characters", set())


def create_fake_state(**overrides) -> dict:
    """Создаёт тестовое состояние игры."""
    return {
        "timestamp": time.time(),
        "who": "Семён",
        "what": "Кажется, я опоздал...",
        "background": "bg ext_bus",
        "sprites": ["bg ext_bus", "s normal", "dv angry"],
        "label": "day1_start",
        "in_menu": False,
        "choices": [],
        **overrides,
    }


def test_read_state():
    print("\n=== TEST: _read_renpy_state ===")
    state = create_fake_state()
    game._GAME_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    result = game._read_renpy_state()
    assert result is not None, "Не удалось прочитать state"
    assert result["who"] == "Семён"
    assert result["what"] == "Кажется, я опоздал..."
    print("[OK] JSON works")


def test_state_hash():
    print("\n=== TEST: _state_hash / дедупликация ===")
    s1 = create_fake_state()
    s2 = create_fake_state(what="Другой текст")
    s3 = create_fake_state()

    h1 = game._state_hash(s1)
    h2 = game._state_hash(s2)
    h3 = game._state_hash(s3)

    assert h1 == h3, "Одинаковые состояния должны давать одинаковый хеш"
    assert h1 != h2, "Разные состояния должны давать разный хеш"
    print("[OK] Deduplication works (hashes match/differ correctly)")


def test_extract_chars():
    print("\n=== TEST: _extract_chars_from_state ===")
    # Ren'Py get_showing_tags возвращает только имя тега, без атрибутов
    state = create_fake_state(sprites=["bg ext_bus", "s", "dv", "mi", "us"])
    chars = game._extract_chars_from_state(state)

    assert "Славя" in chars, f"Expected Slavya, got: {chars}"
    assert "Алиса" in chars, f"Expected Alisa, got: {chars}"
    assert "Мику" in chars, f"Expected Miku, got: {chars}"
    assert "Ульяна" in chars, f"Expected Ulyana, got: {chars}"
    assert "bg ext_bus" not in chars, "Background should not be in characters"
    print(f"[OK] Characters recognized: {sorted(chars)}")


def test_menu_state():
    print("\n=== TEST: меню выбора ===")
    state = create_fake_state(
        who="",
        what="",
        in_menu=True,
        choices=["Пойти на площадь", "Остаться в домике", "Погулять по лагерю"],
        sprites=["bg int_house_of_mt"],
    )
    game._GAME_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    result = game._read_renpy_state()
    assert result["in_menu"] is True
    assert len(result["choices"]) == 3
    print(f"[OK] Menu recognized: {result['choices']}")


def test_prompt_building(monkeypatch):
    print("\n=== TEST: формирование промпта (без LLM) ===")
    game._reset_log()
    state = create_fake_state(
        who="Алиса",
        what="Ну что, поехали?",
        sprites=["bg ext_road_day", "dv grin"],
    )
    api = MagicMock()
    monkeypatch.setitem(sys.modules, "openai", api)
    create = api.OpenAI.return_value.chat.completions.create
    create.return_value.choices[0].message.content = '{"action":"advance"}'
    result = game._call_llm_from_state(state)
    assert result["action"] == "advance"
    prompt = create.call_args.kwargs["messages"][-1]["content"]
    assert state["who"] in prompt
    assert state["what"] in prompt


def test_menu_indices(monkeypatch):
    api = MagicMock()
    monkeypatch.setitem(sys.modules, "openai", api)
    create = api.OpenAI.return_value.chat.completions.create
    message = create.return_value.choices[0].message
    state = create_fake_state(in_menu=True, choices=["Да", "Нет"])
    message.content = '{"action":"choose","choice_index":1}'
    assert game._call_llm_from_state(state)["choice_index"] == 1
    assert "0. Да" in create.call_args.kwargs["messages"][-1]["content"]
    message.content = '{"action":"choose","choice_index":2}'
    assert game._call_llm_from_state(state) is None
    assert game._state_hash(state) != game._state_hash(dict(state, choices=["Нет"]))


def test_play_loop_handles_first_state_once(monkeypatch):
    stop, pause = MagicMock(), MagicMock()
    stop.is_set.return_value = False
    monkeypatch.setattr(game, "_stop_event", stop)
    monkeypatch.setattr(game, "_pause_event", pause)
    monkeypatch.setattr(game, "_find_game_hwnd", lambda: 1)
    monkeypatch.setattr(game, "_grab_window", MagicMock(return_value=None))
    state = create_fake_state()
    def read():
        if read.calls == 2:
            stop.is_set.return_value = True
        read.calls += 1
        return state
    read.calls = 0
    monkeypatch.setattr(game, "_read_renpy_state", read)
    click = MagicMock()
    monkeypatch.setattr(game, "_move_and_click", click)
    monkeypatch.setattr(game, "_call_llm_from_state", lambda s: {"action": "advance"})
    game._play_loop(MagicMock())
    click.assert_called_once()
