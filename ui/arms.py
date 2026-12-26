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
        sheets = {}
        for name, i in self.sequence:
            if name not in sheets:
                with Image.open(path / f"pose_{name}.png") as sheet:
                    sheets[name] = np.asarray(sheet.convert("RGBA"))
            x, y = i%3*418, i//3*418
            cell = sheets[name][y:y+418, x:x+418]
            self.cels.append(self.register(cell))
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
                                              [0,1.51,246-287*1.51]]), self.rest.size)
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
        return Image.fromarray(image)

    @staticmethod
    def foreground(body):
        # Same cel, same transform. Only fingers above the shoulder can
        # occlude the moving hair. Keep the neck behind the head.
        top = body.crop((0,0,574,140))
        top.paste((0,0,0,0), (219,0,351,140))
        return top

    def _frame(self, right, left):
        if not (left or right):
            return self.rest
        body = self.cels[left or right].copy()
        if right and left:
            half = self.cels[right].crop((285,0,570,320))
            body.paste(half.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (0,0))
        elif right:
            body = body.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            body = body.crop((4,0,578,320))
        return Image.blend(self.rest, body, min(1., max(left,right)/3))

    def pose(self, dt, hands):
        for i, side in enumerate(("right", "left")):
            goal = (len(self.sequence) if side+"_towards" in hands else
                    14 if side+"_to_face" in hands else 0)
            step = min(dt, .065)*26
            self.phase[i] += max(-step, min(step, goal-self.phase[i]))
        return tuple(round(f) for f in self.phase)
