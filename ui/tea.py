"""Reuse the bent-arm gesture cels, keeping the ceramic behind the fingers."""
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw

S = 3
TOP = 180


@lru_cache(maxsize=1)
def _cup():
    rim = 254
    image = Image.new("RGBA", (190*S, (320-TOP)*S))
    draw = ImageDraw.Draw(image)

    def pt(x, y):
        return round((95+x)*S), round((rim-TOP+y)*S)

    def curve(color, start, *segments, outline=None, width=.7, line=False):
        points = [pt(*start)]
        x, y = start
        for a,b,c,d,e,f in segments:
            for i in range(1, 13):
                t = i/12
                u = 1-t
                points.append(pt(u**3*x+3*u*u*t*a+3*u*t*t*c+t**3*e,
                                 u**3*y+3*u*u*t*b+3*u*t*t*d+t**3*f))
            x,y = e,f
        if not line:
            draw.polygon(points, fill=color)
        if outline or line:
            draw.line(points, fill=outline or color, width=round(width*S), joint="curve")

    def oval(color, x,y,w,r, edge=None):
        draw.ellipse([pt(x-w,y-r), pt(x+w,y+r)], color, edge, width=3)

    # Glazed ceramic, darker on the sides and beneath the rim.
    curve("#78b9be", (-33,0), (-31,29,-29,46,-18,47),
          (-9,49,9,49,18,47), (29,46,31,29,33,0), outline="#433950", width=1)
    curve("#b8e4de", (-30,2), (-28,30,-25,43,-17,44),
          (-4,47,10,46,16,43), (24,35,24,17,25,2))
    curve("#e4faf0", (-22,5), (-21,25,-20,31,-16,34),
          (-18,26,-18,15,-16,5))
    oval("#fff6e3",0,0,33,7,"#47374b")
    oval("#884534",0,1,30,4.7)
    oval("#ca7540",0,2,27,3.4)
    oval("#ffe0a6",-10,1,9,1)
    for x,y,r in [(0,26,8),(-9,18,2),(9,32,2.5)]:
        draw.polygon([pt(x,y-r),pt(x+r*.24,y-r*.22),pt(x+r*.8,y),
                      pt(x+r*.24,y+r*.22),pt(x,y+r),pt(x-r*.24,y+r*.22),
                      pt(x-r*.8,y),pt(x-r*.24,y-r*.22)], "#49758a")
    return image.resize((380,280), Image.Resampling.LANCZOS).crop((120,130,260,250))


@lru_cache(maxsize=1)
def _fallback():
    from config import ASSETS_DIR
    from ui.arms import ArmRig
    return ArmRig(ASSETS_DIR / "build-a-girl", Image.new("RGBA", (574,256)))


@lru_cache(maxsize=64)
def _limb(rig, index):
    # Keep the portrait's own sleeve. Otherwise the shifted cuff would
    # paint a second shoulder over the hair as the cup reaches the face.
    frame = np.asarray(rig.frames[index])
    r,g,b,a = frame.astype(np.int16).transpose(2,0,1)
    skin = (r-b > 24) & (g-b > 3) & (r > 110) & (a > 85)
    mask = cv2.dilate(skin.astype(np.uint8), np.ones((5,5), np.uint8))
    mask = cv2.GaussianBlur(mask.astype(np.float32), (5,5), .8)
    # Keep the cuff immediately above the exposed upper arm.
    y,x = np.ogrid[:320,:574]
    cuff = np.clip((y-172)/60,0,1)*np.clip((x-420)/27,0,1)
    mask = np.maximum(mask, cuff.astype(np.float32))
    return (frame*mask[...,None]).astype(np.uint8)


@lru_cache(maxsize=64)
def tea_layer(step, rig=None):
    if rig is None:
        rig = _fallback()
    # Double-resolution sprite coordinates, relative to the torso centre.
    y,x = np.indices((280,230), dtype=np.float32)
    y += 40
    rim = 188-2*step
    layer = Image.new("RGBA", (460,280))
    layer.alpha_composite(_cup(), (160,rim-58))
    for mirror in (False, True):
        # Stagger the wrists: one hand holds slightly lower on the bowl.
        phase = 36 + (8 if mirror else 9)*step/60
        index = int(phase)
        forearm = None
        for k, weight in ((index, 1-phase+index), (index+1, phase-index)):
            if not weight:
                continue
            # Register the index knuckle at each key pose, then taper the
            # offset towards the cuff and the elbow at the bottom edge.
            top = np.interp(k, [36,38,40,42,44,46,48], [225,201,177,163,150,144,137])
            finger = np.interp(k, [36,38,40,42,44,46,48], [4,6,6,10,13,29,46])
            anchor = rim + (24 if mirror else 14)
            follow = np.clip((320-y)/max(1,320-anchor-58),0,1)*np.clip((188-x)/70,0,1)
            u = x+285+np.float32(finger-(15 if mirror else 20))*follow
            u += 14*np.clip((x-126)/53,0,1)
            v = y+np.float32(top-anchor)*follow
            sample = cv2.remap(_limb(rig,k), u, v, cv2.INTER_LINEAR)
            forearm = sample if forearm is None else cv2.addWeighted(forearm,1-weight,sample,weight,0)
        # ArmRig stores premultiplied colours.
        limb = Image.fromarray(forearm, "RGBa").convert("RGBA")
        if mirror:
            limb = limb.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        layer.alpha_composite(limb, (0 if mirror else 230,0))
    return layer.resize((230,140), Image.Resampling.LANCZOS)
