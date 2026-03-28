from __future__ import annotations

import tkinter as tk
from typing import Optional

from config import BUBBLE_BG, BUBBLE_OUTLINE, BUBBLE_TEXT, BUBBLE_DURATION_MS


def _round_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kw) -> int:
    pts = [
        x1+r, y1,  x2-r, y1,  x2, y1,  x2, y1+r,
        x2, y2-r,  x2, y2,  x2-r, y2,  x1+r, y2,
        x1, y2,  x1, y2-r,  x1, y1+r,  x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class SpeechBubble:
    def __init__(self, canvas: tk.Canvas, win_w: int, bubble_bottom: int):
        self.canvas        = canvas
        self.win_w         = win_w
        self.bubble_bottom = bubble_bottom
        self._items: list[int] = []
        self._job: Optional[str] = None

    def show(self, text: str) -> None:
        self.hide(cancel=True)
        c      = self.canvas
        pad    = 14
        max_w  = self.win_w - 20          # максимальная ширина пузыря
        wrap_w = max_w - pad * 2          # ширина текста внутри

        # Меряем с учётом переносов (canvas использует width= вместо wraplength)
        tmp = c.create_text(0, 0, text=text, font=("Segoe UI", 10),
                            anchor="nw", width=wrap_w)
        x1t, y1t, x2t, y2t = c.bbox(tmp)
        c.delete(tmp)
        tw, th = x2t - x1t, y2t - y1t

        bw     = max(min(tw + pad * 2, max_w), 80)
        bh     = th + pad * 2
        tail_h = 10
        cx     = self.win_w / 2
        bx1    = max(6, cx - bw / 2)
        bx2    = bx1 + bw
        by2    = self.bubble_bottom
        by1    = by2 - bh

        bg    = _round_rect(c, bx1, by1, bx2, by2, 12,
                             fill=BUBBLE_BG, outline=BUBBLE_OUTLINE, width=1)
        tail  = c.create_polygon(cx-6, by2, cx+6, by2, cx, by2+tail_h,
                                  fill=BUBBLE_BG, outline=BUBBLE_OUTLINE, width=1)
        cover = c.create_line(cx-5, by2, cx+5, by2, fill=BUBBLE_BG, width=2)
        txt   = c.create_text((bx1+bx2)/2, (by1+by2)/2,
                               text=text, fill=BUBBLE_TEXT,
                               font=("Segoe UI", 10), anchor="center",
                               justify="center", width=wrap_w)
        self._items = [bg, tail, cover, txt]
        self._job   = c.after(BUBBLE_DURATION_MS, self.hide)

    def cancel_hide(self) -> None:
        """Отменяет авто-скрытие не убирая баббл с экрана."""
        if self._job:
            self.canvas.after_cancel(self._job)
            self._job = None

    def hide(self, cancel: bool = False) -> None:
        if cancel and self._job:
            self.canvas.after_cancel(self._job)
            self._job = None
        for item in self._items:
            self.canvas.delete(item)
        self._items.clear()
