"""Просмотр и управление темами беседы."""
import tkinter as tk
from tkinter import messagebox

from services.continuity import question
from ui.journal import BG, INK, PANEL, PINK, SOFT


def show(root, backend):
    memory = backend.continuity
    win = tk.Toplevel(root, bg=BG)
    win.title("Юки · О чём мы говорили")
    win.resizable(False, False)
    win.bind("<Escape>", lambda _: win.destroy())
    body = tk.Frame(win, bg=BG)
    body.pack(padx=22, pady=18)
    tk.Label(body, text="О чём мы говорили", font=("Segoe UI", 17, "bold"),
             bg=BG, fg=INK).pack(anchor="w")
    current, previous = memory.weeks()
    tk.Label(body, text=f"Фокус за 7 дней  ·  {current} мин     /     Предыдущие 7 дней  ·  {previous} мин",
             bg=BG, fg=SOFT, font=("Segoe UI", 10)).pack(anchor="w", pady=(3, 14))
    frame = tk.Frame(body)
    frame.pack(fill="x")
    rows = tk.Listbox(frame, bg=PANEL, fg=INK, selectbackground=PINK, selectforeground=BG,
                      width=64, height=8, font=("Segoe UI", 11), bd=0, highlightthickness=0,
                      exportselection=False, activestyle="none")
    bar = tk.Scrollbar(frame, command=rows.yview)
    rows.configure(yscrollcommand=bar.set)
    bar.pack(side="right", fill="y")
    rows.pack(side="left", fill="x", expand=True)
    detail = tk.Label(body, bg=BG, fg=INK, justify="left", anchor="w", wraplength=480,
                      height=4, font=("Segoe UI", 11))
    detail.pack(fill="x")
    buttons = tk.Frame(body, bg=BG)
    buttons.pack(fill="x")
    items = []

    def selected():
        indices = rows.curselection()
        return items[indices[0]] if indices else None

    def change(_=None):
        row = selected()
        if row:
            detail.configure(text=question(row)[0])
        else:
            detail.configure(text="Добавь тему в чате, например «/запомни делаю игру про космос».")

    def refresh():
        items[:] = [r for r in memory.topics() if not r.get("project")]
        rows.delete(0, "end")
        for row in items:
            state = "Юки спросила" if row["asked"] else "В планах"
            rows.insert("end", f"  {row['day']}   ·   {state}   ·   {row['text'][:40]}")
        if items:
            rows.selection_set(0)
        change()
        promote.configure(state="normal" if items and memory.enabled else "disabled")
        discuss.configure(state="normal" if items and memory.enabled else "disabled")
        remove.configure(state="normal" if items else "disabled")
        toggle.configure(text="Отключить темы" if memory.enabled else "Включить темы")
        if not memory.available:
            detail.configure(text="Не удалось прочитать .topics.json. Файл оставлен без изменений.")
            toggle.configure(state="disabled")

    def resume():
        row = selected()
        if not row:
            return
        if backend._llm_busy or backend._pending_speak or backend._dialogue_active or backend._away:
            detail.configure(text="Закончи текущий разговор и вернись к теме.")
            return
        if backend._pomo_running and not backend._pomo_paused and backend._pomo_phase == "work":
            detail.configure(text="Сначала поставь помодоро на паузу.")
            return
        line = memory.select(row["id"])
        if line:
            win.destroy()
            backend._broadcast({"type": "show_phrase", "text": line[0], "emotion": line[1]})
            backend._open_user_dialogue()
        else:
            refresh()

    def convert():
        from ui import projects
        row = selected()
        if row and memory.projects.update("activate", row["id"]):
            win.destroy()
            projects.show(root, backend, row["id"])
        else:
            detail.configure(text="Не удалось перенести тему в проекты.")

    def forget():
        row = selected()
        if row and messagebox.askyesno("Забыть тему?", "Удалить запись только из этого списка?",
                                      parent=win):
            if memory.forget(row["id"]):
                refresh()
            else:
                detail.configure(text="Не удалось удалить запись.")

    def switch():
        if memory.toggle():
            refresh()
        else:
            detail.configure(text="Не удалось сохранить настройку.")

    def button(title, fn):
        widget = tk.Button(buttons, text=title, command=fn, relief="flat", fg=INK,
                           bg=PANEL, activebackground=PINK, padx=14, pady=6)
        widget.pack(side="left", padx=(0, 8))
        return widget

    discuss = button("Обсудить", resume)
    promote = button("В проекты", convert)
    remove = button("Забыть тему", forget)
    toggle = button("", switch)
    tk.Label(body, bg=BG, fg=SOFT, anchor="w", justify="left",
             text="Отключение тем приостанавливает подсказки и учёт фокуса.\n"
                  "История диалогов и другие виды памяти хранятся отдельно.").pack(fill="x", pady=(12, 0))
    rows.bind("<<ListboxSelect>>", change)
    rows.bind("<Return>", lambda _: resume())
    refresh()
    return win
