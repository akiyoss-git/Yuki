"""Whole torso cels. The head remains independent for speech and tracking."""
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image


class ArmRig:
    # Registered at the tie knot (216, 287) in each 418 px square.
    sequence = (("lift", 0), ("lift", 1), ("lift", 2), ("wave", 2),
                ("lift", 3), ("lift", 4), ("lift", 5), ("lift", 6),
                ("bend", 1), ("bend", 2), ("bend", 3), ("bend", 4),
                ("open", 2), ("open", 3), ("open", 4), ("open", 5),
                ("open", 6), ("open", 7), ("open", 8))

    def __init__(self, path, torso):
        self.rest = Image.new("RGBA", (574, 320))
        self.rest.paste(torso, (0, 64))
        self.cels = [self.rest]
        self.phase = [0., 0.]
        self.sources = [None]
        sheets = {}
        for name, i in self.sequence:
            if name not in sheets:
                with Image.open(path / f"pose_{name}.png") as sheet:
                    sheets[name] = np.asarray(sheet.convert("RGBA"))
            x, y = i%3*418, i//3*418
            cell = sheets[name][y:y+418, x:x+418]
            source = self.register(cell)
            self.sources.append(source)
            self.cels.append(Image.fromarray(source[:320]))
        self.motion = self._motion(self.sources[1:])
        self.grid = np.indices((366,334), dtype=np.float32)[::-1].transpose(1,2,0).copy()
        # Prepare fractional cels once. Optical flow must stay out of the
        # 33 ms render budget, including the very first spoken phrase.
        self.frames = [self._sample(i/4) for i in range(4*len(self.sequence)+1)]
        del self.sources, self.grid, self.motion
        self.frame = lru_cache(maxsize=24)(self._frame)

    def register(self, cell):
        # Use the original neck behind the moving chin. Keep raised fingers
        # beyond the collar, excluding the stationary bob from the sheet.
        y, x = np.indices(cell.shape[:2])
        r, g, b = cell[:,:,:3].astype(np.int16).transpose(2,0,1)
        fingers = (x > 257) & (y > 140) & (r-b > 25) & (r-g > 10)
        fingers = cv2.dilate(fingers.astype(np.uint8), np.ones((3,3), np.uint8))
        edge = np.interp(abs(x-216), [0,26,50,88,102], [195,197,209,215,217])
        body = cell.copy()
        body[(y < edge) & (fingers == 0)] = 0
        body[body[:,:,3] < 60] = 0
        image = cv2.warpAffine(body, np.array([[1.46,0,285-216*1.46],
                                              [0,1.51,246-287*1.51]]), (574,406))
        # Blend across the shadow under the chin, above the collar.
        y, x = np.indices((160, 574))
        keep = np.clip((142-y)/22, 0, 1)*np.clip((63-abs(x-285))/15, 0, 1)
        rest = np.asarray(self.rest)[:160]
        image[:160] = (image[:160]*(1-keep[...,None]) + rest*keep[...,None])
        # Skin colour also picks up the ear and cheek. Only the connected
        # silhouette containing the shirt belongs to this layer.
        _, labels = cv2.connectedComponents((image[:,:,3] > 128).astype(np.uint8))
        mask = (labels == labels[220,285]).astype(np.uint8)
        image[cv2.dilate(mask, np.ones((3,3), np.uint8)) == 0] = 0
        return image

    @staticmethod
    def foreground(body):
        # Same cel, same transform. Only fingers above the shoulder can
        # occlude the moving hair. Keep the neck behind the head.
        top = body.crop((0,0,574,140))
        top.paste((0,0,0,0), (219,0,351,140))
        return top

    @staticmethod
    def _motion(cels):
        # Track the arm below the viewport too, before fingers cross its edge.
        tracker = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        gray = []
        for cel in cels:
            crop = cel[40:,240:]
            r, g, b, alpha = crop.astype(np.int16).transpose(2,0,1)
            skin = (r-b > 29) & (g-b > 6) & (r > 140) & (alpha > 128)
            value = cv2.cvtColor(crop, cv2.COLOR_RGBA2GRAY)//3 + 165*skin
            gray.append(value.astype(np.uint8))
        return {i: (tracker.calc(a, b, None), tracker.calc(b, a, None))
                for i, (a, b) in enumerate(zip(gray, gray[1:]), 1) if i >= 3}

    travel = ((0,0), (0,0), (0,0), (6,-10), (-20,-15), (-11,-18), (-10,-26),
              (3,-31), (-2,-43), (1,-46), (8,-26), (31,-15), (22,-19),
              (-5,-5), (-2,-8), (0,-7), (0,-8), (0,-11), (0,-8))

    def _sample(self, phase):
        i = int(phase)
        f = phase-i
        if not f:
            return self.cels[i]
        if i < 3:
            return Image.blend(self.cels[i], self.cels[i+1], f)
        # Match the silhouettes before mixing to avoid a second translucent hand.
        a, b = self.motion[i]
        # Sample each flow at the limb's estimated position in its source.
        dx, dy = self.travel[i]
        offset = np.array([dx,dy],np.float32)
        a = cv2.remap(a, self.grid-f*offset, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        b = cv2.remap(b, self.grid+(1-f)*offset, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if 6 <= i <= 11:
            # At the tie the moving hand covers fabric and uncovers it on
            # the other side. Follow the fingers, then feather into the sleeve.
            x, y = self.grid.transpose(2,0,1)
            ridge = (320, 291, 259, 218, 172, 146)[i-6] + f*dy
            slope = (0., .12, .28, .52, .66, .72)[i-6]
            distance = y-ridge-slope*(x-90).clip(0,125)
            hand = np.clip((182-x)/50,0,1)*np.clip((x-18)/25,0,1)
            follow = (hand*np.clip((77-abs(distance))/32,0,1))[...,None]
            a = a*(1-follow)+offset*follow
            b = b*(1-follow)-offset*follow
        first = cv2.remap(self.sources[i][40:,240:], self.grid-f*a, None, cv2.INTER_LINEAR)
        second = cv2.remap(self.sources[i+1][40:,240:], self.grid-(1-f)*b, None, cv2.INTER_LINEAR)
        body = Image.blend(self.cels[i], self.cels[i+1], f)
        mixed = cv2.addWeighted(first, 1-f, second, f, 0)
        if 6 <= i <= 11:
            weight = np.clip((distance+22)/44,0,1)
            weight = (f + hand*(weight-f))[...,None]
            moving = first*(1-weight)+second*weight
            # Keep collar lines fixed outside the moving skin silhouette.
            r, g, blue = moving[:,:,:3].transpose(2,0,1)
            skin = ((r-blue > 22) & (g-blue > 4) & (r > 120)).astype(np.uint8)
            mask = cv2.GaussianBlur(cv2.dilate(skin, np.ones((11,11), np.uint8))
                                    .astype(np.float32), (9,9), 2)
            still = self.sources[i][40:,240:]*(1-weight)+self.sources[i+1][40:,240:]*weight
            mask = (1-hand*(1-mask))[...,None]
            mixed = (moving*mask+still*(1-mask)).astype(np.uint8)
        body.paste(Image.fromarray(mixed), (240,40))
        return body

    def _frame(self, right, left):
        if not (left or right):
            return self.rest
        body = self.frames[round(4*(left or right))].copy()
        if right and left:
            half = self.frames[round(4*right)].crop((285,0,570,320))
            body.paste(half.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (0,0))
        elif right:
            body = body.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            body = body.crop((4,0,578,320))
        return Image.blend(self.rest, body, min(1., max(left,right)/3))

    def pose(self, dt, hands, speaking=False):
        for i, side in enumerate(("right", "left")):
            goal = (len(self.sequence) if side+"_towards" in hands else
                    14 if side+"_to_face" in hands else 0)
            if speaking:
                goal = min(goal, 10 if side+"_towards" in hands else 11)
            delta = goal-self.phase[i]
            # Faster below the crop, slow down on approach and on release.
            speed = 19 if self.phase[i] < 5 else 10
            speed = min(speed, 4+5*abs(delta))
            step = min(dt, .065)*speed
            self.phase[i] += max(-step, min(step, delta))
        return tuple(round(f*4)/4 for f in self.phase)
