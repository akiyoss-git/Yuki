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
        # Единая плоскость от бровей до подбородка. Переход за пределами оправы.
        u = (X-285)/119
        self.depth = ramp((Y-130)/100)*ramp((170-abs(X-285))/60)
        self.nod = self.depth*ramp((425-Y)/65)
        # Подбородок следует за лицом. За ним сетка возвращается к оси шеи.
        self.turn = self.depth*(7 + 3*ramp((418-Y)/22))*ramp((440-Y)/22)
        self.forehead = ramp((Y-110)/145)*ramp((370-Y)/72)*np.maximum(0, 1-u*u)
        self.tips = ramp((Y-221)/202)
        self.right = ramp((X-242)/84)
        self.chin = ramp((Y-381)/30)*ramp((430-Y)/16)*ramp((55-abs(X-285))/37)
        self.gpu = None

    def coordinates(self, p):
        turn = max(-1., min(1., p.turn))
        skin = GRID.copy()
        skin[:,:,0] -= turn*self.turn
        skin[:,:,1] -= 5*p.pitch*self.nod + 2.4*p.jaw*self.chin
        hair = GRID.copy()
        left, right, bangs = p.locks
        hair[:,:,0] -= (8*turn + .48*bangs)*self.forehead
        hair[:,:,0] -= 3*turn*self.depth
        hair[:,:,0] -= self.tips*(left + (right-left)*self.right)
        hair[:,:,1] -= .32*self.tips*(right-left) + 2*p.pitch*self.forehead
        return skin, hair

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
            uniform sampler2D glasses;
            uniform sampler2D expression;
            uniform sampler2D blush;
            uniform float warmth;
            uniform bool head;
            in vec2 uv;
            in vec2 strands;
            out vec4 color;
            vec4 over(vec4 bg, vec4 fg) {
                return vec4(fg.rgb*fg.a,fg.a)+bg*(1.0-fg.a);
            }
            void main() {
                color = over(vec4(0),texture(base,uv));
                if (head) {
                    vec2 local = (uv*vec2(574,440)-vec2(190,240))/vec2(190,166);
                    if (all(greaterThanEqual(local,vec2(0))) && all(lessThan(local,vec2(1))))
                        color = over(color,texture(expression,local));
                    vec4 tint = texture(blush,uv);
                    tint.a *= warmth;
                    color = over(color,tint);
                    color = over(color,texture(glasses,uv));
                    color = over(color,texture(hair,strands));
                }
            }
        """)
        for i, key in enumerate(('base','hair','glasses','expression','blush')):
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

    def draw(self, rig, pose, face, tint, torso, arms):
        import moderngl as gl
        a, b = rig.mesh.coordinates(pose)
        c = self.ctx
        with c:
            self.fb.use()
            self.fb.clear()
            c.enable(gl.BLEND)
            c.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
            self.program['head'].value = False
            self.bind('torso', rig.torso, 0)
            self.place(rig.torso, torso, 384)
            self.flat.render(gl.TRIANGLE_STRIP)
            self.program['head'].value = True
            self.program['warmth'].value = rig.flush
            self.bind('base', rig.base, 0)
            self.bind('hair', rig.hair, 1)
            self.bind('glasses', rig.glasses, 2)
            self.bind('expression', face, 3)
            self.bind('deep' if tint is rig.deep else 'blush', tint, 4)
            self.place(rig.base, pose.matrix())
            self.vertices[:,:,2:4] = a / SIZE
            self.vertices[:,:,4:6] = b / SIZE
            self.buf.write(self.vertices.tobytes())
            self.vao.render()
            self.program['head'].value = False
            for name, matrix in arms:
                self.bind(name, rig.arms[name], 0)
                self.place(rig.arms[name], matrix)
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
