"""Дневник проектов с историей шагов и рабочими интервалами."""
import tkinter as tk
from tkinter import messagebox, simpledialog

from services.projects import week
from ui.journal import BG, INK, PANEL, PINK, SOFT

MINT = "#9ce5cd"


def show(root, backend, uid=None):
    memory = backend.continuity
    journal = memory.projects
    win = tk.Toplevel(root, bg=BG)
    win.title("Юки · Дневник проектов")
    win.resizable(False, False)
    win.bind("<Escape>", lambda _: win.destroy())

    def label(parent, text="", color=INK, size=10, bold=False, **kw):
        return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w",
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kw)

    def button(parent, title, action, accent=False):
        widget = tk.Button(parent, text=title, command=action, bg=PINK if accent else PANEL,
                           fg=BG if accent else INK, activebackground=MINT, activeforeground=BG,
                           relief="flat", bd=0, cursor="hand2", font=("Segoe UI", 10),
                           padx=10, pady=6)
        widget.pack(side="left", padx=(0, 6))
        return widget

    head = tk.Frame(win, bg=BG)
    head.pack(fill="x", padx=20, pady=16)
    label(head, "Дневник проектов", INK, 17, True).pack(side="left", padx=(0, 26))
    button(head, "+ Создать", lambda: edit("open"), True)
    button(head, "Обновить", lambda: refresh(selected_id()))
    body = tk.Frame(win, bg=BG)
    body.pack(padx=20, fill="both")
    left = tk.Frame(body, bg=PANEL)
    left.pack(side="left", fill="y", padx=(0, 16))
    label(left, "ПРОЕКТЫ", SOFT, 9, True).pack(anchor="w", padx=12, pady=10)
    listing = tk.Listbox(left, bg=PANEL, fg=INK, selectbackground=PINK, selectforeground=BG,
                         width=23, height=16, bd=0, highlightthickness=0, activestyle="none",
                         font=("Segoe UI", 11), exportselection=False)
    listing.pack(fill="both", expand=True)
    label(left, "● В работе    ✓ Завершён", SOFT, 9).pack(padx=8, pady=10)
    right = tk.Frame(body, bg=BG)
    right.pack(side="left")
    name = label(right, size=14, bold=True, wraplength=460, justify="left")
    name.pack(fill="x")
    step = label(right, color=MINT, size=11, wraplength=460, justify="left")
    step.pack(fill="x", pady=(5, 10))
    controls = tk.Frame(right, bg=BG)
    controls.pack(fill="x")
    plan = button(controls, "Следующий шаг", lambda: edit("step"))
    done = button(controls, "✓ Сделано", lambda: edit("done"), True)
    focus = button(controls, "Фокус · 25 мин", lambda: start())
    stats = label(right, color=SOFT)
    stats.pack(fill="x", pady=(15, 3))
    chart = tk.Canvas(right, bg=PANEL, width=470, height=106, highlightthickness=0)
    chart.pack()
    label(right, "ПОСЛЕДНИЕ РЕЗУЛЬТАТЫ", SOFT, 9, True).pack(anchor="w", pady=(12, 4))
    history = tk.Text(right, bg=PANEL, fg=INK, relief="flat", wrap="word", height=5, width=52,
                      font=("Segoe UI", 10), padx=10, pady=8, cursor="arrow")
    history.pack(fill="x")
    footer = tk.Frame(right, bg=BG)
    footer.pack(fill="x", pady=(12, 0))
    choose = button(footer, "В работу", lambda: apply("release" if is_current() else "activate"))
    close = button(footer, "Завершить проект", lambda: apply("close"))
    remove = button(footer, "Удалить", lambda: forget())
    status = label(win, color=SOFT, wraplength=680, justify="left")
    status.pack(fill="x", padx=20, pady=14)
    rows = []

    def selected():
        indices = listing.curselection()
        return rows[indices[0]] if indices else {}

    def selected_id():
        return selected().get("id")

    def is_current():
        return bool(selected_id() and (journal.current() or {}).get("id") == selected_id())

    def draw(_=None):
        row = selected()
        opened = bool(row and not row.get("closed") and memory.enabled)
        name.configure(text=row.get("text", "С чего начнём?"))
        step.configure(text=("Проект завершён" if row.get("closed") else
                            row.get("step") or ("Выбери следующий шаг." if row else
                            "Создай проект или выбери тему в окне «О чём мы говорили».")))
        for widget in (plan, done, close, focus):
            widget.configure(state="normal" if opened else "disabled")
        choose.configure(text="Снять с фокуса" if is_current() else "В работу",
                         state="normal" if row and memory.enabled else "disabled")
        remove.configure(state="normal" if row else "disabled")
        days = week(row, memory.clock().date())
        peak = max(1, max(value for _, value in days))
        total = sum(row.get("minutes", {}).values())
        stats.configure(text=f"За 7 дней  ·  {sum(v for _, v in days)} мин      За всё время  ·  {total} мин")
        chart.delete("all")
        for i, (day, value) in enumerate(days):
            x = 34 + i * 67
            y = 77 - round(51 * value / peak)
            chart.create_rectangle(x-16, y, x+16, 79, fill=(PINK if i == 6 else MINT) if value else "#484456", width=0)
            chart.create_text(x, y-11, text=str(value), fill=INK, font=("Segoe UI", 9))
            chart.create_text(x, 93, text=day.strftime("%d.%m"), fill=SOFT, font=("Segoe UI", 9))
        history.configure(state="normal")
        history.delete("1.0", "end")
        history.insert("end", "\n".join(f"{e['day']}   ·   {e['text']}" for e in reversed(row.get("log", [])))
                       or "Отмечай сделанные шаги, чтобы видеть здесь прогресс.")
        history.configure(state="disabled")
        status.configure(text=("Учитываются только законченные интервалы. Проект фиксируется в начале каждого."
                               if memory.enabled else "Включи темы в окне «О чём мы говорили»."))

    revision = None

    def refresh(target=None):
        nonlocal revision
        revision = (memory.data, memory.clock().date())
        rows[:] = journal.rows()
        current = (journal.current() or {}).get("id")
        listing.delete(0, "end")
        index = 0
        for i, row in enumerate(rows):
            mark = "✓" if row.get("closed") else "●" if row["id"] == current else "·"
            listing.insert("end", f"  {mark}  {row['text'][:22]}")
            if row["id"] == (target or current):
                index = i
        if rows:
            listing.selection_set(index)
            listing.see(index)
        draw()

    def apply(action, text=""):
        row = journal.update(action, selected_id(), text)
        if not row:
            status.configure(text="Не удалось сохранить. Обнови список и проверь текст до 110 символов.")
            return False
        refresh(row["id"])
        if action in ("done", "close"):
            backend._broadcast({"type": "show_phrase", "celebrate": action, "emotion": "excited" if action == "close" else "wink",
                                "text": "Проект готов! Вот это ты выдал." if action == "close" else "Ещё один шаг. Записала!"})
        return True

    def edit(action):
        prompt = {"open": "Название проекта", "step": "Что сделать дальше?", "done": "Что получилось?"}
        value = simpledialog.askstring("Юки", prompt[action], parent=win,
                                       initialvalue="" if action == "open" else selected().get("step", ""))
        if value and value.strip():
            apply(action, value)

    def start():
        if backend._pomo_running:
            status.configure(text="Таймер уже идёт. Заверши его через меню Юки.")
        elif apply("activate"):
            backend._start_pomo()
            status.configure(text="Таймер запущен. Прогресс обновится после рабочего интервала.")

    def forget():
        if messagebox.askyesno("Удалить проект?", "Удалить проект, его записи и статистику? Общие минуты сохранятся.",
                               parent=win):
            if memory.forget(selected_id()):
                refresh()
            else:
                status.configure(text="Не удалось удалить проект.")

    def poll():
        if revision[0] is not memory.data or revision[1] != memory.clock().date():
            refresh(selected_id())
        win.after(1500, poll)

    listing.bind("<<ListboxSelect>>", draw)
    refresh(uid)
    poll()
    return win
