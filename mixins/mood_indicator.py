"""
Mood indicator — визуальный индикатор настроения Юки.

- Цветной кружок рядом с Юки
- Цвет зависит от baseline emotion
- Пульсирует при высокой интенсивности
- Tooltip при наведении: "happy (0.7) — 45 min ago"
"""

import math
import tkinter as tk
from datetime import datetime
from typing import Optional

from config import WIN_BUBBLE_H


class MoodIndicatorMixin:
    """Mixin для отображения индикатора настроения."""

    # Цвета по baseline emotion
    _MOOD_COLORS = {
        "happy": "#FF69B4",      # розовый
        "pleased": "#FFB6C1",    # светло-розовый
        "laughing": "#FFD700",   # золотой
        "smug": "#FFA500",       # оранжевый
        "neutral": "#87CEEB",    # голубой
        "sleepy": "#9370DB",     # фиолетовый
        "annoyed": "#FF6347",    # томатный
        "angry": "#DC143C",      # малиновый
        "deadpan": "#A9A9A9",    # серый
        "smirk": "#FF8C00",      # тёмно-оранжевый
        "surprised": "#00CED1",  # бирюзовый
    }

    def _init_mood_indicator(self, win_w: int) -> None:
        """
        Инициализирует индикатор настроения.
        Вызывать из __init__ после создания canvas.

        Args:
            win_w: ширина окна
        """
        # Позиция: правый верхний угол, рядом со спрайтом
        x = win_w - 30
        y = WIN_BUBBLE_H + 20

        # Кружок
        self._mood_indicator = self.canvas.create_oval(
            x - 6, y - 6, x + 6, y + 6,
            fill=self._MOOD_COLORS.get("neutral", "#87CEEB"),
            outline="#FFFFFF",
            width=1,
            state="normal",
        )

        # Tooltip (скрыт по умолчанию)
        self._mood_tooltip = self.canvas.create_text(
            x, y - 20,
            text="",
            font=("Segoe UI", 9),
            fill="#FFFFFF",
            anchor="s",
            state="hidden",
        )

        # Фон tooltip
        self._mood_tooltip_bg = self.canvas.create_rectangle(
            x - 80, y - 35, x + 80, y - 5,
            fill="#1a1a2e",
            outline="#3a3a5e",
            width=1,
            state="hidden",
        )

        self._mood_tooltip_job: Optional[str] = None
        self._mood_pulse_job: Optional[str] = None
        self._mood_pulse_scale = 1.0

        # Привязка tooltip к наведению
        self.canvas.tag_bind(self._mood_indicator, "<Enter>", self._on_mood_hover_in)
        self.canvas.tag_bind(self._mood_indicator, "<Leave>", self._on_mood_hover_out)

    def _update_mood_indicator(self, emotion: str = None, intensity: float = 0.5) -> None:
        """
        Обновляет индикатор настроения.

        Args:
            emotion: текущая эмоция (default: _current_emotion)
            intensity: интенсивность 0.0-1.0 (для пульсации)
        """
        if not hasattr(self, '_mood_indicator'):
            return

        if emotion is None:
            emotion = getattr(self, '_current_emotion', 'neutral')

        color = self._MOOD_COLORS.get(emotion, self._MOOD_COLORS['neutral'])
        self.canvas.itemconfigure(self._mood_indicator, fill=color)

        # Запускаем пульсацию если интенсивность высокая
        if intensity > 0.6:
            self._start_mood_pulse(intensity)
        else:
            self._stop_mood_pulse()
            # Сброс размера
            self._set_mood_indicator_size(1.0)

    def _start_mood_pulse(self, intensity: float) -> None:
        """Запускает анимацию пульсации индикатора."""
        self._stop_mood_pulse()
        self._pulse_intensity = intensity
        self._pulse_start_time = datetime.now()
        self._mood_pulse_scale = 1.0
        self._do_mood_pulse()

    def _stop_mood_pulse(self) -> None:
        """Останавливает пульсацию."""
        if self._mood_pulse_job:
            self.root.after_cancel(self._mood_pulse_job)
            self._mood_pulse_job = None

    def _do_mood_pulse(self) -> None:
        """Один кадр пульсации."""
        if not hasattr(self, '_mood_indicator'):
            return

        # Синусоидальная пульсация: 1.0 → 1.3 → 1.0
        elapsed = (datetime.now() - self._pulse_start_time).total_seconds()
        speed = 2.0  # Hz
        amplitude = (self._pulse_intensity - 0.6) * 0.5  # 0.0-0.2
        scale = 1.0 + amplitude * (0.5 + 0.5 * math.sin(elapsed * speed * math.pi * 2))

        self._set_mood_indicator_size(scale)

        # Продолжаем пульсацию (каждые 50мс)
        self._mood_pulse_job = self.root.after(50, self._do_mood_pulse)

    def _set_mood_indicator_size(self, scale: float) -> None:
        """Устанавливает размер индикатора."""
        if not hasattr(self, '_mood_indicator'):
            return

        # Получаем текущие координаты
        coords = self.canvas.coords(self._mood_indicator)
        if len(coords) != 4:
            return

        cx = (coords[0] + coords[2]) / 2
        cy = (coords[1] + coords[3]) / 2
        base_radius = 6

        r = base_radius * scale
        self.canvas.coords(
            self._mood_indicator,
            cx - r, cy - r, cx + r, cy + r,
        )

    def _on_mood_hover_in(self, event) -> None:
        """Показывает tooltip при наведении."""
        self._cancel_mood_tooltip()

        # Получаем данные для tooltip
        emotion = getattr(self, '_current_emotion', 'neutral')
        intensity = 0.5  # TODO: можно получить из last emotion

        # Время с последней смены эмоции
        last_change = getattr(self, '_last_emotion_change_ts', None)
        time_text = "только что"
        if last_change:
            from datetime import datetime
            elapsed = (datetime.now() - last_change).total_seconds()
            if elapsed < 60:
                time_text = f"{int(elapsed)}с назад"
            elif elapsed < 3600:
                time_text = f"{int(elapsed/60)}мин назад"
            else:
                time_text = f"{int(elapsed/3600)}ч назад"

        tooltip_text = f"{emotion} ({intensity:.1f}) — {time_text}"

        # Показываем tooltip
        self.canvas.itemconfigure(self._mood_tooltip, text=tooltip_text)
        self.canvas.itemconfigure(self._mood_tooltip, state="normal")
        self.canvas.itemconfigure(self._mood_tooltip_bg, state="normal")

    def _on_mood_hover_out(self, event) -> None:
        """Скрывает tooltip."""
        self._cancel_mood_tooltip()
        # Скрываем с задержкой
        self._mood_tooltip_job = self.root.after(
            500,
            lambda: (
                self.canvas.itemconfigure(self._mood_tooltip, state="hidden"),
                self.canvas.itemconfigure(self._mood_tooltip_bg, state="hidden"),
            )
        )

    def _cancel_mood_tooltip(self) -> None:
        """Отменяет pending tooltip job."""
        if self._mood_tooltip_job:
            self.root.after_cancel(self._mood_tooltip_job)
            self._mood_tooltip_job = None
