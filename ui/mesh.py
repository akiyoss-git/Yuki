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
        # Глубина у переносицы максимальна, затылок и основание шеи неподвижны.
        u = (X-285)/119
        self.depth = ramp((Y-123)/140)*ramp((426-Y)/65)*np.maximum(0, 1-u*u)
        self.forehead = ramp((Y-110)/145)*ramp((370-Y)/72)*np.maximum(0, 1-u*u)
        self.tips = ramp((Y-221)/202)
        self.right = ramp((X-242)/84)
        self.chin = ramp((Y-381)/30)*ramp((430-Y)/16)*ramp((55-abs(X-285))/37)
        self.gpu = None

    def coordinates(self, p):
        turn = max(-1., min(1., p.turn))
        skin = GRID.copy()
        skin[:,:,0] -= 18*turn*self.depth
        skin[:,:,1] -= (6*p.pitch + .022*turn*(X-285))*self.depth + 2.4*p.jaw*self.chin
        hair = GRID.copy()
        left, right, bangs = p.locks
        hair[:,:,0] -= (11*turn + .48*bangs)*self.forehead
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
        if self.gpu is not None:
            try:
                return self.gpu.draw(skin, hair, a, b)
            except Exception:
                logging.getLogger(__name__).exception("Переход на CPU")
                self.close()
        def sample(image, uv):
            # Соседние контрольные точки интерполируются билинейно.
            dense = cv2.resize(uv, (42*14, 41*11), interpolation=cv2.INTER_LINEAR)
            # Шаг по Y нечётный, корректируем полпикселя в координатах источника.
            mapping = dense[5:5+H, 7:7+W] - (.5, 0.)
            return Image.fromarray(cv2.remap(np.asarray(image), mapping.astype(np.float32),
                                             None, cv2.INTER_LINEAR))
        return Image.alpha_composite(sample(skin, a), sample(hair, b))


class GLMesh:
    """Один проход по двум текстурам. Координата y=0 в первом ряду буфера."""
    def __init__(self):
        import moderngl
        self.ctx = c = moderngl.create_standalone_context(require=330)
        self.program = prog = c.program(vertex_shader="""
            #version 330
            in vec2 pos;
            in vec2 face;
            in vec2 locks;
            out vec2 uv;
            out vec2 strands;
            void main() {
                gl_Position = vec4(pos*2.0-1.0, 0.0, 1.0);
                uv = face;
                strands = locks;
            }
        """, fragment_shader="""
            #version 330
            uniform sampler2D skin;
            uniform sampler2D hair;
            in vec2 uv;
            in vec2 strands;
            out vec4 color;
            void main() {
                vec4 a = texture(skin, uv);
                vec4 b = texture(hair, strands);
                float behind = a.a * (1.0-b.a);
                float alpha = b.a + behind;
                color = vec4((b.rgb*b.a+a.rgb*behind)/max(alpha, 0.00001), alpha);
            }
        """)
        prog['skin'].value = 0
        prog['hair'].value = 1
        self.textures = [c.texture(SIZE, 4) for _ in range(2)]
        for tex in self.textures:
            tex.repeat_x = tex.repeat_y = False
        self.fb = c.simple_framebuffer(SIZE, components=4)
        self.vertices = np.empty((*X.shape, 6), np.float32)
        self.vertices[:,:,:2] = GRID / SIZE
        self.buf = c.buffer(reserve=self.vertices.nbytes, dynamic=True)
        idx = np.arange(X.size, dtype=np.int32).reshape(X.shape)[:-1,:-1,None]
        triangles = idx + np.array([0,1,42,42,1,43], np.int32)
        self.indices = c.buffer(triangles.tobytes())
        self.vao = c.vertex_array(prog, [(self.buf, '2f 2f 2f', 'pos', 'face', 'locks')],
                                  self.indices)

    def draw(self, skin, hair, a, b):
        with self.ctx:
            self.fb.use()
            for i, layer in enumerate((skin, hair)):
                self.textures[i].write(layer.tobytes())
                self.textures[i].use(i)
            self.vertices[:,:,2:4] = a / SIZE
            self.vertices[:,:,4:6] = b / SIZE
            self.buf.write(self.vertices.tobytes())
            self.vao.render()
            return Image.frombytes("RGBA", SIZE, self.fb.read(components=4))

    def close(self):
        with self.ctx:
            for obj in (self.vao, self.indices, self.buf, self.fb, *self.textures, self.program):
                obj.release()
        self.ctx.release()
