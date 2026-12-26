"""Рука поворачивается в плече, локтевая точка общая для рукава и предплечья."""
import cv2
import numpy as np
from PIL import Image, ImageDraw


def load_gestures(path):
    # В каждом атласе две строки по четыре фазы. Регистрируем локоть по
    # середине предплечья, чтобы не было скачков при смене рисунка кисти.
    layers = {}
    for kind, asset in (("towards", "open"), ("to_face", "cheek")):
        with Image.open(path / f"gesture_{asset}.png") as atlas:
            # Палитра кистей в свете и в тени совпадает с исходной кожей.
            rgba = np.array(atlas.convert("RGBA"))
            rgb = rgba[:,:,:3].astype(np.float32)
            light = np.clip((rgb[:,:,1:2]-145)/80, 0, 1)
            rgba[:,:,:3] = np.clip(rgb+light*(4,-12,-6), 0, 255)
            atlas = Image.fromarray(rgba)
            width, height = atlas.width//4, atlas.height//2
            for i in range(8):
                x, y = (i%4)*width, (i//4)*height
                cell = atlas.crop((x,y,x+width,y+height)).convert("RGBA")
                alpha = np.asarray(cell)[:,:,3]
                end = np.where(alpha > 185)[0].max()
                center = round(np.where(alpha[end-15] > 185)[0].mean())
                cell = cell.crop((center-165,end-420,center+165,end-4))
                for side in ("left", "right"):
                    if side == "right":
                        cell = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    key = f"{side}_{kind}_{i}"
                    layers[key+"_palm"] = cell.crop((0,0,330,218))
                    layers[key+"_forearm"] = cell.crop((0,216,330,416))
    return layers


def split_sleeves(torso):
    layers = {}
    # Граница ткани вдоль бокового шва в локальных координатах корпуса.
    seam = [(148,79),(156,101),(165,134),(169,150),(163,176),
            (160,191),(161,219),(171,256)]
    for side, sign in (("right",-1), ("left",1)):
        mask = Image.new("L", torso.size)
        outline = [(0,79),*seam,(0,256)]
        if sign == 1:
            outline = [(565-x,y) for x,y in outline]
        ImageDraw.Draw(mask).polygon(outline, fill=255)
        layer = Image.new("RGBA", (574,680))
        layer.paste(torso, (0,384), mask)
        # Удлиняем верхнюю часть руки до центра локтя под краем кадра.
        layer.paste(layer.crop((0,638,574,639)).resize((574,35)), (0,639))
        torso.paste((0,0,0,0), mask=mask)
        # Ткань под проймой не видна в исходной позе.
        # Продолжаем цвет каждого ряда, включая обе полосы на манжете.
        rows = np.arange(79,256)
        xs, ys = zip(*seam)
        edge = np.rint(np.interp(rows, ys, xs)).astype(int)
        if sign == 1:
            edge = 565-edge
        pixels = np.array(layer)
        colors = pixels[384+rows, edge+sign*5].copy()
        for inset in range(20):
            active = rows >= 79+inset*4
            pixels[384+rows[active], edge[active]-sign*inset] = colors[active]
        layers[side+"_sleeve"] = Image.fromarray(pixels)
    return layers


class ArmRig:
    def __init__(self):
        self.active = {}
        self.lift = {"right": 0., "left": 0.}
        self.swing = self.turn = 0.

    def pose(self, dt, hands, p, torso):
        sleeves, forearms = [], []
        self.swing += (p.gesture-self.swing)*(1-np.exp(-12*dt))
        self.turn += (p.turn-self.turn)*(1-np.exp(-8*dt))
        for side, sign in (("right",-1), ("left",1)):
            goal = next((h for h in hands if h in (side+"_towards", side+"_to_face")), None)
            current = self.active.get(side)
            if not current:
                current = self.active[side] = goal
            up = current is not None and current == goal
            fraction = np.clip(self.lift[side] + min(dt,.055)*(1.72 if up else -1.6), 0., 1.)
            self.lift[side] = fraction
            w = fraction*fraction*(3-2*fraction)
            close = current == side+"_to_face"
            swing = self.swing*(.28 if close else 1.)
            shoulder = (282.5+sign*129.5, 463.)
            upper = cv2.getRotationMatrix2D(shoulder, sign*w*(2+1.6*swing), 1.)
            body = np.eye(3)
            body[:2] = torso
            body[:2,2] += [0,384]-body[:2,1]*384
            upper = (body @ np.vstack([upper,[0,0,1]]))[:2]
            sleeves.append((side+"_sleeve", upper))
            if not w:
                self.active[side] = None
                continue
            elbow = upper @ np.array([282.5+sign*118, 654.-(9*w if close else 0.), 1.])
            # Поднимаем кисть по дуге снаружи, сохраняя центр локтя.
            # Локоть остаётся под манжетой. Во время сгиба видимая длина
            # предплечья увеличивается, пальцы раскрываются по кадрам атласа.
            phase = max(0, min(7, int((fraction-.20)*10)))
            key = f"{current}_{phase}"
            angle = -sign*((1-w)*23 + swing*8 + p.accent*2 - 9)
            if close:
                angle -= self.turn*5
            scale = .536 if close else .495
            # Предплечье сначала направлено вниз, затем вперёд и вверх.
            # Сокращение в проекции не сжимает пальцы.
            # В середине движения запястье описывает дугу наружу.
            # Одно сглаживание времени, без ускорения при пересечении края окна.
            bend = 1.65*w-.65
            arc = sign*(24 if close else 30)*4*w*(1-w)
            forearm = cv2.getRotationMatrix2D((0.,0.), angle, scale)
            forearm[:,0] *= 1.12
            forearm[:,1] *= bend*(1.32 if close else 1.07)
            forearm[0,1] -= arc/204
            forearm[:,2] = elbow - forearm[:,:2] @ (165.,204.)
            wrist = forearm @ (165.,0.,1.)
            if wrist[1] < 646:
                forearms.append((key+"_forearm", forearm))
            palm = cv2.getRotationMatrix2D((0.,0.), angle-sign*(1-w)*24, scale)
            palm[:,0] *= 1.08
            palm[:,2] = wrist - palm[:,:2] @ (165.,216.)
            forearms.append((key+"_palm", palm))
        return sleeves, forearms
