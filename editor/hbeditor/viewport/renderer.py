"""Buffered OpenGL 3.3 rendering and color-ID picking."""
import ctypes
from dataclasses import dataclass

import numpy as np
from OpenGL import GL as gl
from OpenGL.GL.shaders import compileProgram, compileShader
from OpenGL.raw.GL.VERSION.GL_2_0 import glVertexAttribPointer
from PySide6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat

from ..model.meshes import Instance, Mesh, MeshProvider
from .camera import transform

VERTEX = """
#version 330 core
layout(location=0) in vec3 position;
layout(location=1) in vec3 normal;
layout(location=2) in vec2 uv;
uniform mat4 viewProjection;
uniform mat4 model;
out vec3 worldNormal;
out vec2 texCoord;
void main() {
    mat3 m = mat3(model);
    worldNormal = mat3(cross(m[1],m[2]), cross(m[2],m[0]), cross(m[0],m[1])) * normal;
    texCoord = uv;
    gl_Position = viewProjection * model * vec4(position, 1);
}
"""

FRAGMENT = """
#version 330 core
in vec3 worldNormal;
in vec2 texCoord;
uniform vec3 color;
uniform vec3 tint;
uniform int flatColor;
uniform int textured;
uniform int selected;
uniform sampler2D surface;
out vec4 pixel;
void main() {
    if (flatColor == 1) {
        pixel = vec4(color, 1.0);
        return;
    }
    vec3 base = textured == 1 ? texture(surface, texCoord).rgb : color;
    float light = clamp(dot(normalize(worldNormal), normalize(vec3(-.34,.86,.39))), 0, 1);
    vec3 lit = base * tint * (.53 + .47 * light);
    if (selected == 1) lit = mix(lit, vec3(.19,.78,1), .34);
    pixel = vec4(lit, 1);
}
"""


@dataclass
class Buffer:
    vao: int
    vbo: int
    ebo: int
    count: int
    texture: int
    color: tuple[float, float, float]

    @classmethod
    def create(cls, mesh: Mesh) -> "Buffer":
        vao, vbo, ebo = gl.glGenVertexArrays(1), gl.glGenBuffers(1), gl.glGenBuffers(1)
        gl.glBindVertexArray(vao)
        data = np.ascontiguousarray(np.column_stack((mesh.positions, mesh.normals, mesh.uvs)), np.float32)
        indices = np.ascontiguousarray(mesh.indices, np.uint32)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
        gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
        gl.glBindBuffer(gl.GL_ELEMENT_ARRAY_BUFFER, ebo)
        gl.glBufferData(gl.GL_ELEMENT_ARRAY_BUFFER, indices.nbytes, indices, gl.GL_STATIC_DRAW)
        for index, size, offset in ((0, 3, 0), (1, 3, 12), (2, 2, 24)):
            gl.glEnableVertexAttribArray(index)
            glVertexAttribPointer(index, size, gl.GL_FLOAT, gl.GL_FALSE, 32, ctypes.c_void_p(offset))
        texture = 0
        if mesh.texture is not None:
            pixels = np.ascontiguousarray(mesh.texture, np.uint8)
            height, width, channels = pixels.shape
            texture = gl.glGenTextures(1)
            gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
            gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 1)
            layout = gl.GL_RGB if channels == 3 else gl.GL_RGBA
            gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, layout, width, height, 0, layout, gl.GL_UNSIGNED_BYTE, pixels)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
            gl.glGenerateMipmap(gl.GL_TEXTURE_2D)
        gl.glBindVertexArray(0)
        return cls(vao, vbo, ebo, indices.size, texture, mesh.color)

    def draw(self, primitive: int = gl.GL_TRIANGLES) -> None:
        gl.glBindVertexArray(self.vao)
        gl.glDrawElements(primitive, self.count, gl.GL_UNSIGNED_INT, None)

    def close(self) -> None:
        if self.texture:
            gl.glDeleteTextures([self.texture])
        gl.glDeleteVertexArrays(1, [self.vao])
        gl.glDeleteBuffers(2, [self.vbo, self.ebo])


def grid() -> Mesh:
    vertices = []
    for value in range(-40, 41):
        vertices.extend(((value, -.18, -40), (value, -.18, 40),
                         (-40, -.18, value), (40, -.18, value)))
    pos = np.asarray(vertices, np.float32)
    return Mesh(pos, np.arange(len(pos), dtype=np.uint32), np.zeros((len(pos), 2), np.float32),
                np.zeros_like(pos), color=(.145, .192, .24))


class Renderer:
    def __init__(self) -> None:
        self.program = compileProgram(compileShader(VERTEX, gl.GL_VERTEX_SHADER),
                                      compileShader(FRAGMENT, gl.GL_FRAGMENT_SHADER))
        names = ("viewProjection", "model", "color", "tint", "flatColor", "textured", "selected", "surface")
        self.uniforms = {name: gl.glGetUniformLocation(self.program, name) for name in names}
        self.buffers: dict[str, tuple[Buffer, ...]] = {}
        self.grid = Buffer.create(grid())
        self.pick_buffer: QOpenGLFramebufferObject | None = None

    def reset(self) -> None:
        for buffers in self.buffers.values():
            for buffer in buffers:
                buffer.close()
        self.buffers.clear()

    def close(self) -> None:
        self.pick_buffer = None
        self.reset()
        self.grid.close()
        gl.glDeleteProgram(self.program)

    def matrix(self, name: str, matrix: np.ndarray) -> None:
        gl.glUniformMatrix4fv(self.uniforms[name], 1, gl.GL_FALSE, np.ascontiguousarray(matrix.T, np.float32))

    def flag(self, name: str, value: int) -> None:
        gl.glUniform1i(self.uniforms[name], value)

    def color(self, name: str, values) -> None:
        gl.glUniform3f(self.uniforms[name], *values)

    def draw(self, view_projection: np.ndarray, items: tuple[Instance, ...], provider: MeshProvider,
             selected: set[str], mode: str, picking: bool = False) -> None:
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glDepthMask(gl.GL_TRUE)
        gl.glDisable(gl.GL_BLEND)
        gl.glDisable(gl.GL_CULL_FACE)
        gl.glDisable(gl.GL_DITHER)
        gl.glDisable(gl.GL_FRAMEBUFFER_SRGB)
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        gl.glClearColor(*(0, 0, 0, 1) if picking else (.072, .104, .14, 1))
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        gl.glUseProgram(self.program)
        self.matrix("viewProjection", view_projection)
        self.flag("flatColor", 1)
        if not picking:
            self.matrix("model", np.identity(4))
            self.color("color", self.grid.color)
            self.grid.draw(gl.GL_LINES)
        wireframe = not picking and mode == "Wireframe"
        if wireframe:
            gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_LINE)
        self.flag("flatColor", int(picking or wireframe))
        self.flag("surface", 0)
        gl.glActiveTexture(gl.GL_TEXTURE0)
        for index, item in enumerate(items, 1):
            if item.model not in self.buffers:
                self.buffers[item.model] = tuple(Buffer.create(mesh) for mesh in provider.meshes(item.model))
            self.matrix("model", transform(item))
            self.color("tint", item.tint)
            self.flag("selected", int(item.id in selected))
            for buffer in self.buffers[item.model]:
                if picking:
                    color = tuple(((index >> shift) & 255) / 255 for shift in (0, 8, 16))
                elif wireframe:
                    color = (.24, .83, 1.) if item.id in selected else (.65, .72, .77)
                else:
                    color = buffer.color
                self.color("color", color)
                self.flag("textured", int(mode == "Textured" and bool(buffer.texture)))
                gl.glBindTexture(gl.GL_TEXTURE_2D, buffer.texture)
                buffer.draw()
        gl.glPolygonMode(gl.GL_FRONT_AND_BACK, gl.GL_FILL)
        gl.glBindVertexArray(0)
        gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glUseProgram(0)

    def pick(self, x: int, y: int, width: int, height: int, default_fbo: int,
             matrix: np.ndarray, items: tuple[Instance, ...], provider: MeshProvider) -> str | None:
        if not (0 <= x < width and 0 <= y < height):
            return None
        if self.pick_buffer is None or (self.pick_buffer.width(), self.pick_buffer.height()) != (width, height):
            spec = QOpenGLFramebufferObjectFormat()
            spec.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
            spec.setInternalTextureFormat(gl.GL_RGBA8)
            self.pick_buffer = QOpenGLFramebufferObject(width, height, spec)
        if not self.pick_buffer.isValid() or not self.pick_buffer.bind():
            return None
        try:
            gl.glViewport(0, 0, width, height)
            self.draw(matrix, items, provider, set(), "Solid", picking=True)
            rgb = gl.glReadPixels(x, height - y - 1, 1, 1, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
            r, g, b = rgb[:3]
            index = r | g << 8 | b << 16
            return items[index - 1].id if 0 < index <= len(items) else None
        finally:
            gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, default_fbo)
