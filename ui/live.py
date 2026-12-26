"""Единый такт лица, позы и аксессуаров. Все операции Tk выполняются в его потоке."""
from dataclasses import replace
import logging
from math import sin
from time import monotonic

from PIL import ImageTk

from config import ASSETS_DIR
from services.beat import Loopback, pulse

log = logging.getLogger("yuki.live")


class Animator:
    def __init__(self, owner, props, demo=False):
        from ui.rig import Rig, Motion, Gestures
        from ui.idle_actions import IdleActions
        self.rig = Rig(ASSETS_DIR / "build-a-girl")
        self.rig.mesh.enable_gl()
        self.motion = Motion()
        self.gestures = Gestures()
        self.actions = IdleActions(ASSETS_DIR / "build-a-girl")
        self.last_word = -10.
        self.owner, self.props, self.demo = owner, props, demo
        self.audio = Loopback()
        self.job = None
        self.props.live = True
        self.props.animator = self
        self.start_time = monotonic()
        self.next_blink = self.start_time + 2.8
        self.pointer = None
        self.look_until = 0.
        self.photo = None
        self.buffers = []
        self.frames = 0

    def stop(self):
        self.props.place_sprite(0)
        self.actions.close()
        self.audio.stop()
        self.rig.mesh.close()
        if self.job is not None:
            self.owner.root.after_cancel(self.job)
            self.job = None

    def attention(self, now):
        canvas = self.owner.canvas
        point = canvas.winfo_pointerxy()
        dx = point[0] - canvas.winfo_rootx() - self.props.x
        dy = point[1] - canvas.winfo_rooty() - self.props.y - 159
        if point != self.pointer:
            self.pointer = point
            self.look_until = now + 1.65
        if now < self.look_until and abs(dx) < 280 and abs(dy) < 230:
            return (max(-2.2, min(2.2, dx/69)), max(-1., min(1., dy/110)))

    def frame(self, now):
        app, props = self.owner, self.props
        mode = props.mode
        t = now - self.start_time
        beat = level = 0.
        speaking = False
        viseme = None
        word = False
        spread = .5
        if self.demo:
            if mode == "music":
                beat = pulse((now - props.started) % .5)
            if getattr(app, "talking", False):
                speaking = True
                level = max(0., .45+.27*sin(t*24)+.26*sin(t*37)) if t%2.1 < 1.7 else 0.
                viseme = (21, 2, 21, 1, 0, 15, 6, 14, 7, 0, 21, 8, 19, 4, 0, 0)[int(t%2.1*16/2.1)]
                word = viseme == 21
        else:
            if mode == "music" and not app._backend_app.beat_off:
                self.audio.start()
                beat = self.audio.value(now)
            elif not self.audio.stop_event.is_set():
                self.audio.stop()
            speaking = bool(app._current_speak_id)
            if speaking:
                level, spread, viseme = app._player.articulation(now)
                word = app._player.word_at > self.last_word
                self.last_word = app._player.word_at
            else:
                self.last_word = -10.
        life = getattr(app, "_life", None)
        if mode == "tea" and life and (speaking or app._ptt_recording):
            life.interrupt(restore=False)
            mode = None
        if now >= self.next_blink:
            self.motion.blink_at = t
            self.next_blink = now + 4.1 + 1.4*sin(t*3)
        target = self.attention(now) if mode in (None, "music") else None
        quiet = (not speaking and not mode and not app._sleeping
                 and not getattr(app, "_ptt_recording", False)
                 and not getattr(app, "_llm_busy", False) and not getattr(app, "_away", False)
                 and app._current_emotion in ("neutral", "happy", "sleepy", "tired", "pleased"))
        zone = getattr(app, "_touch_zone", "")
        contact = (zone if quiet and target and zone in ("head", "face", "shoulders")
                   and not getattr(app, "_drag_offset", None) and not app._stretching
                   and not self.actions.active else "")
        arm_time = max(self.rig.arm_rig.phase)/7.5
        action = self.actions.sample(t, quiet and not contact, app._stretching, arm_time)
        if action:
            target = (0., 0.)
        pose = self.motion.sample(t, mode, app._current_emotion, beat, level,
                                  target, getattr(app, "_ptt_recording", False), spread, viseme,
                                  contact, life.warmth if life and quiet and not action else 0.)
        hands = app._active_hands()
        if action or (app._stretching and quiet):
            hands = ()
        if speaking and not mode and not app._sleeping and not app._stretching:
            hands = self.gestures.sample(t, pose, level, app._current_emotion, word)
        else:
            pose.gesture = 0.
            self.gestures.hand = None
            self.gestures.previous = 0.
        if action:
            # Settle on the front pose before fading to the drawn face.
            amount = min(1., max(0., (t-self.actions.started+.35)/.35))
            if action[1] < 1 and t-self.actions.started > 1:
                amount = action[1]
            keep = 1.-amount
            pose = replace(pose, turn=pose.turn*keep, roll=pose.roll*keep,
                           pitch=pose.pitch*keep, x=pose.x*keep, y=pose.y*keep,
                           lids=pose.lids*keep, smile=pose.smile*keep)
        if action and action[1] >= 1:
            img = action[0]
        else:
            img = self.rig.render(t, pose, app._current_emotion, hands, app._current_shy, speaking)
            if action:
                img = self.actions.blend(img, *action)
        # Обновляем невидимый буфер, затем меняем кадр на холсте.
        if len(self.buffers) < 2:
            self.photo = ImageTk.PhotoImage(img, master=app.root)
            self.buffers.append(self.photo)
        else:
            self.photo = self.buffers[self.frames % 2]
            self.photo.paste(img)
        app.canvas.itemconfigure(app._sprite_item, image=self.photo)
        app._current_photo = self.photo
        if mode:
            props.draw_live(now - props.started, pose, beat)
        self.frames += 1

    def tick(self):
        self.job = None
        now = monotonic()
        app = self.owner
        try:
            if app.root.state() == "iconic":
                self.audio.stop()
                delay = 300
            else:
                self.frame(now)
                active = (self.actions.active or self.props.mode or self.demo
                          or getattr(app, "_current_speak_id", None))
                delay = max(4, round((1000/30 if active else 1000/24) - (monotonic()-now)*1000))
            self.job = app.root.after(delay, self.tick)
        except Exception:
            log.exception("Остановлен рендер анимации")
            self.props.place_sprite(0)
            self.audio.stop()
            self.actions.close()
            self.rig.mesh.close()
            self.props.live = False
            app._animator = None
            self.props.animator = None
            app._apply_sprite(app._active_hands())
            if self.props.mode:
                self.props.start(self.props.mode)


def attach(owner, props, demo=False):
    try:
        owner._animator = Animator(owner, props, demo)
        owner._animator.tick()
    except Exception:
        log.exception("Не удалось запустить анимацию, используем базовый рендер")
        owner._animator = None
