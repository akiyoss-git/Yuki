"""Занятия в паузах между репликами. Все операции с Tk идут в его потоке."""
from datetime import datetime
import random
from time import monotonic

from ui.pastimes import Props

LABELS = {"book": "Почитать", "tea": "Попить чай", "music": "Послушать музыку",
          "focus": "Поработать", "nap": "Вздремнуть"}
POSES = {
    "book": ("neutral", ()),
    "tea": ("pleased", ()),
    "focus": ("deadpan", ()),
    "music": ("smug", ()),
    "nap": ("blink", ()),
}


def choose(hour, mood, previous=None, rng=random):
    if hour >= 23 or hour < 7:
        pool = ["nap", "nap", "tea", "book"]
    elif mood in ("sad", "tired", "sleepy", "crying", "nervous", "annoyed"):
        pool = ["tea", "tea", "nap", "book"]
    elif mood in ("happy", "excited", "love", "wink", "pleased"):
        pool = ["book", "focus", "tea"]
    elif hour < 11:
        pool = ["tea", "tea", "book", "focus"]
    else:
        pool = ["book", "book", "tea", "focus"]
    return rng.choice([mode for mode in pool if mode != previous])


def context(backend):
    if backend._sleeping:
        return "nap"
    if backend._pomo_running and not backend._pomo_paused:
        return "focus" if backend._pomo_phase == "work" else "tea"
    if backend._current_music_track and not backend._away:
        return "music"
    return None


class Pastimes:
    def __init__(self, app, top):
        self.app = app
        self.backend = app._backend_app
        self.props = Props(app.canvas, app.win_w / 2, top)
        self.mode = self.previous = self.manual = None
        self.saved = self.job = None
        self.deadline = 0
        self.resume_at = monotonic() + 15
        self.idle_at = self.resume_at

    def start(self):
        if self.job is None:
            self.job = self.app.root.after(1000, self.tick)

    def close(self):
        if self.job is not None:
            self.app.root.after_cancel(self.job)
            self.job = None
        self.props.stop()

    def interrupt(self, delay=12, restore=True):
        self.resume_at = monotonic() + delay
        self.manual = None
        if not self.mode:
            return
        self.props.stop()
        self.previous, self.mode = self.mode, None
        if restore and self.saved:
            self.app._crossfade(*self.saved)
        self.saved = None

    def _begin(self, mode, now):
        app = self.app
        if self.mode is None:
            self.saved = (app._current_emotion, app._current_shy, app._current_hands)
        self.mode = mode
        self.deadline = now + random.randint(30, 65)
        emotion, hands = POSES[mode]
        app._crossfade(emotion, "not shy", hands)
        self.props.start(mode)

    def preview(self, mode):
        if self.busy() or self.backend._sleeping:
            return
        self.manual = mode
        self._begin(mode, monotonic())

    def busy(self):
        a, b = self.app, self.backend
        return (a._dialogue_active or a._ptt_recording or a._current_speak_id
                or a._drag_offset is not None or not a._is_active_renderer
                or a._stretching or b._llm_busy or b._dialogue_active
                or b._pending_speak or b._poke_level >= 3)

    def tick(self):
        self.job = None
        try:
            self.update(monotonic())
        finally:
            self.start()

    def update(self, now):
        a, b = self.app, self.backend
        if self.busy() or a.root.state() == "iconic":
            self.interrupt()
            return
        if b._sleeping:
            if self.mode != "nap" and not b.pastimes_off:
                self._begin("nap", now)
            return
        if self.manual and now < self.deadline:
            return
        if self.manual:
            self.interrupt()
            self.idle_at = now + 60
            return
        if b.pastimes_off or b._quiet_until > now or a.bubble._items:
            if self.mode:
                self.interrupt()
            return
        if now < self.resume_at:
            return
        target = context(b)
        if target:
            if self.mode != target:
                self._begin(target, now)
            return
        if self.mode:
            if self.mode == "music" or now >= self.deadline:
                self.interrupt()
                self.idle_at = now + random.randint(55, 120)
            return
        if now >= self.idle_at:
            mood, stamp = b.last_expression
            if now - stamp > 1200:
                mood = "neutral"
            self._begin(choose(datetime.now().hour, mood, self.previous), now)
