from __future__ import annotations

import random

from ui import sprites


class BlinkStretchMixin:
    # emotion -> list of possible hand combos (one is picked randomly per call)
    _POSE_OPTIONS: dict[str, list[tuple[str, ...]]] = {
        "smug":      [("right_to_face",), ("right_towards",), ()],
        "sleepy":    [("right_to_face",), (), ("left_to_face",)],
        "smirk":     [("right_to_face",), ("right_towards",), ()],
        "angry":     [("right_towards",), ("left_towards",), ("right_towards", "left_towards")],
        "annoyed":   [("right_towards",), (), ("left_to_face",)],
        "surprised": [("left_towards",), ("right_towards",), ("left_towards", "right_towards")],
        "happy":     [("left_to_face",), (), ("left_to_face", "right_to_face")],
        "pleased":   [("left_to_face",), ("left_towards",), ()],
        "laughing":  [("left_to_face",), ("right_to_face",), ("left_to_face", "right_to_face")],
        "neutral":   [(), ("right_to_face",), ("left_to_face",)],
        "deadpan":   [(), ()],  # mostly no hands, rare right
    }

    _POSE_ALIASES = {'confused': 'annoyed', 'crying': 'laughing', 'determined': 'angry', 'embarrassed': 'happy', 'excited': 'surprised', 'love': 'happy', 'nervous': 'smirk', 'sad': 'sleepy', 'scared': 'surprised', 'tired': 'sleepy', 'wink': 'smug'}

    @classmethod
    def _pick_pose(cls, emotion: str) -> tuple[str, ...]:
        options = cls._POSE_OPTIONS.get(cls._POSE_ALIASES.get(emotion, emotion), [()])
        return random.choice(options)

    # kept for back-compat — not used internally anymore
    _POSE_MAP: dict[str, tuple[str, ...]] = {}

    # All possible hand combos for idle stretch (excludes "no hands" on purpose)
    _STRETCH_COMBOS: list[tuple[str, ...]] = [
        ("left_to_face",),
        ("left_towards",),
        ("right_to_face",),
        ("right_towards",),
        ("left_to_face",  "right_to_face"),
        ("left_to_face",  "right_towards"),
        ("left_towards",  "right_to_face"),
        ("left_towards",  "right_towards"),
    ]

    _SQUINT_EMOTIONS = {"happy", "pleased", "laughing", "smug"}
    _BLINK_MS        = 110   # обычное моргание
    _SQUINT_MS       = 450   # жмурение при эмоции

    _STRETCH_INTERVAL_MIN = 5 * 60_000
    _STRETCH_INTERVAL_MAX = 15 * 60_000
    _STRETCH_HOLD_MS      = 2_800

    _FADE_FRAMES = 12   # кадров перехода (было 7, теперь плавнее)
    _FADE_MS     = 25   # мс между кадрами (~300 мс итого, было ~126 мс)

    def _apply_sprite(self, hands: tuple[str, ...]) -> None:
        if getattr(self, "_animator", None):
            return
        photo = sprites.compose_sprite(self._current_emotion, self._current_shy, hands)
        if photo:
            self._sprite_size = (photo.width(), photo.height())
            self.canvas.itemconfigure(self._sprite_item, image=photo)
            self._current_photo = photo

    def _crossfade(self, new_emotion: str, new_shy: str, new_hands: tuple) -> None:
        """Плавный переход от текущего спрайта к новому."""
        if getattr(self, "_animator", None):
            self._current_emotion = new_emotion
            self._current_shy = new_shy
            self._current_hands = new_hands
            return
        # отменяем незавершённый предыдущий переход
        if getattr(self, "_fade_job", None):
            self.root.after_cancel(self._fade_job)
            self._fade_job = None

        # если ничего не меняется — только убеждаемся что sprite_size инициализирован
        if (new_emotion == self._current_emotion
                and new_shy == self._current_shy
                and new_hands == self._current_hands):
            self._apply_sprite(self._current_hands)
            return

        old_rgba = sprites.compose_sprite_rgba(
            self._current_emotion, self._current_shy, self._current_hands)
        new_rgba = sprites.compose_sprite_rgba(new_emotion, new_shy, new_hands)

        # обновляем состояние сразу
        self._current_emotion = new_emotion
        self._current_shy     = new_shy
        self._current_hands   = new_hands

        if old_rgba is None or new_rgba is None or old_rgba.size != new_rgba.size:
            self._apply_sprite(new_hands)
            return

        self._fade_step(old_rgba, new_rgba, 1)

    def _fade_step(self, old_rgba, new_rgba, frame: int) -> None:
        # Easing: smoothstep для более плавного перехода
        t = frame / self._FADE_FRAMES
        alpha = t * t * (3 - 2 * t)  # smoothstep

        photo  = sprites.blend_to_photo(old_rgba, new_rgba, alpha, self._current_shy)
        self.canvas.itemconfigure(self._sprite_item, image=photo)
        self._current_photo = photo
        if frame < self._FADE_FRAMES:
            self._fade_job = self.root.after(
                self._FADE_MS,
                lambda: self._fade_step(old_rgba, new_rgba, frame + 1),
            )
        else:
            self._fade_job = None
            # финал — ставим нормальный бинаризованный спрайт
            self._apply_sprite(self._current_hands)

    def _active_hands(self) -> tuple[str, ...]:
        """Текущие видимые руки — stretch или обычные."""
        return self._stretch_hands if self._stretching else self._current_hands

    def _do_blink(self, duration_ms: int = 110) -> None:
        if getattr(self, "_animator", None):
            return
        if not self._sprite_size or self._sleeping or self._fade_job or self._current_emotion == "blink":
            return
        hands = self._active_hands()
        blink = sprites.compose_sprite("blink", self._current_shy, hands,
                                       target_size=self._sprite_size)
        if not blink:
            return
        self.canvas.itemconfigure(self._sprite_item, image=blink)
        self._current_photo = blink
        self.root.after(duration_ms, self._restore_sprite)

    def _restore_sprite(self) -> None:
        if self._fade_job:
            return
        hands = self._active_hands()
        if getattr(self, "_animator", None):
            return
        photo = sprites.compose_sprite(self._current_emotion, self._current_shy, hands)
        if photo:
            self.canvas.itemconfigure(self._sprite_item, image=photo)
            self._current_photo = photo

    def _schedule_blink(self) -> None:
        delay = random.randint(3_000, 7_000)
        self._blink_job = self.root.after(delay, self._idle_blink)

    def _idle_blink(self) -> None:
        if not getattr(self, "_away", False):
            self._do_blink(self._BLINK_MS)
        self._schedule_blink()

    # -- stretch ---------------------------------------------------------------

    def _schedule_stretch(self) -> None:
        delay = random.randint(self._STRETCH_INTERVAL_MIN, self._STRETCH_INTERVAL_MAX)
        self._stretch_job = self.root.after(delay, self._do_stretch)

    def _do_stretch(self) -> None:
        if (self._sleeping or self._fade_job or getattr(self, "_away", False)
                or getattr(self, "_llm_busy", False)
                or (getattr(self, "_life", None) and (self._life.mode or self._life.busy()))):
            self._schedule_stretch()
            return
        # выбираем комбо, отличное от текущих рук
        combos = [c for c in self._STRETCH_COMBOS if c != self._current_hands]
        self._stretch_hands = random.choice(combos)
        self._stretching    = True
        self._apply_sprite(self._stretch_hands)
        self._stretch_job = self.root.after(self._STRETCH_HOLD_MS, self._end_stretch)

    def _end_stretch(self) -> None:
        self._stretching = False
        self._apply_sprite(self._current_hands)
        self._schedule_stretch()
