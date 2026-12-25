"""Короткая вспышка звёзд вокруг спрайта при завершении шага."""
from math import cos, sin, pi
from time import monotonic


def celebrate(canvas, width, top, big=False):
    previous = getattr(canvas, "_sparkle_timer", None)
    if previous:
        canvas.after_cancel(previous)
    canvas.delete("sparkle")
    start = monotonic()
    colors = ("#ff91b9", "#ffcf64", "#94e8dc", "#c5a6ff")
    count = 18 if big else 9
    stars = [canvas.create_polygon(0, 0, 0, 0, 0, 0, fill=colors[i % 4],
                                   tags="sparkle", outline="") for i in range(count)]

    def frame():
        elapsed = monotonic() - start
        if elapsed >= 1.35:
            canvas.delete("sparkle")
            canvas._sparkle_timer = None
            return
        for i, star in enumerate(stars):
            t = min(1, max(0, elapsed - (i % 5) * .06))
            angle = pi * (1.06 + .88 * i / (count - 1))
            radius = width * (.16 + .28 * (1 - (1 - t) ** 3))
            x = width / 2 + cos(angle) * radius
            y = top + 110 + sin(angle) * radius - t * 80 + t * t * 135
            size = (7 + i % 4) * sin(t * pi)
            points = []
            for j in range(8):
                r = size if j % 2 == 0 else size * .29
                a = pi * j / 4 + t * 1.2 + i
                points.extend((x + cos(a) * r, y + sin(a) * r))
            canvas.coords(star, *points)
        canvas._sparkle_timer = canvas.after(25, frame)

    frame()
