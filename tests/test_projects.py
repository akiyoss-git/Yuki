from datetime import datetime, timedelta

from services.continuity import Continuity
from services.projects import week


def test_project_round_trip_and_commands(tmp_path):
    path = tmp_path / "topics.json"
    journal = Continuity(path).projects
    assert journal.command("Юки, проект Эхо рода")
    assert journal.command("/шаг Добавить портал")
    assert "Добавить портал" in journal.command("Юки, где остановились?")
    journal = Continuity(path).projects
    assert journal.current()["step"] == "Добавить портал"
    journal.command("/сделал")
    assert journal.current()["log"][-1]["text"] == "Добавить портал"
    assert not journal.current()["step"]
    journal.command("/завершить проект")
    assert not journal.current()
    journal.command("/проект эхо рода")
    assert len(journal.rows()) == 1
    assert "Добавить портал" in journal.command("/где остановились")


def test_topics_retention_and_closed_projects(tmp_path):
    now = datetime(2026, 12, 21, 12)
    path = tmp_path / "topics.json"
    memory = Continuity(path, lambda: now)
    memory.remember("Делаю свой рогалик")
    uid = memory.topics()[0]["id"]
    journal = memory.projects
    journal.update("activate", uid)
    journal.update("step", text="Нарисовать босса")
    assert not memory.remember("Делаю свой рогалик", explicit=True)
    for i in range(40):
        memory.remember(f"Делаю проект номер {i}")
    assert len(memory.topics()) == 25
    assert journal.current()["id"] == uid
    assert "Нарисовать босса" in memory.context("Как там рогалик?")
    journal.update("close", uid)
    assert not memory.context("Как там рогалик?")
    now += timedelta(days=1)
    assert memory.select(uid) is None
    assert "Нарисовать босса" not in memory.select()[0]


def test_focus_by_id_and_week_boundary(tmp_path):
    now = datetime(2026, 12, 21, 12)
    memory = Continuity(tmp_path / "topics.json", lambda: now)
    first = memory.projects.update("open", text="Alpha")
    memory.projects.update("open", text="Beta")
    memory.focus_completed(25, first["id"])
    assert not memory.projects.current().get("minutes")
    row = next(r for r in memory.projects.rows() if r["id"] == first["id"])
    assert week(row, now.date())[-1][1] == 25
    assert not sum(v for _, v in week(row, now.date() + timedelta(days=7)))
    assert memory.forget(first["id"])
    memory.focus_completed(10, first["id"])
    assert len(memory.projects.rows()) == 1 and memory.weeks() == (35, 0)
    assert memory.forget(memory.projects.current()["id"])
    assert memory.projects.current() is None


def test_project_constraints_and_disabled_memory(tmp_path):
    memory = Continuity(tmp_path / "topics.json")
    journal = memory.projects
    assert not journal.update("open", text=" ")
    assert not journal.update("open", text="я" * 111)
    assert not journal.update("open", text="пароль 123")
    assert not journal.command("мой проект готов")
    assert not journal.command("Юки, заверши проект потом")
    journal.command("/проект Луна")
    assert not journal.update("done")
    assert journal.update("release")
    assert not journal.current()
    memory.toggle()
    assert not journal.update("open", text="Солнце")
    assert len(journal.rows()) == 1


def test_step_reopens_one_followup(tmp_path):
    now = datetime(2026, 12, 21, 12)
    memory = Continuity(tmp_path / "topics.json", lambda: now)
    journal = memory.projects
    journal.command("/проект Созвездие")
    journal.command("/шаг Собрать прототип")
    now += timedelta(days=1)
    assert "Собрать прототип" in memory.select()[0]
    journal.command("/сделал")
    now += timedelta(days=1)
    assert memory.select() is None
    journal.command("/шаг Позвать друзей")
    assert memory.select() is None
    now += timedelta(days=1)
    assert "Позвать друзей" in memory.select()[0]
