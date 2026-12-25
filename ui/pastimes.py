"""Аксессуары Юки. Система координат привязана к центру спрайта высотой 320."""
from math import cos, sin, pi
from time import monotonic

INK = "#33283f"
PINK = "#ff91b6"
MINT = "#9fe4db"
PAPER = "#fff2dc"
LILAC = "#c1adff"


class Props:
    def __init__(self, canvas, x, top):
        self.c = canvas
        self.tag = f"prop_{id(self)}"
        self.x, self.y = x, top
        self.job = None
        self.mode = None
        self.animator = None
        self.live = False
        self.head = None
        self.beat = self.lift = 0.

    def stop(self):
        if self.animator and self.mode == "music":
            self.animator.audio.stop()
        if self.job is not None:
            self.c.after_cancel(self.job)
            self.job = None
        self.c.delete(self.tag)
        self.mode = None

    def start(self, mode):
        self.stop()
        self.mode = mode
        self.started = monotonic()
        if self.live:
            self.dynamic = True
            self.animator.frame(self.started)
            return
        self.dynamic = False
        getattr(self, "_" + mode)()
        self.dynamic = True
        self._frame()

    def _frame(self):
        self.job = None
        if not self.mode:
            return
        self.c.delete("pastime_motion")
        getattr(self, "_" + self.mode + "_frame")(monotonic() - self.started)
        interval = {"music": 60, "book": 95, "tea": 100, "nap": 125, "focus": 180}
        self.job = self.c.after(interval[self.mode], self._frame)

    def draw_live(self, t, pose, beat):
        if not self.mode:
            return
        self.c.delete(self.tag)
        self.dynamic = True
        self.beat, self.lift = beat, pose.lift
        if self.mode == "music":
            self.head = pose.matrix().tolist()
        getattr(self, "_" + self.mode)()
        self.head = None
        getattr(self, "_" + self.mode + "_frame")(t)

    def _item(self, kind, xy, **style):
        if self.head:
            a, b = self.head
            points = []
            for x, y in zip(xy[::2], xy[1::2]):
                x += 143.5
                points.extend((a[0]*x + a[1]*y + a[2]/2 - 143.5,
                               b[0]*x + b[1]*y + b[2]/2))
            xy = points
        if self.mode == "tea":
            xy = [v if i%2 == 0 or v >= 320 else v-self.lift*60 for i,v in enumerate(xy)]
        coords = [n + (self.x if i % 2 == 0 else self.y) for i, n in enumerate(xy)]
        tags = ("pastime", "pastime_motion") if self.dynamic else ("pastime",)
        return getattr(self.c, "create_" + kind)(*coords, tags=(*tags,self.tag), **style)

    def line(self, color, width, *xy, smooth=False):
        self._item("line", xy, fill=color, width=width, smooth=smooth, capstyle="round", joinstyle="round")

    def poly(self, color, *xy, outline=INK, width=2):
        self._item("polygon", xy, fill=color, outline=outline, width=width, joinstyle="round")

    def oval(self, color, x, y, rx, ry, outline=""):
        self._item("oval", (x-rx, y-ry, x+rx, y+ry), fill=color, outline=outline, width=2)

    def star(self, x, y, r, color):
        self.poly(color, x, y-r, x+r*.24, y-r*.25, x+r*.8, y, x+r*.24, y+r*.25,
                  x, y+r, x-r*.24, y+r*.25, x-r*.8, y, x-r*.24, y-r*.25, outline="")

    def _music(self):
        for width, color in ((12, INK), (7, LILAC), (2, PAPER)):
            arc = [(65*cos(i*pi/28), 143-79*sin(i*pi/28)) for i in range(29)]
            self.line(color, width, *(v for point in arc for v in point), smooth=True)
        for side in (-1, 1):
            x = side * 62
            self.line(INK, 23, x, 146, x, 171)
            self.line("#654e86", 17, x, 146, x, 171)
            self.line(PINK, 6, x+side*6, 148, x+side*6, 168)
            self.oval(PAPER, x+side*6, 152, 2, 2)
        if self.head:
            a, b = self.head
            x = a[0]*207.5 + a[1]*180 + a[2]/2 - 143.5
            y = b[0]*207.5 + b[1]*180 + b[2]/2
            self.head = None
        else:
            x, y = 64, 180
        self.line(INK, 3, x, y, 77, 212, 50, 261, 79, 321, smooth=True)

    def _music_frame(self, t):
        for i in range(4):
            p = (t / 3.2 + i / 4) % 1
            side = (-1, 1)[i % 2]
            x = side * (88 + p * 22 + sin(p * 7) * 7)
            y = 163 - 111 * p
            r = 2 + sin(pi * p) * 4 + max(0, self.beat)*2
            color = (PINK, MINT, LILAC, "#ffd56d")[i]
            self.oval(color, x, y, r, r*.75, INK)
            self.line(INK, 3, x+r, y, x+r, y-3*r, x+2*r, y-2*r)
            self.line(color, 1, x+r, y, x+r, y-3*r, x+2*r, y-2*r)
        for i in range(5):
            h = 3 + (3 + max(0, self.beat)*11) * (1 + sin(t*7 + i*1.6))
            self.line(MINT, 3, -95+i*5, 202, -95+i*5, 202-h)

    def _book(self):
        self.poly("#704968", -81, 234, -8, 246, 0, 250, 8, 246, 81, 234,
                  76, 304, 0, 318, -76, 304)
        for s in (-1, 1):
            self.poly(PAPER, 0, 247, 12*s, 240, 76*s, 229, 72*s, 296, 10*s, 307, 0, 313)
            for i in range(7):
                y = 252 + i*7
                self.line("#c9aa96", 1, 13*s, y, (46 if i == 6 else 61)*s, y-8)
        self.line("#a97973", 2, 0, 248, 0, 311)
        self.poly(PINK, -56, 233, -47, 232, -46, 258, -51, 253, -56, 259, width=1)

    def _book_frame(self, t):
        p = (t % 6) / 1.15
        if p <= 1:
            edge = 72 * cos(pi * p)
            lift = 23 * sin(pi * p)
            self.poly("#fff9ea", 0, 247, edge*.45, 237-lift, edge, 231-lift,
                      edge*.96, 296-lift, edge*.45, 302-lift, 0, 312, outline="#bf9d85", width=1)
        else:
            self.star(83, 232, 4 + 2*sin(3*t), "#ffcd73")

    def _tea(self):
        # Локти остаются у нижнего края, кисти движутся с чашкой.
        for side in (-1, 1):
            self.poly("#fff3d4", side*72, 322, side*51, 322, side*34, 296,
                      side*37, 278, side*49, 280, side*54, 300, outline="#694839", width=1)
        self.oval(MINT, 38, 279, 19, 16, INK)
        self.oval(INK, 41, 279, 10, 8)
        self.poly(MINT, -40, 260, 40, 260, 34, 294, 25, 304, -25, 304, -34, 294)
        self.oval(PAPER, 0, 260, 40, 9, INK)
        self.oval("#b97145", 0, 261, 34, 6)
        self.oval("#ffdc99", -9, 260, 12, 2)
        self.line(PAPER, 3, -32, 274, -29, 287)
        self.star(0, 285, 10, "#46707a")
        self.line(INK, 1, 22, 262, 25, 280)
        self.poly(PINK, 19, 281, 25, 277, 31, 281, 31, 293, 19, 293, width=1)

        for side in (-1, 1):
            x = side*42
            self.oval("#ffedcc", x, 286, 10, 14, "#694839")
            for i in range(3):
                self.line("#8c604f", 7, x, 278+i*6, x-side*(11-i), 282+i*6)
                self.line("#fff3d4", 5, x, 278+i*6, x-side*(11-i), 282+i*6)

    def _tea_frame(self, t):
        for i in range(3):
            p = (t/3 + i/3) % 1
            x, y = (i-1)*15, 251 - p*34
            self.line(("#fff1da", "#ead4ff", "#ffedcf")[i], 1+2*sin(p*pi),
                      x, y, x+6*sin(5*p), y-7, x-6*cos(6*p), y-14, x+3, y-20, smooth=True)

    def _focus(self):
        self.poly("#6b6589", -86, 241, -82, 236, 82, 236, 86, 241, 76, 311, -76, 311)
        self.line("#b9b2d8", 2, -81, 240, 81, 240)
        self.poly("#d9d4eb", -96, 310, 96, 310, 91, 317, -91, 317)
        self.line(INK, 2, -15, 313, 15, 313)
        self.oval(INK, 0, 273, 17, 17)
        self.star(0, 273, 13, MINT)
        self.line(PINK, 3, -70, 251, -60, 251)
        self.line(PAPER, 2, -70, 258, -51, 258)
        self.line(LILAC, 2, -70, 264, -57, 264)

    def _focus_frame(self, t):
        for i in range(3):
            self.oval(MINT if int(t*3) % 4 >= i else INK, 49+i*8, 300, 2, 2)

    def _nap(self):
        self.oval("#ffdf92", -84, 105, 15, 15, INK)
        self.oval("#55466f", -78, 100, 12, 12)
        self.star(-76, 99, 6, PAPER)

    def _nap_frame(self, t):
        for i in range(3):
            p = (t / 5 + i/3) % 1
            x, y = 73 + 33*p + 6*sin(7*p), 145 - 90*p
            size = 9 + round(7*sin(p*pi))
            self._item("text", (x+1, y+1), text="z", font=("Segoe UI", size, "bold"), fill=INK)
            self._item("text", (x, y), text="z", font=("Segoe UI", size, "bold"), fill=LILAC)
        self.star(-109, 81, 5 + 2*sin(t*2), PAPER)
