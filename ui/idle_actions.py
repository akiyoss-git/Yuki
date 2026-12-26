"""Short silent actions, rendered from complete drawings at display resolution."""
from concurrent.futures import ThreadPoolExecutor
from random import uniform
import logging

import cv2
import numpy as np
from PIL import Image


# Hold time at full extension. The release runs through the same poses.
HOLDS = {"adjust": .16, "yawn": .52, "stretch": .65}
FPS = 30
STEPS = 3
SIZE = (287, 320)


def _drawings(path, name):
    with Image.open(path / f"idle_{name}.png") as sheet:
        atlas = np.asarray(sheet.convert("RGBA"))
    # Align the tie and hairline to the live portrait. The gutters are
    # slightly different widths, so dividing the sheet by four drifts.
    yy, xx = np.indices(SIZE[::-1], dtype=np.float32)
    sy = np.interp(yy, [0, 66, 158, 208, 279, 319],
                   [-75, 8, 125, 188, 282, 307]).astype(np.float32)
    for row, top in enumerate((0, 311, 621, 932)):
        for col, center in enumerate((163, 479, 794, 1109)):
            x = col*316
            cell = atlas[top:top+310, x:x+316].copy()
            cell[:4] = 0  # exclude the preceding row's shirt hem
            cell[cell[:,:,3] < 100] = 0
            sx = (xx-142)/.749 + center-x
            yield cv2.remap(cell, sx, sy, cv2.INTER_LINEAR)


def _guide(frame):
    r, g, b, alpha = frame.astype(np.int16).transpose(2,0,1)
    skin = (r-b > 28) & (g-b > 5) & (alpha > 100)
    gray = cv2.cvtColor(frame, cv2.COLOR_RGBA2GRAY)
    return (gray//2 + 95*skin + alpha//8).astype(np.uint8)


def _image(frame):
    result = frame.copy()
    # Remove detached specks from the atlas matte before colour keying.
    _, labels = cv2.connectedComponents((result[:,:,3] > 115).astype(np.uint8))
    result[:,:,3] = np.where(labels == labels[160,142], 255, 0)
    return Image.fromarray(result)


class _PortraitFit:
    """Keep the live portrait's proportions when the action sheets change."""
    def __init__(self, path):
        from ui.studio import SCALE
        with Image.open(path / "yuki_reference.png") as original:
            art = np.asarray(original.convert("RGBA"))
        width = round(art.shape[1]*SCALE)
        left = 285-round(598*SCALE)
        canvas = np.zeros((640,574,4), np.uint8)
        canvas[131:,left:left+width] = cv2.resize(art, (width,509), interpolation=cv2.INTER_AREA)
        self.base = cv2.resize(canvas, SIZE, interpolation=cv2.INTER_AREA)
        self.y, self.x = np.indices(SIZE[::-1], dtype=np.float32)
        d = abs(self.x-142)
        # Match cheek / jaw width, tapering to zero outside the bob.
        extent = np.interp(d, [0,32,49,68,85], [0,2.4,2.6,2.,0])
        self.face_x = (self.x-np.sign(self.x-142)*extent).astype(np.float32)
        seam = np.interp(self.y, [215,230,246,268,283,300,319],
                         [29,61,60,54,60,62,59])
        self.sleeve = np.clip((d-seam+2)/4,0,1)*np.clip((self.y-218)/15,0,1)

    def apply(self, frame, name, phase):
        x,y = self.x,self.y
        d = abs(x-142)
        base = self.base
        strength = min(1., phase/3)
        if name == "adjust":
            # Lift the original rims without replacing the face under them.
            zone = np.clip((19-abs(y-165))/7,0,1)*np.clip((47-d)/8,0,1)
            push = np.float32(np.clip((phase-13.6)/1.4, 0, 1))
            if push:
                base = cv2.remap(base, x, y+zone*push*1.6, cv2.INTER_LINEAR)
            weight = self.sleeve*(x>142)*np.clip((phase-3)/6,0,1)
            moving = (x>169)&(y>152) | (x>129)&(y>221)
        else:
            head = np.clip((224-y)/12,0,1)*np.clip((80-d)/15,0,1)
            if name == "yawn":
                weight = self.sleeve*(x>142)*np.clip((phase-5)/6,0,1)
                moving = (y>207)&(x>112)
            else:
                lift = np.clip((phase-5)/6,0,1)
                weight = self.sleeve*lift
                shoulder = np.clip((d-22)/8, 0, 1)*np.clip((216+.37*d-y)/6, 0, 1)
                weight = np.maximum(weight, lift*shoulder)
                moving = (y>214)&(d>8) | (d>51)
            head *= strength
            face = cv2.remap(frame, self.face_x, y, cv2.INTER_LINEAR)
            base = (base+(face.astype(np.float32)-base)*head[...,None]).astype(np.uint8)

        # Only the actual hand may cover the fixed collar and shirt.
        r,g,b,a = frame.astype(np.int16).transpose(2,0,1)
        skin = moving & (r-b>25) & (g-b>5) & (r>125) & (a>128)
        skin &= (y>243) | (d>24) | ((name=="yawn") & (phase>9))
        if name == "adjust":
            skin &= (x>177) | (y>214)
        _, labels, stats, _ = cv2.connectedComponentsWithStats(skin.astype(np.uint8))
        mask = (labels>0)&(stats[labels,cv2.CC_STAT_AREA]>45)
        edge = cv2.dilate(mask.astype(np.uint8), np.ones((3,3), np.uint8))
        hand = cv2.GaussianBlur(edge.astype(np.float32), (5,5), .7)
        weight = np.maximum(weight, hand*strength)
        pose = base + (frame.astype(np.float32)-base)*weight[..., None]
        return _image(self.move(pose.clip(0, 255).astype(np.uint8), name, phase))

    def move(self, pose, name, phase):
        # The return plays backwards. Ease into the hold at zero velocity.
        t = phase / (19 if name == "stretch" else 15)
        rise = t*t*(3-2*t)
        swing = np.sin(np.pi*t)**2
        if name == "adjust":
            angle, lift = 1.25*rise + .55*swing, rise + 1.5*swing
        elif name == "yawn":
            angle, lift = -1.6*rise, 4*rise + 2*swing
        else:
            angle, lift = -.9*swing, 9*rise - 3*swing

        # Rotate about the waist. Move hand and glasses together, with
        # extra elevation at the outer shoulders as the arms go up.
        matrix = cv2.getRotationMatrix2D((142, 319), angle, 1)
        matrix[1, 2] -= lift
        a, b = cv2.invertAffineTransform(matrix).astype(np.float32)
        x = self.x*a[0] + self.y*a[1] + a[2]
        y = self.x*b[0] + self.y*b[1] + b[2]
        shoulder = np.exp(-((y-235)/34)**2)
        for side in ((-1, 1) if name == "stretch" else (1,)):
            y += 3*rise*shoulder*np.exp(-((x-142-side*67)/28)**2)
        return cv2.remap(pose, x, y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def build_clip(path, name):
    fit = _PortraitFit(path)
    drawings = list(_drawings(path, name))
    if name == "stretch":
        # Extra drawings for the outward swing of both elbows.
        bridge = list(_drawings(path, "bridge"))
        drawings[4:6] = [bridge[i] for i in (4, 5, 6, 7, 9, 12)]
    grid = np.indices(SIZE[::-1], dtype=np.float32)[::-1].transpose(1,2,0)
    tracker = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    tracker.setFinestScale(1)
    frames = [fit.apply(drawings[0],name,0)]
    for a, b in zip(drawings, drawings[1:]):
        ga, gb = _guide(a), _guide(b)
        ab = cv2.GaussianBlur(tracker.calc(ga, gb, None), (9,9), 2)
        ba = cv2.GaussianBlur(tracker.calc(gb, ga, None), (9,9), 2)
        for step in range(1, STEPS):
            f = step/STEPS
            # Estimate the source coordinates at the intermediate time.
            u = grid - f*cv2.remap(ab, grid-f*ab, None, cv2.INTER_LINEAR)
            v = grid - (1-f)*cv2.remap(ba, grid-(1-f)*ba, None, cv2.INTER_LINEAR)
            left = cv2.remap(a, u, None, cv2.INTER_LINEAR)
            right = cv2.remap(b, v, None, cv2.INTER_LINEAR)
            frames.append(fit.apply(cv2.addWeighted(left,1-f,right,f,0), name, len(frames)/STEPS))
        frames.append(fit.apply(b, name, len(frames)/STEPS))
    return frames


class IdleActions:
    def __init__(self, path):
        # Optical flow must never block the Tk event loop.
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="idle-cels")
        self.clips = {name: self.worker.submit(build_clip, path, name) for name in HOLDS}
        self.next_at = {"adjust": uniform(25, 50), "yawn": uniform(100, 180)}
        self.stretching = False
        self.active = None
        self.quiet_since = 0.
        self.started = -20.

    def close(self):
        self.worker.shutdown(wait=False, cancel_futures=True)

    def sample(self, t, quiet, stretching=False, arm_time=0.):
        stretch = stretching and not self.stretching
        self.stretching = stretching
        if not quiet:
            self.quiet_since = t
            self.active = None
            return None
        if not self.active:
            if stretch:
                name = "stretch"
            elif not stretching and t-self.quiet_since >= 4:
                name = min(self.next_at, key=self.next_at.get)
                if t < self.next_at[name]:
                    return None
            else:
                return None
            if not self.clips[name].done():
                return None
            error = self.clips[name].exception()
            if error:
                logging.getLogger(__name__).warning("Idle action %s unavailable: %s", name, error)
                if name in self.next_at:
                    self.next_at[name] = float("inf")
                return None
            # Let the previous gesture settle before switching to full drawings.
            self.active, self.started = name, t+max(.35, arm_time)
            if name in self.next_at:
                intervals = (60,125) if name == "adjust" else (160,280)
                self.next_at[name] = t+uniform(*intervals)
        clip = self.clips[self.active].result()
        age = t-self.started
        duration = (len(clip)-1)/FPS
        remaining = 2*duration + HOLDS[self.active] + .6 - age
        if remaining <= 0:
            self.active = None
            self.quiet_since = t
            return None
        edge = min(age, remaining)
        index = max(0, min(len(clip)-1, round((edge-.30)*FPS)))
        return clip[index], max(0., min(1., edge/.30))

    @staticmethod
    def blend(base, frame, weight):
        # The desktop window uses a binary colour key.
        if weight <= 0:
            return base
        return _image(np.asarray(Image.blend(base, frame, weight)))
