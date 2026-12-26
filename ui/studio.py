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
                # Keep the outer locks on the same layer as the front view.
                rear = behind & purple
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
        # Координаты в UV головы. Для каждого поворота запоминаем реальный
        # центр радужки, а не центр прямоугольника, содержащего глаз.
        self.patches = {}
        self.bangs = {}
        self.centers = {}
        for key, cel in self.cels.items():
            patch = np.asarray(cel.crop((190,240,380,406)))
            self.patches[key] = patch
            red,green,blue = patch[:,:,:3].astype(np.float32).transpose(2,0,1)
            self.bangs[key] = ramp((blue-green-5)/10)*ramp((61-y)/10)*ramp((green-50)/64)
            iris = np.maximum(0,red-green-48)*((blue-green)>20)*(y>71)*(y<92)
            self.centers[key] = np.array([
                (x*weights).sum()/max(1.,weights.sum()) if weights.sum()>0 else center
                for center in (52,138) for weights in [iris*(abs(x-center)<20)]])
        self.lips = (dx<12)&(abs(y-139)<5)
        plate = read(path, "skin_light")
        self.skin = sample(plate,611+(x-95)*4.65, 855+(y-111)*4.7)
        self.skin[:,:,3] = 255
        self.shadow = ((ramp((dx-29)/42)*ramp((78-dx)/9)*ramp((y-42)/35)
                        *ramp((147-y)/28))*78).astype(np.float32)

    def compose(self, features, pose, eye, brow, mouth, speaking, emotion):
        from ui.mesh import pair
        a,b,f = pair(pose.turn)
        x,y = self.x,self.y
        pixels = cv2.addWeighted(self.patches[a],1-f,self.patches[b],f,0)
        centers = self.centers[a]*(1-f)+self.centers[b]*f
        side = np.where(x<95,-1.,1.).astype(np.float32)
        cx = np.where(x<95,centers[0],centers[1]).astype(np.float32)
        u = x-cx
        outer = side*u
        # Оправа остаётся перед глазами. Внешняя линза уходит к виску.
        rim = 70.5 + .008*(u-3*side)**2
        bangs = (1-f)*self.bangs[a]+f*self.bangs[b]
        lens = ramp((34-abs(u))/9)*ramp((y-43-.009*u*u)/10)*ramp((99-y)/8)
        lens *= 1-bangs
        iris = ramp((21-abs(u))/8)*ramp((y-59)/10)*ramp((94-y)/8)
        blink = max(pose.lids, float(eye=="blink"))
        lids = np.full_like(x,blink)
        if emotion=="wink":
            lids[:,95:] = 1.
        # Небольшая мимика меняет раскрытие век и наклон бровей без
        # замены рисунка радужки, ресниц или линз.
        squeeze = {"happy":.14, "angry":.18, "annoyed":.25, "deadpan":.25,
                   "sleepy":.42, "surprised":-.12}.get(eye,0.)
        smile = pose.smile if emotion == "neutral" and not speaking else 0.
        squeeze += .085*smile
        closure = squeeze + (1-squeeze)*lids
        arch = {"angry":-.16, "annoyed":-.1, "surprised":.0}.get(brow,0.)
        lift = {"surprised":-5., "happy":-2., "angry":3.}.get(brow,0.)
        if emotion in ("sad","nervous","crying","scared"):
            arch = .16
        brows = ramp((19-abs(y-34))/11)*ramp((32-abs(u))/13)
        px = x-iris*np.float32(1.35*(pose.gaze+pose.glance)-.55*pose.turn)
        py = y-iris*np.float32(1.5*(pose.gaze_y+pose.glance_y))
        py -= brows*(lift+arch*outer+1.5*pose.brow)
        scale = np.maximum(.09,1-closure)
        sy = 81 + (py-81)/scale
        py += lens*(np.clip(sy,44,98)-py)
        result = sample(pixels,px,py)
        cover = np.clip((closure-.15)*2,0,1)*lens*ramp((abs(sy-74)-17)/6)
        cover = np.maximum(cover,ramp((lids-.72)/.18)*lens)
        result = result.astype(np.float32)
        result += (self.skin-result)*cover[:,:,None]
        # Контур закрытого века и верхняя дужка линзы.
        curve = 81 + (.010 if emotion in ("happy","laughing","pleased") else -.009)*u*u
        lash = ramp((lids-.68)/.2)*ramp((24-abs(u))/6)*ramp((2.3-abs(y-curve))/1.3)
        result[:,:,:3] += (np.array([53,22,44])-result[:,:,:3])*lash[:,:,None]
        movement = np.maximum(np.clip(abs(closure)*3,0,1),iris*.6)
        original = ramp((2.3-abs(y-rim))/1.4)*ramp((140-pixels[:,:,1].astype(float))/60)
        result += (pixels-result)*(original*lens)[:,:,None]
        frame = ramp((1.65-abs(y-rim))/1.15)*lens*movement*(1-original)
        result[:,:,:3] += (np.array([66,31,53])-result[:,:,:3])*frame[:,:,None]
        result[:,:,3] = 255*np.maximum(lens,brows*(1-bangs))
        overlay = np.asarray(features).copy()
        if mouth=="neutral" and (not speaking or (pose.jaw < .055 and pose.viseme != 21)):
            overlay[110:]=0
            if smile > .01:
                # Lift the corners of the native mouth in the same UV space.
                mx, my = x[126:151,75:116], y[126:151,75:116]
                corners = np.minimum(((mx-95)/9)**2, 1.)
                bend = smile*(2.9*corners-.55)
                lips = sample(pixels, 95+(mx-95)/(1+.22*smile), my+bend)
                lips[:,:,3] = 255*ramp((19-abs(mx-95))/6)*ramp((12-abs(my-138))/5)
                result[126:151,75:116] = lips
        else:
            result[self.lips] = self.skin[self.lips]
        layer = Image.fromarray(result.astype(np.uint8))
        layer.alpha_composite(Image.fromarray(overlay))
        turn = float(pose.turn)
        if abs(turn)>.01:
            shade = Image.new("RGBA",layer.size,(159,69,76,0))
            shade.putalpha(Image.fromarray((self.shadow*abs(turn)*ramp((x-95)*turn/28)).astype(np.uint8)))
            layer.alpha_composite(shade)
        return layer
