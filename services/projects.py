"""Записи проектов хранятся вместе с темами, но не вытесняются новыми репликами."""
from datetime import timedelta
import re
from uuid import uuid4


def week(project, today):
    days = project.get("minutes", {})
    return [(date, days.get(date.isoformat(), 0))
            for date in (today - timedelta(days=i) for i in range(6, -1, -1))]


def summary(row):
    if not row:
        return "Выбери проект в меню или напиши /проект и его название."
    if row.get("closed"):
        return "Проект завершён."
    if row.get("step"):
        return "Дальше — " + row["step"]
    if row.get("log"):
        return "Последняя отметка — " + row["log"][-1]["text"]
    return "Пока нет записей. Напиши /шаг и что хочешь сделать."


class ProjectJournal:
    def __init__(self, memory):
        self.memory = memory

    def rows(self):
        return [r for r in self.memory.topics() if r.get("project")]

    def current(self):
        with self.memory.lock:
            if not self.memory.enabled:
                return None
            return next((r for r in self.rows() if r["id"] == self.memory.data.get("active")
                         and not r.get("closed")), None)

    def update(self, action, uid=None, text=""):
        """Все изменения одной записи и активного проекта сохраняются одновременно."""
        from services.continuity import _SECRET
        m = self.memory
        with m.lock:
            if not m.enabled:
                return None
            text = " ".join(text.split())
            if len(text) > 110 or _SECRET.search(text):
                return None
            rows = m.topics()
            active = m.data.get("active")
            day = m.clock().date().isoformat()
            if action == "open":
                if not text:
                    return None
                row = next((r for r in rows if r["text"].casefold() == text.casefold()), None)
                if not row:
                    row = dict(id=uuid4().hex, day=day, text=text, kind="plan", asked="")
                    rows.insert(0, row)
                action = "activate"
            else:
                row = next((r for r in rows if r["id"] == (uid or active)), None)
            if not row:
                return None
            if action == "activate":
                row.update(project=True, closed=False)
                active = row["id"]
            elif action == "close":
                row["closed"] = True
                if row["id"] == active:
                    active = None
            elif action == "release":
                if active != row["id"]:
                    return None
                active = None
            elif not row.get("project") or row.get("closed"):
                return None
            elif action == "step" and text:
                row.update(step=text, asked="", day=day)
            elif action == "done":
                item = text or row.get("step")
                if not item:
                    return None
                row["log"] = (row.get("log", []) + [dict(day=day, text=item)])[-50:]
                row.update(step="", asked=day)
            else:
                return None
            if not m._save(topics=rows, active=active):
                return None
            if m.pending and m.pending[0] == row["id"]:
                m.pending = None
            return row

    def command(self, message):
        match = re.fullmatch(
            r"(?:/|юки[ ,!]+)(проект|шаг|сделал|где остановились|завершить проект)"
            r"(?:[ ,:]+(.+))?", message.strip().rstrip("?!."), re.I)
        if not match:
            return None
        name, text = match[1].casefold(), match[2] or ""
        if name in ("где остановились", "завершить проект") and text:
            return None
        if not self.memory.enabled:
            return "Включи темы в меню «О чём мы говорили»."
        if name == "где остановились":
            return summary(self.current())
        if name in ("проект", "шаг") and not text:
            return "После команды добавь название." if name == "проект" else "Что запланируем?"
        if name != "проект" and not self.current():
            return summary(None)
        action = {"проект": "open", "шаг": "step", "сделал": "done", "завершить проект": "close"}[name]
        row = self.update(action, text=text)
        if not row:
            return "Укажи результат после /сделал." if action == "done" and not text else "Не удалось записать. До 110 символов, без ссылок и секретов."
        return {"open": f"В работе «{row['text']}».", "step": "Записала следующий шаг.",
                "done": "Готово! Отметила в дневнике.", "close": "Проект закрыт. Можно выдохнуть."}[action]
