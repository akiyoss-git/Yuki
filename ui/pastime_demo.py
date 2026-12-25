"""Автономный просмотр сцен. Никаких фоновых сервисов."""
import tkinter as tk

from client.pastimes import POSES, LABELS
from mixins.blink_stretch import BlinkStretchMixin
from ui.pastimes import Props

BG = "#1c192c"
PINK = "#ffa8c7"
INK = "#fff6ee"
EXTRAS = {"frown": ("Хмурюсь", "angry"), "speech": ("Речь · пример", "neutral"),
          "look": ("Поводи мышкой рядом со мной", "neutral"),
          "listen": ("Слушаю · пример", "neutral"),
          "blush": ("Смущаюсь", "embarrassed")}
MODES = (*LABELS, *EXTRAS)


class Preview(BlinkStretchMixin):
    def __init__(self, root):
        self.root = root
        root.title("Юки · Чем заняться?")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.index = 0
        self.auto = True
        self.next_job = None
        self._stretching = False
        self._current_emotion = "neutral"
        self._current_shy = "not shy"
        self._current_hands = ()
        self._sprite_size = self._fade_job = None
        self._sleeping = False
        self.title = tk.Label(root, bg=BG, fg=INK, font=("Segoe UI", 18, "bold"))
        self.title.pack(pady=(15, 0))
        self.canvas = tk.Canvas(root, bg=BG, width=398, height=331, highlightthickness=0)
        self.canvas.pack()
        for x, y, r in [(52, 48, 2), (342, 84, 3), (110, 82, 2), (303, 32, 2),
                        (30, 243, 3), (366, 207, 2), (235, 29, 1), (76, 182, 1)]:
            self.canvas.create_oval(x-r, y-r, x+r, y+r, fill="#9689b0", outline="")
        self._sprite_item = self.canvas.create_image(199, 331, anchor="s")
        self._apply_sprite(())
        self.props = Props(self.canvas, 199, 11)
        buttons = tk.Frame(root, bg=BG)
        buttons.pack(pady=(12, 6))

        def button(text, fn):
            btn = tk.Button(buttons, text=text, command=fn, relief="flat", bd=0, bg="#38304a",
                            fg=INK, activebackground=PINK, font=("Segoe UI", 11), padx=15, pady=5)
            btn.pack(side="left", padx=4)
            return btn

        button("←", lambda: self.advance(-1))
        self.play = button("Пауза показа", self.toggle)
        button("→", lambda: self.advance(1))
        self.play.configure(bg=PINK, fg=BG, width=14)
        self.counter = tk.Label(root, bg=BG, fg="#c1b6d6", font=("Segoe UI", 10))
        self.counter.pack(pady=(0, 14))
        root.bind("<Left>", lambda _: self.advance(-1))
        root.bind("<Right>", lambda _: self.advance(1))
        root.bind("<Escape>", lambda _: root.destroy())
        from ui.live import attach
        self.talking = False
        attach(self, self.props, demo=True)
        self.advance(0)
        if not self._animator:
            self._schedule_blink()

    def advance(self, step=1):
        self.index = (self.index + step) % len(MODES)
        key = MODES[self.index]
        self.talking = key == "speech"
        self._ptt_recording = key == "listen"
        self.title.configure(text=LABELS[key] if key in LABELS else EXTRAS[key][0])
        self.counter.configure(text=f"{self.index+1} / {len(MODES)}     ·     Листай стрелками")
        emotion, hands = POSES[key] if key in POSES else (EXTRAS[key][1], ())
        self._sleeping = key == "nap"
        self._crossfade(emotion, "not shy", hands)
        if key in POSES:
            self.props.start(key)
        else:
            self.props.stop()
        self.schedule()

    def schedule(self):
        if self.next_job is not None:
            self.root.after_cancel(self.next_job)
        self.next_job = self.root.after(8500, self.advance) if self.auto else None

    def toggle(self):
        self.auto = not self.auto
        self.play.configure(text="Пауза показа" if self.auto else "Автопоказ")
        self.schedule()


def run():
    root = tk.Tk()
    Preview(root)
    root.mainloop()
