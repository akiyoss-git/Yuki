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


def build_clip(path, name):
    drawings = list(_drawings(path, name))
    if name == "stretch":
        # Extra drawings for the outward swing of both elbows.
        bridge = list(_drawings(path, "bridge"))
        drawings[4:6] = [bridge[i] for i in (4, 5, 6, 7, 9, 12)]
    grid = np.indices(SIZE[::-1], dtype=np.float32)[::-1].transpose(1,2,0)
    tracker = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    tracker.setFinestScale(1)
    frames = [_image(drawings[0])]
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
            frames.append(_image(cv2.addWeighted(left, 1-f, right, f, 0)))
        frames.append(_image(b))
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
