"""screenshot.py — захват экрана в base64 JPEG для LLM."""

import base64
import io

from core import log


def capture(max_width: int = 1280, quality: int = 70) -> str:
    """
    Захватывает скриншот всего экрана, возвращает base64 JPEG.
    Масштабирует до max_width пикселей по ширине для экономии токенов.
    При ошибке возвращает пустую строку.
    """
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=False)
        if img.width > max_width:
            ratio = max_width / img.width
            new_h = int(img.height * ratio)
            img = img.resize((max_width, new_h))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        log.debug(f"[screenshot] ошибка захвата: {e}")
        return ""
