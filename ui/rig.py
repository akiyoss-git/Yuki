"""Послойный рендер Юки. Скелет в координатах 287×320, расчёт с двойным разрешением."""
from dataclasses import dataclass
import logging
from math import sin, cos, pi, exp

import cv2
import numpy as np
from PIL import Image, ImageDraw
from ui.arms import ArmRig, load_gestures, split_sleeves
from ui.mesh import HeadMesh, Locks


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
        if t-self.started > 1.45 and (word or level > .26 >= self.previous):
            self.side = "right" if self.side == "left" else "left"
            reflective = emotion in ("confused", "sad", "embarrassed", "nervous", "love")
            self.hand = self.side + ("_to_face" if reflective else "_towards")
            self.started = self.voiced = t
        self.previous = level
        age = t-self.started
        if not self.hand or age > 1.24 or (age > .72 and t-self.voiced > .34):
            self.hand = None
            pose.gesture = 0.
            return ()
        pose.gesture = smooth(age/.56)*(1-smooth((age-.68)/.56))*(.8+.35*pose.accent)
        return (self.hand,)


class Motion:
    def __init__(self):
        self.pose = Pose()
        self.last = None
        self.last_mode = None
        self.since = 0.
        self.locks = Locks()
        self.turn_velocity = 0.
        self.blink_at = -10.

    def sample(self, t, mode=None, emotion="neutral", beat=0., speech=0.,
               target=None, listening=False, spread=.5, viseme=None):
        dt = min(.1, max(.001, t-self.last)) if self.last is not None else .04
        self.last = t
        if mode != self.last_mode:
            self.since, self.last_mode = t, mode
        u = t-self.since
        breath = sin(t*1.62) + .18*sin(t*3.24-.7)
        roll = 1.65*sin(.82*t) + .75*sin(t*1.79)
        x, y = 1.65*sin(.74*t), -1.35*breath
        pitch = 0.
        # Короткий перевод взгляда, затем фиксация. Голова догоняет глаза.
        phase = t % 12.7
        gaze, gaze_y = next((gx, gy) for end, gx, gy in (
            (1.8, 0., 0.), (2.65, -1.6, .45), (5.4, 0., 0.),
            (6.85, 1.9, -.65), (7.4, 1.4, .4), (10.8, 0., 0.),
            (11.7, -.9, -.6), (12.7, 0., 0.)) if phase < end)
        if target is not None:
            gaze, gaze_y = target
        if listening:
            gaze, gaze_y = 0., 0.
            roll = -3.4 + .6*sin(t*2)
            pitch = -.26
        accent = self.pose.accent
        brow = .4*sin(2.2*t) - 1.9*accent - float(listening)
        lift = 0.
        if mode == "music":
            # Кивок вокруг основания шеи. Плечи следуют за движением корпуса.
            roll = 1.6*sin(u*1.65) + .75*beat*cos(u*2.5)
            x = 1.4*sin(u*1.65)
            y += 3.2*beat
            pitch = .68*beat
            brow -= .85*beat
        elif mode == "tea":
            phase = (u+1) % 8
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
        if mode == "nap" or emotion == "blink":
            blink = 1.
        pose = self.pose
        pose.viseme = viseme
        jaw, spread = SHAPES.get(viseme, (speech, spread))
        if viseme in (0, 21):
            pose.jaw = 0.
        elif viseme is not None:
            jaw *= .85 + .25*speech
        for key, target, speed in (("x", x, 12), ("y", y, 34 if mode=="music" else 13),
                                   ("roll", roll, 16), ("pitch", pitch, 32), ("breath", breath, 12),
                                   ("gaze", gaze, 30), ("gaze_y", gaze_y, 24),
                                   ("accent", speech, 10 if speech > accent else 4),
                                   ("spread", spread, 50 if viseme is not None else 20),
                                   ("brow", brow, 16), ("lift", lift, 22),
                                   ("jaw", jaw, 57 if viseme is not None else 32)):
            value = getattr(pose, key)
            setattr(pose, key, value + (target-value)*(1-exp(-speed*dt)))
        pose.lids = blink
        # Сначала переводим взгляд и только потом разворачиваем голову.
        turn = pose.gaze * (.45 if target is not None else .29)
        if mode in ("book", "focus", "music"):
            turn *= .45
        if mode in ("tea", "nap") or listening:
            turn = 0.
        # Критическое затухание сохраняет скорость при смене цели взгляда.
        delta = pose.turn-turn
        rate = 10.
        slope = self.turn_velocity + rate*delta
        decay = exp(-rate*dt)
        pose.turn = turn + (delta+slope*dt)*decay
        self.turn_velocity = (self.turn_velocity-rate*slope*dt)*decay
        pose.locks = self.locks.step(dt, 9*pose.turn + 1.65*pose.roll + pose.x)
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


class FaceDepth:
    """Свет на скулах и тень от оправы в локальных координатах лица."""
    @staticmethod
    def paint(base, plate):
        # Совмещаем переносицу, скулы и подбородок с текстурой освещения.
        y, x = np.indices((440,574), dtype=np.float32)
        v = np.interp(y, [0, 157, 273, 314, 347, 416, 440],
                      [0, 49, 575, 691, 855, 1196, 1253]).astype(np.float32)
        u = 611 + (x-285)*4.65
        sample = cv2.remap(plate, u, v, cv2.INTER_LINEAR)
        pixels = np.array(base)
        skin = pixels[:,:,0].astype(float) - pixels[:,:,2]
        opacity = np.clip((skin-8)/19,0,1)*np.clip((96-abs(x-285))/15,0,1)
        opacity = np.maximum(opacity, np.clip(1-((x-285)/12)**2-((y-347)/13)**2,0,1))
        weight = (opacity*sample[:,:,3]/255*.78)[:,:,None]
        pixels[:,:,:3] = pixels[:,:,:3]*(1-weight) + sample[:,:,:3]*weight
        return Image.fromarray(pixels)

    def __init__(self, glasses, fringe):
        self.frames = np.asarray(glasses)
        self.fringe = cv2.GaussianBlur(
            np.asarray(fringe.crop((190,240,380,406)))[:,:,3], (11,11), 2.4)
        self.shadow = cv2.GaussianBlur(self.frames[:,:,3], (7,7), 1.4)
        y, x = np.indices((166,190), dtype=np.float32)
        x -= 95
        self.x, self.y = x, y
        self.edge = np.clip((80-np.abs(x)-np.maximum(y-120,0)*1.12)/10,0,1)
        self.edge *= np.clip((y-15)/31,0,1)*np.clip((166-y)/13,0,1)
        self.sides = {}
        for direction in (-1,1):
            u = direction*x
            cheek = np.clip((u-19)/49,0,1)**1.5
            cheek += .30*np.exp(-((u+55)/23)**2-((y-116)/26)**2)
            nose = np.exp(-((u-6)/5)**2-((y-109)/8)**2)
            jaw = np.clip((y-133+abs(x)*.37)/32,0,1)
            self.sides[direction] = self.edge*(104*cheek + 109*nose + 48*jaw)
        self.lens = np.clip((76-abs(x))/25,0,1)

    def compose(self, features, turn):
        turn = float(max(-1., min(1., turn)))
        # Переносица оправы ближе к камере, концы дужек закреплены.
        sx = self.x + 95 - 4.7*turn*self.lens
        frame = cv2.remap(self.frames, sx, self.y, cv2.INTER_LINEAR)
        shadow = cv2.remap(self.shadow, self.x+95+turn*2, self.y-4, cv2.INTER_LINEAR)
        locks = cv2.remap(self.fringe, self.x+92-6*turn, self.y-8, cv2.INTER_LINEAR)
        eyelids = cv2.GaussianBlur(np.asarray(features)[:,:,3], (9,9), 2.1)
        alpha = (abs(turn)*self.sides[1 if turn>=0 else -1]*.66 + shadow*.35
                 + locks*.39*self.edge + eyelids*.22)
        light = Image.new("RGBA", features.size, (212,121,99,0))
        light.putalpha(Image.fromarray(np.minimum(160,alpha).astype(np.uint8)))
        light.alpha_composite(features)
        light.alpha_composite(Image.fromarray(frame))
        return light


class Rig:
    def __init__(self, path):
        self.mesh = HeadMesh()
        def read(name):
            with Image.open(path / (name + ".png")) as im:
                return im.convert("RGBA").resize((574, 640), Image.Resampling.LANCZOS)
        body = read("body")
        self.base = body.crop((0, 0, 574, 440))
        # Вырез проходит по челюсти, шея остаётся на слое корпуса.
        cut = ImageDraw.Draw(self.base)
        cut.polygon([(0,425),(250,425),(250,398),(268,409),(284,416),
                     (301,409),(316,398),(316,425),(574,425),(574,440),(0,440)], fill=0)
        # Затылочные пряди за шеей, челюсть перед ней. На исходном арте
        # затылок и подбородок нарисованы на одном слое.
        self.nape = self.base.copy()
        back = ImageDraw.Draw(self.nape)
        back.rectangle((0,0,574,376), fill=0)
        back.rectangle((0,377,197,440), fill=0)
        back.rectangle((371,377,574,440), fill=0)
        back.polygon([(219,377),(285,421),(351,377)], fill="#433851")
        back.polygon([(243,395),(284,413),(327,395),(309,416),(257,416)], fill="#433851")
        cut.polygon([(197,382),(228,382),(251,398),(268,409),(284,416),(301,409),
                     (316,398),(340,382),(371,382),(371,440),(197,440)], fill=0)
        # За линией челюсти продолжаем исходную тень шеи без поперечного шва.
        self.torso = Image.new("RGBA", (574,256))
        self.torso.paste(body.crop((0,425,574,640)), (0,41))
        neck = body.crop((251,425,314,426)).resize((63,41))
        self.torso.paste(neck, (251,0))
        self.hair = read("hair").crop((0,0,574,440))
        with Image.open(path / "turn_right.png") as view:
            self.views = {side: self.mesh.register_view(view.convert("RGBA"), side)
                          for side in (-1, 1)}
        glasses = read("glasses").crop((190,240,380,406))
        for side, (profile, _) in self.views.items():
            profile.paste(self.base.crop((279,340,292,356)), (279,340))
            # Сохраняем пробор и чёлку во всех ракурсах. Новый рисунок открывает
            # висок, ухо, затылок и скулу, когда они становятся видны сбоку.
            yy, xx = np.indices((440,574), dtype=np.float32)
            temple = np.clip(((285-xx)*side-49)/10, 0, 1)*np.clip((yy-192)/48, 0, 1)
            jaw = np.clip((yy-355)/20, 0, 1)*np.clip((76-abs(xx-285))/18,0,1)
            mask = Image.fromarray((255*np.maximum(temple, jaw)).astype(np.uint8))
            fringe = self.views[side][1]
            self.views[side] = (Image.composite(profile.convert("RGBa"), self.base.convert("RGBa"), mask).convert("RGBA"),
                                Image.composite(fringe.convert("RGBa"), self.hair.convert("RGBa"), mask).convert("RGBA"))
        # Концы дужек скрыты боковыми прядями, не пересекают открытое ухо.
        ImageDraw.Draw(glasses).rectangle((0,60,14,120), fill=0)
        ImageDraw.Draw(glasses).rectangle((176,60,190,120), fill=0)
        with Image.open(path / "skin_light.png") as texture:
            plate = np.asarray(texture.convert("RGBA"))
            self.base = FaceDepth.paint(self.base, plate)
            self.views = {side: (FaceDepth.paint(base,plate), hair)
                          for side,(base,hair) in self.views.items()}
        self.optics = FaceDepth(glasses, self.hair)
        self.blush = read("shyness_marks/shy").crop((0,0,574,440))
        self.deep = read("shyness_marks/very_shy").crop((0,0,574,440))
        self.arms = load_gestures(path)
        self.eyes, self.brows, self.mouths = {}, {}, {}
        for key in sorted({part for group in FEATURES.values() for part in group}):
            face = read("eyes/"+key)
            edge = {"angry":295, "annoyed":291, "surprised":283}.get(key,291)
            self.brows[key] = face.crop((195,245,375,edge))
            self.eyes[key] = (face.crop((195,edge,375,345)), edge)
            self.mouths[key] = face.crop((250,355,320,405))
        self.last_face = None
        self.face_since = 0
        self.arms.update(split_sleeves(self.torso))
        self.arm_rig = ArmRig()
        self.last_render = None
        self.flush = 0.
        # Неподвижный контур глаза. Максимальное смещение в зоне радужки.
        yy, xx = np.indices((62, 90), dtype=np.float32)
        self.eye_grid = xx, yy
        self.eye_masks = {}
        for key, (strip, edge) in self.eyes.items():
            for lo, center in ((0,45), (90,48)):
                pixels = np.asarray(strip)[:, lo:lo+90]
                inside = ((pixels[:,:,3] > 170) & (pixels[:,:,:3].max(axis=2) > 31))
                dist = cv2.distanceTransform(inside.astype(np.uint8), cv2.DIST_L2, 3)
                self.eye_masks[key, lo] = np.minimum(dist/5, 1.) * np.clip(
                    (25-abs(xx[:strip.height]-center))/11, 0, 1)

    def _face(self, emotion, p, speaking):
        eye, brow, mouth = FEATURES.get(emotion, FEATURES["neutral"])
        face = Image.new("RGBA", (190, 166))
        for side in (-1, 1):
            lo = 0 if side < 0 else 90
            strip = self.brows[brow]
            eyebrow = strip.crop((lo,0,lo+90,strip.height))
            tilt = 0
            if emotion in ("sad","crying","nervous","scared"):
                tilt = -side*16
            elif emotion == "confused" and side == 1:
                tilt = -15
            if tilt:
                eyebrow = eyebrow.rotate(tilt, Image.Resampling.BICUBIC)
            offset = -5 if (emotion in ("smirk","confused") and side == 1) else 0
            face.alpha_composite(eyebrow, (5+lo, 5+round(2*p.brow)+offset))
            blink = p.lids if eye != "blink" else 1
            if emotion == "wink" and side == 1:
                blink = 1
            closed = blink > .82
            strip, edge = self.eyes["blink" if closed else eye]
            lid = strip.crop((lo,0,lo+90,strip.height))
            if not closed and eye != "happy":
                mask = self.eye_masks[eye, lo]
                xx, yy = self.eye_grid
                lid = Image.fromarray(cv2.remap(np.asarray(lid),
                    xx[:lid.height]-mask*np.float32(1.7*p.gaze - .65*p.turn),
                    yy[:lid.height]-mask*np.float32(2*p.gaze_y), cv2.INTER_LINEAR))
            height = lid.height if closed else max(4, round(lid.height * (1-blink*.9)))
            if height != lid.height:
                lid = lid.resize((90,height), Image.Resampling.BILINEAR)
            face.alpha_composite(lid, (5+lo, edge-240+round((strip.height-height)*.67)))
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
                d.rounded_rectangle((95-w,y-3,95+w,y+3), radius=3,
                                    fill="#fff5ec", outline="#70384b", width=2)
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
        return face

    def view(self, p):
        return (1 if p.turn >= 0 else -1), smooth((abs(p.turn)-.46)/.46)

    def render(self, t, p, emotion, hands=(), shy="not shy", speaking=False):
        dt = .033 if self.last_render is None else max(0., min(.15, t-self.last_render))
        self.last_render = t
        # Верх корпуса смещается вместе с головой, низ закреплён у края окна.
        sx, sy = 1.55*p.x, 1.48*p.y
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
        face = self.optics.compose(face, p.turn)
        warm = shy != "not shy" or emotion in ("love","embarrassed")
        self.flush += (float(warm)-self.flush)*(1-exp(-dt*(5 if warm else 3)))
        tint = self.deep if shy == "very shy" else self.blush
        sleeves, arms = self.arm_rig.pose(dt, hands, p, torso_matrix)
        if self.mesh.gpu is not None:
            try:
                return self.mesh.gpu.draw(self, p, face, tint, torso_matrix, sleeves, arms)
            except Exception:
                logging.getLogger(__name__).exception("Переход на CPU")
                self.mesh.close()
        frame = Image.new("RGBA",(574,640))
        frame.alpha_composite(transform(self.mesh.render(self.nape, None, p), p.matrix()))
        for name, matrix in sleeves:
            frame.alpha_composite(transform(self.arms[name], matrix, frame.size))
        frame.alpha_composite(transform(self.torso, torso_matrix), (0,384))
        side, amount = self.view(p)
        base, fringe = self.views[side]
        head = Image.blend(self.base, base, amount)
        hair = Image.blend(self.hair, fringe, amount)
        head.alpha_composite(face, (190,240))
        if self.flush > .01:
            tint = tint.copy()
            tint.putalpha(tint.getchannel("A").point(lambda a: a*self.flush))
            head.alpha_composite(tint)
        head = self.mesh.render(head, hair, p)
        frame.alpha_composite(transform(head, p.matrix()))
        for name, matrix in arms:
            frame.alpha_composite(transform(self.arms[name], matrix, frame.size))
        result = cv2.resize(np.asarray(frame),(287,320),interpolation=cv2.INTER_AREA)
        result[:,:,3] = np.where(result[:,:,3]>115,255,0)
        return Image.fromarray(result)
