"""Послойный рендер Юки. Скелет в координатах 287×320, расчёт с двойным разрешением."""
from dataclasses import dataclass
import logging
from random import Random
from math import sin, cos, pi, exp

import cv2
import numpy as np
from PIL import Image, ImageDraw
from ui.arms import ArmRig
from ui.mesh import HeadMesh, Locks, pair
from ui.pastimes import tea_trip


@dataclass
class Pose:
    x: float = 0
    y: float = 0
    roll: float = 0
    pitch: float = 0
    breath: float = 0
    gaze: float = 0
    gaze_y: float = 0
    spread: float = 0
    accent: float = 0
    viseme: int | None = None
    gesture: float = 0.
    brow: float = 0
    lids: float = 0
    jaw: float = 0
    turn: float = 0.
    locks: tuple = (0., 0., 0.)
    lift: float = 0
    smile: float = 0
    glance: float = 0
    glance_y: float = 0
    tie: float = 0.
    sway: float = 0.

    def matrix(self):
        # Ось вращения в основании черепа. При кивке лицо уходит вперёд и вниз.
        a = cv2.getRotationMatrix2D((284., 412.), self.roll, 1.)
        a[0, 2] += 2*self.x
        a[1, 2] += 2*self.y
        a[1, 1] -= .045*self.pitch
        a[1, 2] += .045*self.pitch*412
        return a


def clamp(x):
    return min(1., max(0., x))


def smooth(x):
    x = clamp(x)
    return x*x*(3-2*x)


# SAPI viseme → раскрытие челюсти и ширина губ.
SHAPES = {
    0: (0., .45), 21: (0., .68),  # тишина, м/б/п
    1: (.58, .54), 2: (.9, .56), 3: (.72, .12), 4: (.55, .91),
    5: (.44, .45), 6: (.30, 1.), 7: (.37, .02), 8: (.61, .10),
    9: (.76, .25), 10: (.56, .26), 11: (.63, .76), 12: (.36, .51),
    13: (.31, .35), 14: (.34, .67), 15: (.14, .92), 16: (.21, .29),
    17: (.20, .48), 18: (.12, .78), 19: (.22, .71), 20: (.36, .67),
}


class Gestures:
    """Один взмах на смысловую группу, с возвратом в паузах."""
    def __init__(self):
        self.started = self.voiced = -10.
        self.side = "left"
        self.hand = None
        self.previous = 0.

    def sample(self, t, pose, level, emotion, word=False):
        if level > .12:
            self.voiced = t
        if t-self.started > 4.2 and ((word and level > .12) or level > .38 >= self.previous):
            self.side = "right" if self.side == "left" else "left"
            reflective = emotion in ("confused", "sad", "embarrassed", "nervous", "love")
            self.hand = self.side + ("_to_face" if reflective else "_towards")
            self.started = self.voiced = t
        self.previous = level
        age = t-self.started
        if not self.hand or age > 1.32 or (age > .68 and t-self.voiced > .34):
            self.hand = None
            pose.gesture = 0.
            return ()
        pose.gesture = smooth(age/.63)*(1-smooth((age-.78)/.73))*(.8+.35*pose.accent)
        return (self.hand,)


class Attention:
    """Short glances alternating with longer periods of eye contact."""
    def __init__(self, seed):
        self.rng = Random(seed)
        self.next_glance = 2.
        self.away = False
        self.focus = (0., 0.)
        self.adjust = 0.
        self.offset = (0., 0.)
        self.engaged = False
        self.reaction = -10.
        self.next_smile = 6.

    def sample(self, t, target, idle):
        rand = self.rng.uniform
        if not idle or target is not None:
            self.focus = (0., 0.)
            self.away = False
            self.next_glance = t+1.6
        elif t >= self.next_glance:
            self.away = not self.away
            if self.away:
                self.focus = (self.rng.choice((-1, 1))*rand(.95, 1.8), rand(-.65, .75))
                self.next_glance = t+rand(.55, 1.35)
            else:
                self.focus = (0., 0.)
                self.next_glance = t+rand(2.4, 5.2)

        # Small corrective saccades stay in the eyes alone.
        if t >= self.adjust:
            self.adjust = t+rand(.45, 1.3)
            self.offset = (rand(-.32, .32), rand(-.18, .18))
        engaged = idle and target is not None
        if not idle:
            self.reaction = -10.
        elif (engaged and not self.engaged and t-self.reaction > 4) or (
                not self.away and t >= self.next_smile):
            self.reaction = t
            self.next_smile = t+rand(10., 19.)
        self.engaged = engaged
        age = t-self.reaction
        smile = smooth((age-.16)/.52)*(1-smooth((age-1.08)/.95))
        brow = smooth(age/.18)*(1-smooth((age-.2)/.48))
        return self.focus, smile, brow


class Motion:
    def __init__(self, seed=None):
        self.attention = Attention(seed)
        self.pose = Pose()
        self.last = None
        self.last_mode = None
        self.since = 0.
        self.locks = Locks()
        self.contact = ""
        self.touch_at = self.touch_ready = -10.
        self.tie_velocity = 0.
        self.turn_velocity = 0.
        self.blink_at = -10.

    def sample(self, t, mode=None, emotion="neutral", beat=0., speech=0.,
               target=None, listening=False, spread=.5, viseme=None,
               contact="", warmth=0.):
        dt = min(.1, max(.001, t-self.last)) if self.last is not None else .04
        self.last = t
        if mode != self.last_mode:
            self.since, self.last_mode = t, mode
        u = t-self.since
        # Continuous respiratory phase with a shorter inhale and slower release.
        cycle = 1.51*t + .32*sin(.43*t) + .14*sin(.77*t)
        breath = (.90+.10*sin(.31*t))*(sin(cycle)+.16*sin(2*cycle))
        breath *= 1-.34*self.pose.accent
        roll = 1.65*sin(.82*t) + .75*sin(t*1.79)
        x, y = 1.65*sin(.74*t), -1.35*breath
        pitch = 0.
        # Короткий перевод взгляда, затем фиксация. Голова догоняет глаза.
        idle = (mode is None and not listening and emotion == "neutral"
                and speech < .04 and self.pose.accent < .08 and viseme is None)
        (gaze, gaze_y), smile, surprise = self.attention.sample(t, target, idle)
        dx, dy = self.attention.offset if idle else (0., 0.)
        if target is not None:
            gaze, gaze_y = target
        if listening:
            gaze, gaze_y = 0., 0.
            roll = -3.4 + .6*sin(t*2)
            pitch = -.26
        accent = self.pose.accent
        brow = .4*sin(2.2*t) - 1.9*accent - float(listening) - 1.55*surprise
        lift = 0.
        if mode == "music":
            # Кивок вокруг основания шеи. Плечи следуют за движением корпуса.
            roll = 1.6*sin(u*1.65) + .75*beat*cos(u*2.5)
            x = 1.4*sin(u*1.65)
            y += 3.2*beat
            pitch = .68*beat
            brow -= .85*beat
        elif mode == "tea":
            _, stride, _ = tea_trip(u)
            phase = (max(0., u-3.45)+1) % 8
            gaze = 1.65*stride
            roll -= 3*stride
            y += abs(stride)*(2.6*sin(15*u)+1.)
            lift = smooth((phase-2)/1.3)*smooth((5.6-phase)/1.4)
            pitch = lift*.75
            roll -= lift*4
            y += 3*lift
        elif mode in ("focus", "book"):
            gaze_y = 1.2
            pitch = .52 + .1*sin(3*u)
            gaze = 1.8*(2*((u*.62)%1)-1) if mode == "book" else 1.1*sin(3*u)
            y += 2.2 + (.65*sin(10*u) if mode == "focus" else sin(2*u))
            roll += 1.9*sin(1.7*u)
        elif mode == "nap":
            roll = -7 + 1.1*sin(t*1.1)
            pitch = .7
            y = 4 + 2.25*sin(t*1.45)
        elif emotion in ("angry", "annoyed", "determined"):
            pitch = .43
            brow += 1.45 + .6*sin(t*4)
            roll *= .5
        elif emotion in ("sad", "crying", "nervous", "tired"):
            pitch, roll, y = .4, roll-4, y+3.
        elif emotion in ("smug", "smirk", "wink", "confused"):
            roll += 4
        elif emotion in ("happy", "excited", "laughing", "surprised"):
            y -= 1.5 + 1.1*sin(4*t)
        if mode is None:
            x += .8*self.pose.gaze
            pitch += .12*self.pose.gaze_y + .22*accent
            roll += .47*self.pose.gaze
        y += 1.3*accent
        roll += 1.2*accent*sin(t*3)
        age = t-self.blink_at
        blink = smooth(age/.065) * (1-smooth((age-.09)/.125))
        if mode == "tea":
            blink = max(blink, smooth((lift-.68)/.31))
            smile = .55*(1.-lift)
        if contact != self.contact:
            self.contact = contact
            if contact and t >= self.touch_ready:
                self.touch_at, self.touch_ready = t, t+1.4
                self.touch_side = 1 if target and target[0] > 0 else -1
                self.touch_kind = contact
        if listening or mode or speech or viseme is not None:
            self.touch_at = -10.
        age = t-self.touch_at
        if 0 <= age < 1.15:
            pulse = smooth(age/.21)*(1-smooth((age-.39)/.76))
            side = self.touch_side
            if self.touch_kind == "head":
                roll -= 4*side*pulse
                y += 2*pulse
                blink = max(blink, pulse)
                smile = max(smile, .85*pulse)
            elif self.touch_kind == "face":
                x -= 3*side*pulse
                brow += 1.4*pulse
                blink = max(blink, sin(pi*min(1., age/.29))**2)
            else:
                roll += 3*side*pulse
                y -= 2*pulse
        if idle:
            smile = max(smile, .42*warmth)
            pitch += .16*max(0., -warmth)
        if mode == "nap" or emotion == "blink":
            blink = 1.
        pose = self.pose
        pose.viseme = viseme
        jaw, spread = SHAPES.get(viseme, (speech, spread))
        if viseme in (0, 21):
            pose.jaw = 0.
        elif viseme is not None:
            jaw *= .85 + .25*speech
        for key, goal, speed in (("x", x, 12), ("y", y, 34 if mode=="music" else 13),
                                   ("roll", roll, 16), ("pitch", pitch, 32), ("breath", breath, 12),
                                   ("smile", smile, 12), ("glance", dx, 32),
                                   ("glance_y", dy, 32), ("gaze", gaze, 30), ("gaze_y", gaze_y, 24),
                                   ("accent", speech, 10 if speech > accent else 4),
                                   ("spread", spread, 50 if viseme is not None else 20),
                                   ("brow", brow, 16), ("lift", lift, 22),
                                   ("jaw", jaw, 57 if viseme is not None else 32)):
            value = getattr(pose, key)
            setattr(pose, key, value + (goal-value)*(1-exp(-speed*dt)))
        pose.lids = blink
        # Сначала переводим взгляд и только потом разворачиваем голову.
        turn = pose.gaze * (.45 if target is not None else .29)
        if mode in ("book", "focus", "music"):
            turn *= .45
        if mode == "tea":
            turn = .58*stride
        if mode == "nap" or listening:
            turn = 0.
        # Критическое затухание сохраняет скорость при смене цели взгляда.
        delta = pose.turn-turn
        rate = 10.
        slope = self.turn_velocity + rate*delta
        decay = exp(-rate*dt)
        pose.turn = turn + (delta+slope*dt)*decay
        self.turn_velocity = (self.turn_velocity-rate*slope*dt)*decay
        pose.locks = self.locks.step(dt, 9*pose.turn + 1.65*pose.roll + pose.x)
        # A slower torso follows the head. The knot stays pinned while the
        # free end of the tie swings back towards vertical under gravity.
        pose.sway += (pose.x-pose.sway)*(1-exp(-8*dt))
        velocity = self.tie_velocity
        goal = .52*pose.roll + .85*(pose.sway-pose.x)
        for _ in range(6):
            velocity += (92*(goal-pose.tie)-10*velocity)*dt/6
            pose.tie = max(-4., min(4., pose.tie+velocity*dt/6))
        self.tie_velocity = velocity
        return pose


# В дополнительных файлах глаз разные масштабы. Выражения собираются
# из совместимых с очками век, бровей и ртов исходного набора.
FEATURES = {
    "angry": ("angry","angry","angry"), "annoyed": ("annoyed","annoyed","annoyed"),
    "happy": ("happy","happy","happy"), "pleased": ("blink","happy","pleased"),
    "laughing": ("blink","happy","happy"), "surprised": ("surprised","surprised","surprised"),
    "smug": ("neutral","neutral","smug"), "smirk": ("deadpan","deadpan","smirk"),
    "sleepy": ("sleepy","neutral","sleepy"), "deadpan": ("deadpan","deadpan","deadpan"),
    "neutral": ("neutral","neutral","neutral"), "blink": ("blink","neutral","neutral"),
    "wink": ("neutral","neutral","smug"), "excited": ("surprised","happy","happy"),
    "confused": ("deadpan","surprised","sleepy"), "determined": ("neutral","angry","smirk"),
    "embarrassed": ("sleepy","neutral","smug"), "love": ("neutral","happy","pleased"),
    "nervous": ("surprised","neutral","sleepy"), "scared": ("surprised","surprised","angry"),
    "sad": ("sleepy","deadpan","annoyed"), "crying": ("blink","deadpan","annoyed"),
    "tired": ("sleepy","deadpan","deadpan"),
}


def transform(layer, matrix, size=None):
    return Image.fromarray(cv2.warpAffine(np.asarray(layer), matrix, size or layer.size,
                                         flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT))


class Rig:
    def __init__(self, path):
        self.mesh = HeadMesh()
        def read(name):
            with Image.open(path / (name + ".png")) as im:
                return im.convert("RGBA").resize((574, 640), Image.Resampling.LANCZOS)
        from ui import studio
        self.portrait = studio.Portrait(path, self.mesh)
        self.base, self.hair = self.portrait.base, Image.new("RGBA", (574,440))
        self.torso, self.nape = self.portrait.torso, self.portrait.nape
        self.blush = read("shyness_marks/shy").crop((0,0,574,440))
        self.deep = read("shyness_marks/very_shy").crop((0,0,574,440))
        self.mouths = {}
        for key in sorted({part for group in FEATURES.values() for part in group}):
            face = read("eyes/"+key)
            self.mouths[key] = face.crop((250,355,320,405))
        self.last_face = None
        self.face_since = 0
        self.arm_rig = ArmRig(path, self.torso)
        self.last_render = None
        self.flush = 0.

    def _face(self, emotion, p, speaking):
        eye, brow, mouth = FEATURES.get(emotion, FEATURES["neutral"])
        face = Image.new("RGBA", (190, 166))
        if emotion == "crying":
            d = ImageDraw.Draw(face)
            for x in (43,147):
                d.ellipse((x-3,93,x+3,105), fill="#a6e2fc", outline="#ffffff")
        if speaking and p.viseme == 21:
            d = ImageDraw.Draw(face)
            d.line([(84,137), (95,138), (106,137)], fill="#532f41", width=2)
        elif speaking and p.jaw > .055:
            d = ImageDraw.Draw(face)
            w = round(6 + 8*p.spread + 4*p.jaw)
            h = round(1 + (13-4*p.spread)*p.jaw)
            y = 137+round(2*p.jaw)
            if p.viseme in (15, 17, 18, 19):
                # Сомкнутые зубы видны узкой дугой, сходящей на нет у уголков.
                lip = Image.new("RGBA", (8*(w+2), 48))
                pen = ImageDraw.Draw(lip)
                for radius, height, color in ((w, 2.8, "#70384b"), (w-2, 1.15, "#fff5ec")):
                    points = []
                    for sign in (-1, 1):
                        for i in range(-radius, radius+1):
                            u = sign*i/radius
                            arc = 1-u*u
                            points.append((4*(w+2+sign*i), round(24+4*arc*(1+sign*height))))
                    pen.polygon(points, fill=color)
                face.alpha_composite(lip.resize((2*w+4, 12), Image.Resampling.LANCZOS),
                                     (93-w, y-6))
            elif h <= 2:
                if emotion in ("angry", "annoyed", "sad", "determined"):
                    d.arc((95-w,y-2,95+w,y+4), 195, 345, fill="#532f41", width=2)
                else:
                    d.arc((95-w,y-5,95+w,y+1), 8, 172, fill="#532f41", width=2)
            else:
                d.ellipse((95-w,y-h,95+w,y+h), fill="#692c44", outline="#422033", width=2)
                if h > 5 and p.viseme not in (3, 7, 8, 10):
                    d.ellipse((97-w,y+1,93+w,y+h-1), fill="#f58994")
                    d.arc((97-w,y-h+2,93+w,y+h-2), 215, 325, fill="#fff3e8", width=2)
        else:
            face.alpha_composite(self.mouths[mouth], (60,115))
        return self.portrait.compose(face, p, eye, brow, mouth, speaking, emotion)

    def render(self, t, p, emotion, hands=(), shy="not shy", speaking=False):
        image = self._render(t, p, emotion, hands, shy, speaking)
        if abs(p.tie) > .08 and not hands:
            # Only sample inside the shirt, below the knot.
            patch = image.crop((111, 280, 173, 320))
            pixels = cv2.warpAffine(np.asarray(patch),
                                    np.float32([[1, p.tie/40, 0], [0, 1, 0]]),
                                    patch.size, borderMode=cv2.BORDER_REPLICATE)
            image.paste(Image.fromarray(pixels[:, 6:-6]), (117, 280))
        return image

    def _render(self, t, p, emotion, hands, shy, speaking):
        dt = .033 if self.last_render is None else max(0., min(.15, t-self.last_render))
        self.last_render = t
        # Верх корпуса смещается вместе с головой, низ закреплён у края окна.
        sx, sy = 1.15*p.x + .4*p.sway, 1.48*p.y
        torso_matrix = np.array([[1., -sx/215, sx*256/215],
                                 [-.004*p.roll, 1.-sy/215, sy*256/215+1.136*p.roll]])
        face = self._face(emotion,p,speaking)
        if emotion != self.last_face:
            self.previous_face = self.last_face
            self.face_since, self.last_face = t, emotion
        if self.previous_face and t-self.face_since < .19:
            # При смене выражения веки на мгновение смыкаются.
            f = clamp((t-self.face_since)/.19)
            before = p.lids
            p.lids = max(before, sin(pi*f)**2)
            face = self._face(self.previous_face if f < .5 else emotion, p, speaking)
            p.lids = before
        warm = shy != "not shy" or emotion in ("love","embarrassed")
        self.flush += (float(warm)-self.flush)*(1-exp(-dt*(5 if warm else 3)))
        tint = self.deep if shy == "very shy" else self.blush
        key = self.arm_rig.pose(dt, hands, speaking)
        body = self.arm_rig.frame(*key)
        torso_matrix[:,2] += 64*(np.array([0.,1.])-torso_matrix[:,1])
        if self.mesh.gpu is not None:
            try:
                return self.mesh.gpu.draw(self, p, face, tint, torso_matrix, key, body)
            except Exception:
                logging.getLogger(__name__).exception("Переход на CPU")
                self.mesh.close()
        frame = Image.new("RGBA",(574,640))
        a,b,amount = pair(p.turn)
        back = Image.blend(self.portrait.backs[a],self.portrait.backs[b],amount)
        frame.alpha_composite(transform(self.mesh.render(back, None, p), p.matrix()))
        frame.alpha_composite(transform(body, torso_matrix), (0,320))
        a,b,amount = pair(p.turn)
        head = Image.blend(self.portrait.cels[a], self.portrait.cels[b], amount)
        hair = self.hair
        head.alpha_composite(face, (190,240))
        if self.flush > .01:
            tint = tint.copy()
            tint.putalpha(tint.getchannel("A").point(lambda a: a*self.flush))
            head.alpha_composite(tint)
        head = self.mesh.render(head, hair, p)
        frame.alpha_composite(transform(head, p.matrix()))
        if max(key) >= 13:
            front = self.arm_rig.foreground(body)
            frame.alpha_composite(transform(front, torso_matrix), (0,320))
        result = cv2.resize(np.asarray(frame),(287,320),interpolation=cv2.INTER_AREA)
        result[:,:,3] = np.where(result[:,:,3]>115,255,0)
        return Image.fromarray(result)
