from datetime import datetime, timedelta

from services.continuity import Continuity, candidate


def test_project_after_restart_and_reply(tmp_path):
    now = datetime(2026, 12, 21, 13)
    path = tmp_path / "topics.json"
    memory = Continuity(path, lambda: now)
    assert memory.remember("Делаю игру про космос")
    assert not memory.remember("делаю игру про космос!")
    assert memory.select() is None
    now += timedelta(days=1)
    memory = Continuity(path, lambda: now)
    assert "игру про космос" in memory.select()[0]
    assert "игру про космос" in memory.context("Уже почти готово!")
    assert not memory.context("Что ещё?")
    assert not memory.select()
    now += timedelta(days=1)
    assert not Continuity(path, lambda: now).select()


def test_explicit_priority_expiry_deletion(tmp_path):
    now = datetime(2026, 12, 21, 14)
    memory = Continuity(tmp_path / "topics.json", lambda: now)
    assert memory.remember("Волнуюсь перед защитой диплома", explicit=True)
    assert memory.remember("Пишу приложение для учёта расходов")
    now += timedelta(days=1)
    assert memory.select()[1] == "sad"
    assert not memory.select()
    now += timedelta(minutes=6)
    assert not memory.context("Нормально")
    assert "Волнуюсь" in memory.context("Рассказать о защите диплома?")
    assert memory.forget(memory.topics()[1]["id"])
    assert not memory.context("защита диплома")
    now += timedelta(days=8)
    assert memory.select() is None


def test_filters_and_opt_out(tmp_path):
    for text in ("Я пишу пароль 123", "Я пишу код?", "Секрет", "Я не делаю игру",
                 "Завтра попробую https://example.org", "Делаю " + "х" * 140):
        assert not candidate(text)
    path = tmp_path / "topics.json"
    memory = Continuity(path)
    assert memory.toggle()
    assert not Continuity(path).enabled
    assert not memory.remember("Делаю тестовый проект")
    memory.focus_completed(25)
    assert memory.weeks() == (0, 0)


def test_capacity_and_manual_selection(tmp_path):
    memory = Continuity(tmp_path / "topics.json")
    for n in range(26):
        memory.remember(f"Делаю проект номер {n}")
    assert len(memory.topics()) == 24
    uid = memory.topics()[0]["id"]
    assert memory.select(uid)
    assert memory.forget(uid)
    assert not memory.context("Супер")
    assert not memory.select(uid)


def test_focus_rollover_and_weekly_question(tmp_path):
    now = datetime(2026, 12, 13, 14)
    memory = Continuity(tmp_path / "topics.json", lambda: now)
    memory.focus_completed(25)
    now += timedelta(days=8)
    memory.focus_completed(50)
    memory.focus_completed(25)
    assert memory.weeks() == (75, 25)
    assert "75 мин" in memory.select()[0]
    assert not memory.select()
    now += timedelta(days=15)
    assert memory.weeks() == (0, 0)


def test_preserve_broken_data(tmp_path):
    path = tmp_path / "topics.json"
    path.write_text("{")
    memory = Continuity(path)
    assert not memory.available
    assert not memory.remember("Делаю новый проект")
    assert path.read_text() == "{"


def test_mood_fades_and_mixed_reactions_reset():
    from datetime import timezone
    from services.mood import active, baseline

    now = datetime(2026, 12, 21, 14, tzinfo=timezone.utc)
    rows = [{"timestamp": now.isoformat(), "emotion": name, "intensity": .6}
            for name in ("love", "excited", "happy")]
    assert baseline(active(rows, now)) == "happy"
    assert active(rows, now + timedelta(hours=1))[0] == ("love", .3)
    assert baseline(active(rows, now + timedelta(minutes=110))) == "neutral"
    assert not active(rows, now + timedelta(hours=2))
    rows[-1]["emotion"] = "sad"
    assert baseline(active(rows, now)) == "neutral"
    assert not active([{}, {"timestamp": "bad"}], now)
