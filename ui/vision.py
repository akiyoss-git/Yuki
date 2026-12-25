"""Предпросмотр и выделение участка основного экрана без записи на диск."""
import base64
import io
import tkinter as tk
from tkinter import messagebox

from PIL import Image, ImageGrab, ImageTk


def selection_box(start, end, preview_size, size):
    """Переводит прямоугольник предпросмотра в пиксели оригинала."""
    result = []
    for a, b, small, full in zip(start, end, preview_size, size):
        lo, hi = sorted((a, b))
        lo, hi = max(0, lo), min(small, hi)
        if hi - lo < 5:
            return None
        result.append((round(lo * full / small), round(hi * full / small)))
    (left, right), (top, bottom) = result
    return left, top, right, bottom


def encode_crop(image, box):
    crop = image.crop(box).convert("RGB")
    crop.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    crop.save(buf, format="JPEG", quality=83)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def preview(root, send):
    try:
        original = ImageGrab.grab()
    except Exception:
        messagebox.showerror("Юки", "Не удалось получить снимок экрана.", parent=root)
        return
    small = original.copy()
    small.thumbnail((min(960, int(root.winfo_screenwidth() * .8)),
                     int(root.winfo_screenheight() * .65)))
    win = tk.Toplevel(root)
    win.title("Что показать Юки?")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    tk.Label(win, text="Выдели мышью область для отправки настроенной модели.",
             padx=16, pady=10).pack()
    canvas = tk.Canvas(win, width=small.width, height=small.height,
                       cursor="crosshair", highlightthickness=0)
    canvas.pack()
    canvas.photo = ImageTk.PhotoImage(small, master=win)
    canvas.create_image(0, 0, image=canvas.photo, anchor="nw")
    outline = canvas.create_rectangle(0, 0, 0, 0, outline="#ff407f", width=3)
    start = box = None

    def begin(event):
        nonlocal start, box
        start = (event.x, event.y)
        box = None
        button.configure(state="disabled")
        canvas.coords(outline, *start, *start)

    def drag(event):
        nonlocal box
        if start is None:
            return
        canvas.coords(outline, *start, event.x, event.y)
        box = selection_box(start, (event.x, event.y), small.size, original.size)
        button.configure(state="normal" if box else "disabled")

    def confirm():
        if box:
            data = encode_crop(original, box)
            win.destroy()
            send(data)

    canvas.bind("<Button-1>", begin)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", drag)
    win.bind("<Escape>", lambda _: win.destroy())
    button = tk.Button(win, text="Отправить выделенное", state="disabled", command=confirm)
    button.pack(side="right", padx=12, pady=12)
    tk.Button(win, text="Отмена", command=win.destroy).pack(side="right")
