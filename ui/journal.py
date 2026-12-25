"""Локальный журнал реплик и альбом эмоций Юки."""
from collections import Counter
from datetime import datetime
import tkinter as tk

from PIL import ImageTk

from config import VALID_EMOTIONS
from ui import sprites

NAMES = {
    "neutral": "Спокойствие", "happy": "Радость", "annoyed": "Досада",
    "angry": "Злость", "smug": "Довольство", "smirk": "Усмешка",
    "deadpan": "Невозмутимость", "sleepy": "Сонливость", "pleased": "Улыбка",
    "laughing": "Смех", "surprised": "Удивление", "confused": "Замешательство",
    "crying": "Слёзы", "determined": "Решимость", "embarrassed": "Смущение",
    "excited": "Восторг", "love": "Нежность", "nervous": "Волнение",
    "sad": "Грусть", "scared": "Испуг", "tired": "Усталость", "wink": "Подмигивание",
}
BG, PANEL, INK, SOFT, PINK = "#191823", "#252333", "#fff7ef", "#bbb4cc", "#ffacc4"


def show(root):
    from services import obsidian
    history = list(reversed(obsidian.load_emotion_history(24)))
    entries = [e for e in history if e.get("emotion") in VALID_EMOTIONS]
    album = [{"emotion": key} for key in sorted(VALID_EMOTIONS, key=NAMES.get)]
    counts = Counter(e["emotion"] for e in entries)
    win = tk.Toplevel(root, bg=BG)
    win.title("Юки · Настроение")
    win.resizable(False, False)
    win.bind("<Escape>", lambda _: win.destroy())
    head = tk.Frame(win, bg=BG)
    head.pack(fill="x", padx=22, pady=(18, 12))
    tk.Label(head, text="Мой день", font=("Segoe UI", 18, "bold"), fg=INK, bg=BG).pack(side="left")
    tk.Label(head, text=f"24 часа   /   {len(entries)} записей", font=("Segoe UI", 10),
             fg=SOFT, bg=BG).pack(side="right")
    body = tk.Frame(win, bg=BG)
    body.pack(padx=22, pady=(0, 20))
    left = tk.Frame(body, bg=PANEL)
    left.pack(side="left", fill="y")
    portrait = tk.Label(left, bg=PANEL)
    portrait.pack(pady=(15, 0))
    caption = tk.Label(left, fg=PINK, bg=PANEL, font=("Segoe UI", 14, "bold"))
    caption.pack(pady=5)
    quote = tk.Label(left, font=("Segoe UI", 10), wraplength=250, width=35,
                     fg=INK, bg=PANEL, justify="center")
    quote.pack(padx=8, pady=(0, 12))
    right = tk.Frame(body, bg=BG)
    right.pack(side="left", padx=(18, 0), fill="y")
    tabs = tk.Frame(right, bg=BG)
    tabs.pack(fill="x", pady=(0, 10))
    rows = tk.Listbox(right, bg=BG, fg=INK, selectbackground=PINK, selectforeground=BG,
                      bd=0, highlightthickness=0, font=("Segoe UI", 11), width=29,
                      height=16, activestyle="none", exportselection=False)
    scroll = tk.Scrollbar(right, command=rows.yview)
    scroll.pack(side="right", fill="y")
    rows.configure(yscrollcommand=scroll.set)
    rows.pack(side="left", fill="both", expand=True)
    visible = []

    def select(_=None):
        if not rows.curselection():
            return
        entry = visible[rows.curselection()[0]]
        key = entry["emotion"]
        img = sprites.compose_sprite_rgba(key, "not shy")
        if img:
            thumb = img.copy()
            thumb.thumbnail((240, 240))
            portrait.photo = ImageTk.PhotoImage(thumb, master=win)
            portrait.configure(image=portrait.photo)
        caption.configure(text=NAMES[key])
        quote.configure(text=entry.get("trigger") or f"За последние сутки — {counts[key]}")

    def render(data):
        visible[:] = data
        rows.delete(0, "end")
        for entry in visible:
            key = entry["emotion"]
            stamp = entry.get("timestamp")
            prefix = datetime.fromisoformat(stamp).astimezone().strftime("%H:%M") if stamp else "  "
            rows.insert("end", f"  {prefix}    {NAMES[key]}")
        rows.selection_set(0)
        rows.yview_moveto(0)
        select()

    rows.bind("<<ListboxSelect>>", select)
    for title, data in (("История", entries), ("Все эмоции", album)):
        tk.Button(tabs, text=title, command=lambda d=data: render(d), state="normal" if data else "disabled",
                  bg=PANEL, fg=INK, relief="flat", padx=12, pady=5,
                  activebackground=PINK).pack(side="left", padx=(0, 6))
    render(entries or album)
    return win
