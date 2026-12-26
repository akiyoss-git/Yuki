"""Регистрация отдельных рисунков Юки в системе координат рига 574×640."""
import cv2
import numpy as np
from PIL import Image

from ui.mesh import H, W, ramp


def read(path, name):
    with Image.open(path / (name+".png")) as im:
        return np.array(im.convert("RGBA"))


def sample(src, u, v):
    return cv2.remap(src, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR)


def eyes(path):
    sheet = read(path, "studio_eyes")
    atlas = {}
    specs = [("neutral", 139, 45), ("happy", 136, 38),
             ("annoyed", 145, 30), ("angry", 139, 36),
             ("sleepy", 151, 24), ("surprised", 123, 51),
             ("blink", 153, 17), ("smile", 130, 19)]
    for i, (name, _, height) in enumerate(specs):
        top = (i//2)*256
        strip = Image.new("RGBA", (180,62))
        for eye in (0,1):
            left = (2*(i%2)+eye)*384
            tile = sheet[top:top+256,left:left+384]
            y, x = np.where(tile[:,:,3]>145)
            bounds = (max(0,x.min()-5), max(0,y.min()-4), min(384,x.max()+6), min(256,y.max()+5))
            part = Image.fromarray(tile).crop(bounds).resize((60,height), Image.Resampling.LANCZOS)
            strip.alpha_composite(part, (15+90*eye, 31-height//2+(3 if i in (4,6,7) else 0)))
        atlas[name] = strip, 283
    atlas["deadpan"] = atlas["annoyed"]
    return atlas



# Один масштаб для всей фигуры. В координатах UV на лицо приходится
# область (190,240)-(380,406). Переносица по центру в точке x=285.
SCALE = 509/1322


class Portrait:
    def __init__(self, path, mesh):
        art = read(path, "yuki_reference")
        size = (round(art.shape[1]*SCALE),509)
        self.left = 285-round(598*SCALE)
        reduced = cv2.resize(art, size, interpolation=cv2.INTER_AREA)
        canvas = np.zeros((640,W,4), np.uint8)
        canvas[131:,self.left:self.left+size[0]] = reduced
        y,x = np.indices((640,W),dtype=np.float32)
        u,v = (x-self.left)/SCALE, (y-131)/SCALE
        jaw = np.interp(u, [408,432,475,515,562,598,641,684,726,765,787],
                         [544,608,662,693,725,742,723,694,662,618,550])
        collar = np.interp(abs(u-595), [0,78,114,200,290,380],
                          [767,767,774,821,846,878])
        neck = abs(u-596)<81
        body = (v>=collar) | (neck & (v>jaw))
        torso = canvas.copy()
        torso[~body] = 0
        # Продолжение шеи за подбородком не меняет видимый силуэт анфаса.
        inside = neck & (v<=jaw) & (v>650)
        torso[inside] = canvas[420,x[inside].astype(int)]
        self.torso = Image.fromarray(torso[384:])
        head = canvas[:H].copy()
        head[body[:H]]=0
        y,x,u,v = y[:H],x[:H],u[:H],v[:H]
        behind = (v>jaw[:H]) & (v>617) & (abs(u-598)<246)
        back = head.copy()
        back[cv2.dilate(behind.astype(np.uint8), np.ones((5,5),np.uint8))==0] = 0
        head[behind] = 0
        self.nape = Image.fromarray(back)
        self.base = Image.fromarray(head)
        # Координаты зрачков, переносицы, губ, подбородка и оси каре
        # в ячейках двух листов. Нулевой кадр — предоставленный оригинал.
        self.cels = {0: self.base}
        self.backs = {0: self.nape}
        self.offset = {0: np.zeros_like(mesh.skull)}
        landmarks = {
            1: [(177,296,237,237,237,224), (192,306,250,249,248,225),
                (205,316,262,260,259,225), (214,325,275,269,266,225),
                (224,332,286,280,277,224), (242,346,304,297,291,223),
                (256,355,319,310,302,223), (272,364,333,323,314,221)],
           -1: [(166,286,226,228,228,226), (165,285,223,225,225,225),
                (160,278,215,220,220,227), (155,267,202,210,212,227),
                (145,259,188,201,204,226), (136,241,172,188,194,225),
                (125,224,153,172,180,224), (109,201,132,152,162,225)]
        }
        from ui.mesh import X,Y
        for sign, marks in landmarks.items():
            atlas = read(path,"right_cels" if sign==1 else "left_cels")
            for i,(l,r,bridge,lip,chin,axis) in enumerate(marks):
                key = (i+1)*sign
                x0,y0 = i%4*443, i//4*443
                cell = atlas[y0:y0+443,x0:x0+443].copy()
                cell[:,:,3] = 255*ramp((cell[:,:,3].astype(float)-114)/105)
                # Ограничиваем сдвиг основания головы, сохраняя ширину рисунка.
                center = axis + (chin-axis)*.34
                shift = np.interp(x, [0,145,194,242,285,328,376,425,574],
                                  [0,0,(l-60-center)*.72+91,(l-center)*.72+43,
                                   (bridge-center)*.72,(r-center)*.72-43,
                                   (r+58-center)*.72-91,0,0])
                # На уровне губ ось лица проходит ближе к центру черепа.
                lower = ((lip-center)*.72 + (chin-lip)*.72*ramp((y-378)/38))
                shift = shift*(1-ramp((y-335)/41)*ramp((96-abs(x-285))/58)) + lower*(
                    ramp((y-335)/41)*ramp((96-abs(x-285))/58))
                shift *= ramp((y-125)/147)*ramp((440-y)/18)
                cy = (258 if sign==1 else 255) + (1 if i>=4 else 0)
                coords = np.interp(y,[0,131,316,379,416,440],
                                   [-175,10,cy,cy+86,cy+141,cy+175])
                cel = sample(cell,(x-285+shift)/.72+center,coords)
                # Отделяем волосы позади шеи, чтобы они не перекрывали её.
                purple = cel[:,:,2].astype(float) > cel[:,:,1]+1.
                rear = (y>374)&purple
                back = cel.copy()
                back[cv2.dilate(rear.astype(np.uint8), np.ones((5,5),np.uint8))==0] = 0
                self.backs[key] = Image.fromarray(back)
                cel[rear,3] = 0
                self.cels[key] = Image.fromarray(cel)
                self.offset[key] = sample(shift.astype(np.float32),X,Y)
        mesh.offsets = self.offset

        x,y = np.indices((166,190),dtype=np.float32)[::-1]
        self.x, self.y = x,y
        dx = abs(x-95)
        # Верхний ободок линз проходит поверх радужек.
        line = np.interp(dx,[0,9,16,25,39,50,62,70,78],
                        [86,86,80,76,72,71,72,74,78])
        self.rim = (np.abs(y-line)<2.05) & (dx<78)
        self.iris = ramp((25-abs(dx-43))/11)*ramp((y-59)/10)*ramp((94-y)/8)
        self.iris[self.rim]=0
        self.iris = self.iris.astype(np.float32)
        self.eye_area = ramp((1.18-((dx-44)/30)**2-((y-73)/24)**2)*5)
        self.eye_area[self.rim]=0
        self.brow_area = ramp((1-((dx-45)/27)**2-((y-36)/10)**2)*4)
        self.lips = (dx<11)&(abs(y-139)<4)
        plate = read(path, "skin_light")
        self.skin = sample(plate,611+(x-95)*4.65, 855+(y-111)*4.7)
        self.skin[:,:,3] = 255
        self.shadow = ((ramp((dx-29)/42)*ramp((78-dx)/9)*ramp((y-42)/35)
                        *ramp((147-y)/28))*78).astype(np.float32)

    def compose(self, features, pose, eye, brow, mouth, speaking, wink=False):
        # В покое исходный рисунок проходит без перерисовки черт лица.
        x,y = self.x,self.y
        from ui.mesh import pair
        a,b,f = pair(pose.turn)
        pixels = np.asarray(Image.blend(self.cels[a].crop((190,240,380,406)),
                                        self.cels[b].crop((190,240,380,406)), f)).copy()
        # Маска кожи оставляет чёлку перед бровями даже при подмигивании.
        bangs = (y<56) & (pixels[:,:,2].astype(float) > pixels[:,:,1]+5.)
        pixels = cv2.remap(pixels,x-self.iris*np.float32(1.7*pose.gaze-.65*pose.turn),
                           y-self.iris*np.float32(1.8*pose.gaze_y),cv2.INTER_LINEAR)
        # Внешняя часть головы принадлежит рисунку целиком.
        pixels[:,:,3] = 0
        pixels[:,:,3] = (self.iris*255).astype(np.uint8)
        def cover(weights):
            region = weights>0
            pixels[region,:3] = self.skin[region,:3]
            pixels[region,3] = (weights[region]*255).astype(np.uint8)
        overlay = np.asarray(features).copy()
        if eye == "neutral" and pose.lids < .04:
            if wink:
                overlay[46:110,:95]=0
                cover(self.eye_area*(x>95))
            else:
                overlay[46:110]=0
        else:
            cover(self.eye_area)
        if brow == "neutral" and abs(pose.brow)<1.:
            overlay[:46]=0
        else:
            cover(self.brow_area)
        if mouth == "neutral" and (not speaking or (pose.jaw < .055 and pose.viseme != 21)):
            overlay[110:]=0
        else:
            pixels[self.lips] = self.skin[self.lips]
        overlay[self.rim | bangs]=0
        pixels[bangs,3] = 0
        layer = Image.fromarray(pixels)
        layer.alpha_composite(Image.fromarray(overlay))
        turn = float(pose.turn)
        if abs(turn)>.01:
            shade = Image.new("RGBA",layer.size,(159,69,76,0))
            shade.putalpha(Image.fromarray((self.shadow*abs(turn)*ramp((x-95)*turn/28)).astype(np.uint8)))
            layer.alpha_composite(shade)
        return layer
