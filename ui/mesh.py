"""Сетка обратных текстурных координат Юки. Пиксели отсчитываются от края."""
import logging
from math import ceil

import cv2
import numpy as np
from PIL import Image

SIZE = (574, 440)
W, H = SIZE
# 41 × 40 ячеек. Узлы лежат на границах пикселей с шагом 14 × 11.
X, Y = np.meshgrid(np.linspace(0, W, 42, dtype=np.float32),
                   np.linspace(0, H, 41, dtype=np.float32))
GRID = np.stack((X, Y), axis=-1)


def ramp(v):
    v = np.clip(v, 0, 1)
    return v*v*(3-2*v)


def pair(turn):
    # Неравномерный шаг рисунков приводим к равномерному ходу головы.
    t = float(np.clip((abs(turn)-.055)/.945,0,1))
    steps = (0.,.11,.22,.33,.45,.57,.72,.86,1.) if turn>0 else (
             0.,.035,.085,.16,.29,.45,.64,.81,1.)
    i = min(7, max(0, int(np.searchsorted(steps,t))-1))
    sign = -1 if turn<0 else 1
    return sign*i, sign*(i+1), (t-steps[i])/(steps[i+1]-steps[i])


class Locks:
    """Три затухающих маятника. Короткий шаг сохраняет устойчивость при потере кадров."""
    def __init__(self):
        self.x = np.zeros(3)
        self.v = np.zeros(3)
        self.omega = np.array([14., 17., 21.])

    def step(self, dt, drive):
        n = max(1, ceil(dt*120))
        h = dt/n
        for _ in range(n):
            self.v += h*(self.omega**2*(drive-self.x) - 1.28*self.omega*self.v)
            self.x += h*self.v
        return tuple(np.clip(self.x-drive, -8., 8.))


class HeadMesh:
    def __init__(self):
        # Сечение головы в координатах исходного рисунка. Ось Y проходит
        # между ушами. Положительная Z направлена от затылка к зрителю.
        radius = abs(X-285)
        self.nod = ramp((Y-130)/100)*ramp((170-radius)/60)*ramp((425-Y)/65)
        crown = ramp((Y-135)/110)
        self.skull = np.interp(radius, [0, 30, 60, 82, 100, 126],
                               [78, 76, 70, 40, 10, -16])*crown
        # Нос выступает над щекой, нижняя челюсть уходит назад.
        self.skull += 14*np.exp(-((X-285)/19)**2-((Y-346)/17)**2)
        self.skull -= 9*ramp((Y-367)/40)*ramp((84-radius)/56)
        self.fringe = np.interp(radius, [0, 30, 65, 92, 110],
                                [96, 93, 79, 48, 23])*crown
        self.weight = ramp((Y-106)/60)*ramp((440-Y)/18)*ramp((260-radius)/85)
        self.tips = ramp((Y-221)/202)
        self.right = ramp((X-242)/84)
        self.chin = ramp((Y-381)/30)*ramp((430-Y)/16)*ramp((55-abs(X-285))/37)
        self.gpu = None

    def camera(self, depth, angle):
        # Исходные текстуры уже нарисованы в перспективе анфаса.
        # Деление на исходный масштаб сохраняет их при нулевом угле.
        x = X-285
        z = depth*np.cos(angle)-x*np.sin(angle)
        ratio = (620.-depth)/(620.-z)
        px = (x*np.cos(angle)+depth*np.sin(angle))*ratio
        py = (Y-318)*(ratio-1)*ramp((Y-136)/115)
        return X+(px-x)*self.weight, Y+py*self.weight

    def project(self, depth, angle):
        dest, vertical = self.camera(depth, angle)
        # Для обратной выборки текстуры обращаем монотонные сечения по X.
        uv = GRID.copy()
        for row, projected in enumerate(dest):
            uv[row,:,0] = np.interp(X[row], projected, X[row])
            uv[row,:,1] -= np.interp(X[row], projected, vertical[row]-Y[row])
        return uv

    def coordinates(self, p):
        angle = np.deg2rad(22*max(-1., min(1., p.turn)))
        if hasattr(self, "offsets"):
            a,b,f = pair(p.turn)
            dest = X + (1-f)*self.offsets[a] + f*self.offsets[b]
            skin = GRID.copy()
            for row, projected in enumerate(dest):
                skin[row,:,0] = np.interp(X[row], projected, X[row])
            left,right,bangs = p.locks
            side = ramp((abs(X-285)-72)/40)
            swing = self.tips*side*(left+(right-left)*self.right)
            skin[:,:,0] -= swing
            # Tips rise on the trailing side of a turn. Keep the roots fixed.
            skin[:,:,1] -= .26*swing*(2*self.right-1)
            skin[:,:,0] -= .34*bangs*ramp((Y-157)/100)*ramp((302-Y)/40)
        else:
            skin = self.project(self.skull, angle)
        skin[:,:,1] -= 5*p.pitch*self.nod + 2.4*p.jaw*self.chin
        hair = self.project(self.fringe, angle)
        left, right, bangs = p.locks
        hair[:,:,0] -= .48*bangs*self.nod
        hair[:,:,0] -= self.tips*(left + (right-left)*self.right)
        hair[:,:,1] -= .32*self.tips*(right-left) + 2*p.pitch*self.nod
        return skin, hair

    def register_view(self, image, sign):
        # Привязываем новый рисунок к UV анфаса один раз при загрузке.
        # Опорные точки рисунка 1254×1254 — макушка, кончик подбородка и виски.
        angle = np.deg2rad(22*sign)
        yy, xx = np.indices((H, W), dtype=np.float32)
        src = np.asarray(image)
        layers = []
        for depth in (self.skull, self.fringe):
            tx, ty = self.camera(depth, angle)
            delta = tx-X
            shift = cv2.remap(delta.astype(np.float32), xx/14, yy/11, cv2.INTER_LINEAR)
            u = 610 + (sign*(xx-285+shift)+8)/(.267 - .024*ramp((285-yy)/90))
            sy = cv2.remap((ty-Y).astype(np.float32), xx/14, yy/11, cv2.INTER_LINEAR)
            v = 116 + (yy+sy-136)/.28
            layers.append(cv2.remap(src, u, v, cv2.INTER_LINEAR))
        base, fringe = layers
        # Маска волос закрывает глаза и оправу только там, где проходит чёлка.
        def hair_mask(layer):
            r, g, b = [v.astype(np.float32) for v in cv2.split(layer)[:3]]
            return ramp((20-(r-b))/13)*ramp((yy-160)/35)*ramp((370-yy)/32)
        fringe[:,:,3] = np.rint(fringe[:,:,3]*hair_mask(fringe)).astype(np.uint8)
        # За движущимися прядями продолжается кожа. Затылок остаётся за шеей.
        inside = (abs(xx-285)<79) & (yy>221) & (yy<345) & (hair_mask(base)>.5)
        base[inside] = (253,241,220,255)
        base[(yy>381) & (abs(xx-285)<68) & (base[:,:,0]<180) & (yy>420-abs(xx-285)*.58),3] = 0
        return Image.fromarray(base), Image.fromarray(fringe)

    def enable_gl(self):
        try:
            self.gpu = GLMesh()
        except Exception:
            logging.getLogger(__name__).warning("OpenGL недоступен, сетка на CPU", exc_info=True)

    def close(self):
        if self.gpu is not None:
            self.gpu.close()
            self.gpu = None

    def render(self, skin, hair, pose):
        a, b = self.coordinates(pose)
        def sample(image, uv):
            # Соседние контрольные точки интерполируются билинейно.
            dense = cv2.resize(uv, (42*14, 41*11), interpolation=cv2.INTER_LINEAR)
            # Шаг по Y нечётный, корректируем полпикселя в координатах источника.
            mapping = dense[5:5+H, 7:7+W] - (.5, 0.)
            return Image.fromarray(cv2.remap(np.asarray(image), mapping.astype(np.float32),
                                             None, cv2.INTER_LINEAR))
        if hair is None:
            return sample(skin, a)
        return Image.alpha_composite(sample(skin, a), sample(hair, b))


class GLMesh:
    """Слои остаются на GPU. Обновляются только лицо, матрицы и две сетки."""
    def __init__(self):
        import moderngl
        self.ctx = c = moderngl.create_standalone_context(require=330)
        self.program = prog = c.program(vertex_shader="""
            #version 330
            in vec2 pos;
            in vec2 face;
            in vec2 locks;
            uniform vec3 rowX;
            uniform vec3 rowY;
            out vec2 uv;
            out vec2 strands;
            void main() {
                vec3 pt = vec3(pos, 1.0);
                vec2 pixel = vec2(dot(pt,rowX),dot(pt,rowY));
                gl_Position = vec4(pixel/vec2(287,320)-1.0,0.0,1.0);
                uv = face;
                strands = locks;
            }
        """, fragment_shader="""
            #version 330
            uniform sampler2D base;
            uniform sampler2D hair;
            uniform sampler2D expression;
            uniform sampler2D blush;
            uniform sampler2D sideBase;
            uniform sampler2D sideHair;
            uniform float turnMix;
            uniform float warmth;
            uniform bool head;
            uniform bool back;
            in vec2 uv;
            in vec2 strands;
            out vec4 color;
            vec4 over(vec4 bg, vec4 fg) {
                return vec4(fg.rgb*fg.a,fg.a)+bg*(1.0-fg.a);
            }
            void main() {
                color = over(vec4(0),texture(base,uv));
                if (head || back) color = mix(color,over(vec4(0),texture(sideBase,uv)),turnMix);
                if (head) {
                    vec2 local = (uv*vec2(574,440)-vec2(190,240))/vec2(190,166);
                    if (all(greaterThanEqual(local,vec2(0))) && all(lessThan(local,vec2(1))))
                        color = over(color,texture(expression,local));
                    vec4 tint = texture(blush,uv);
                    tint.a *= warmth;
                    color = over(color,tint);
                    color = mix(over(color,texture(hair,strands)),
                                over(color,texture(sideHair,strands)),turnMix);
                }
            }
        """)
        for i, key in enumerate(('base','hair','expression','blush','sideBase','sideHair')):
            prog[key].value = i
        self.layers = {}
        self.canvas = c.texture((574,640), 4)
        self.fb = c.framebuffer([self.canvas])
        self.output = c.simple_framebuffer((287,320), components=4)
        self.resolve = c.program(vertex_shader="""
            #version 330
            out vec2 uv;
            void main() {
                uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
                gl_Position = vec4(uv*2.0-1.0,0.0,1.0);
            }
        """, fragment_shader="""
            #version 330
            in vec2 uv;
            uniform sampler2D scene;
            out vec4 color;
            void main() {
                vec4 s = texture(scene,uv);
                color = s.a > 0.451 ? vec4(s.rgb/s.a,1.0) : vec4(0.0);
            }
        """)
        self.final = c.vertex_array(self.resolve, [])
        self.vertices = np.empty((*X.shape, 6), np.float32)
        self.vertices[:,:,:2] = GRID / SIZE
        self.buf = c.buffer(reserve=self.vertices.nbytes, dynamic=True)
        idx = np.arange(X.size, dtype=np.int32).reshape(X.shape)[:-1,:-1,None]
        triangles = idx + np.array([0,1,42,42,1,43], np.int32)
        self.indices = c.buffer(triangles.tobytes())
        layout = '2f 2f 2f', 'pos', 'face', 'locks'
        self.vao = c.vertex_array(prog, [(self.buf, *layout)], self.indices)
        corners = np.array([[0,0],[1,0],[0,1],[1,1]], np.float32)
        self.quad = c.buffer(np.tile(corners, (1,3)).tobytes())
        self.flat = c.vertex_array(prog, [(self.quad, *layout)])

    def bind(self, key, image, unit):
        if key not in self.layers:
            tex = self.ctx.texture(image.size, 4, image.tobytes())
            tex.repeat_x = tex.repeat_y = False
            self.layers[key] = tex
        elif key == "expression":
            self.layers[key].write(image.tobytes())
        self.layers[key].use(unit)

    def place(self, image, matrix, top=0):
        w, h = image.size
        x, y = matrix
        self.program['rowX'].value = (x[0]*w, x[1]*h, x[2])
        self.program['rowY'].value = (y[0]*w, y[1]*h, y[2]+top)

    def draw(self, rig, pose, face, tint, torso, key, body):
        import moderngl as gl
        a, b = rig.mesh.coordinates(pose)
        c = self.ctx
        with c:
            self.fb.use()
            self.fb.clear()
            c.enable(gl.BLEND)
            c.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
            self.program['head'].value = False
            self.vertices[:,:,2:4] = a / SIZE
            self.vertices[:,:,4:6] = b / SIZE
            self.buf.write(self.vertices.tobytes())
            first,second,amount = pair(pose.turn)
            self.program['turnMix'].value = amount
            self.program['back'].value = True
            self.bind(('back',first),rig.portrait.backs[first],0)
            self.bind(('back',second),rig.portrait.backs[second],4)
            self.place(rig.nape, pose.matrix())
            self.vao.render()
            self.program['back'].value = False
            changed = getattr(self, 'body_key', None) != key
            if changed and 'torso' in self.layers:
                self.layers['torso'].write(body.tobytes())
            self.body_key = key
            self.bind('torso', body, 0)
            self.place(body, torso, 320)
            self.flat.render(gl.TRIANGLE_STRIP)
            self.program['head'].value = True
            self.program['warmth'].value = rig.flush
            self.bind(('cel',first),rig.portrait.cels[first],0)
            self.program['turnMix'].value = amount
            self.bind(('cel',second),rig.portrait.cels[second],4)
            self.bind('hair', rig.hair, 5)
            self.bind('hair', rig.hair, 1)
            self.bind('expression', face, 2)
            self.bind('deep' if tint is rig.deep else 'blush', tint, 3)
            self.place(rig.base, pose.matrix())
            self.vao.render()
            self.program['head'].value = False
            if max(key) >= 13:
                if changed:
                    self.front = rig.arm_rig.foreground(body)
                    if 'front' in self.layers:
                        self.layers['front'].write(self.front.tobytes())
                self.bind('front', self.front, 0)
                self.place(self.front, torso, 320)
                self.flat.render(gl.TRIANGLE_STRIP)
            c.disable(gl.BLEND)
            self.output.use()
            self.canvas.use(0)
            self.final.render(vertices=3)
            return Image.frombytes("RGBA", (287,320), self.output.read(components=4))

    def close(self):
        with self.ctx:
            for obj in (self.vao, self.flat, self.final, self.quad, self.indices, self.buf,
                        self.fb, self.output, self.canvas, *self.layers.values(),
                        self.program, self.resolve):
                obj.release()
        self.ctx.release()
