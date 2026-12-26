"""
test_fake_game.py — Имитирует игру Бесконечное Лето без её запуска.

Запуск:
    python tests/test_fake_game.py

Что делает:
1. Создаёт фейковый yuki_game_state.json (как будто Ren'Py его написал)
2. Запускает логику endless_summer.py в режиме bridge
3. Показывает, что Юки "видит" в игре и какой запрос уйдёт в LLM
"""

import sys
import json
import time
from pathlib import Path

if __name__ == "__main__":
    # --- Моки ---
    class FakeLog:
        @staticmethod
        def debug(msg): print(f"[DEBUG] {msg}")
        @staticmethod
        def info(msg):  print(f"[INFO]  {msg}")

    class FakeConfig:
        API_KEY = "test-key"
        BASE_URL = "https://fake.local/v1/"
        MODEL = "test-model"

    # Принудительно мокаем openai (даже если установлен в системе)
    class FakeMessage:
        content = '{"action":"advance","reaction":"test ok","emotion":"neutral","note":"test note","characters":[]}'

    class FakeChoice:
        message = FakeMessage()

    class FakeResp:
        choices = [FakeChoice()]

    class FakeComp:
        @staticmethod
        def create(**kw):
            return FakeResp()

    class FakeChat:
        completions = FakeComp()

    class FakeClient:
        chat = FakeChat()

    fake_openai = type(sys)("openai")
    fake_openai.OpenAI = lambda **kw: FakeClient()
    sys.modules["openai"] = fake_openai

    sys.modules["core"] = type(sys)("core")
    sys.modules["core"].log = FakeLog()
    sys.modules["config"] = type(sys)("config")
    sys.modules["config"].API_KEY = FakeConfig.API_KEY
    sys.modules["config"].BASE_URL = FakeConfig.BASE_URL
    sys.modules["config"].MODEL = FakeConfig.MODEL

    sys.path.insert(0, str(Path(__file__).parent.parent))
    from mods.endless_summer import (
        _read_renpy_state,
        _extract_visual_context,
        _extract_chars_from_state,
        _call_llm_from_state,
        _state_hash,
        _GAME_STATE_PATH,
        _reset_log,
    )


    def simulate_scene(who, what, sprites, label="test", in_menu=False, choices=None):
        """Записывает состояние как будто Ren'Py его создал."""
        state = {
            "timestamp": time.time(),
            "who": who,
            "what": what,
            "background": "bg ext_bus" if "bg" in str(sprites) else "",
            "sprites": sprites,
            "label": label,
            "in_menu": in_menu,
            "choices": choices or [],
        }
        _GAME_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state


    def main():
        print("=== FAKE GAME TEST (Visual Context) ===\n")
        _reset_log()

        scenes = [
            ("Семён", "Кажется, я опоздал...", ["bg ext_bus", "s"]),
            ("Семён", "Или нет? В любом случае, пора выходить.", ["bg ext_bus", "s"]),
            ("Славя", "Привет! Ты, наверное, новенький?", ["bg ext_bus", "s"]),
            ("", "", ["bg ext_bus"]),
            ("Алиса", "Эй, ты кто такой?", ["bg ext_road_day", "dv"]),
            ("", "", ["bg ext_road_day", "dv", "owl"], True, ["Ответить грубо", "Ответить вежливо", "Уйти"]),
        ]

        last_hash = None
        for i, (who, what, sprites, *rest) in enumerate(scenes):
            in_menu = rest[0] if len(rest) > 0 else False
            choices = rest[1] if len(rest) > 1 else None

            print(f"--- Scene {i+1} ---")
            state = simulate_scene(who, what, sprites, in_menu=in_menu, choices=choices)

            sh = _state_hash(state)
            if sh == last_hash:
                print("[SKIP] Same state\n")
                continue
            last_hash = sh

            vis = _extract_visual_context(state)
            print(f"Text:   {what[:60] if what else '(empty)'}")
            print(f"BG:     {vis['background_desc'] or vis['background_tag'] or '(none)'}")
            print(f"Chars:  {sorted(vis['characters'])}")
            print(f"Objs:   {sorted(vis['objects'])}")
            print(f"Menu:   {in_menu} {choices if choices else ''}")

            FakeMessage.content = json.dumps(
                {"action": "choose", "choice_index": 0} if in_menu else {"action": "advance"}
            )
            result = _call_llm_from_state(_read_renpy_state())
            assert result and result["action"] == ("choose" if in_menu else "advance")
            if result:
                print(f"LLM:    {json.dumps(result, ensure_ascii=False, indent=2)}")
            else:
                print("LLM:    None (no API)")
            print()

        print("=== TEST COMPLETE ===")


    import tempfile
    import mods.endless_summer as game
    with tempfile.TemporaryDirectory() as tmp:
        _GAME_STATE_PATH = game._GAME_STATE_PATH = Path(tmp) / "state.json"
        game._SESSION_FILE = Path(tmp) / "session.jsonl"
        main()
