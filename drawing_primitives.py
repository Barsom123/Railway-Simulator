"""Reusable OpenGL primitives and shared material helpers.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _emit_box_quads(x, y, z, sx, sy, sz, tex_repeat=2.0):
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    x0, x1 = x - hx, x + hx
    y0, y1 = y - hy, y + hy
    z0, z1 = z - hz, z + hz
    faces = [
        ((0, 0, 1), [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]),
        ((0, 0, -1), [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)]),
        ((-1, 0, 0), [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)]),
        ((1, 0, 0), [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)]),
        ((0, 1, 0), [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)]),
        ((0, -1, 0), [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)]),
    ]
    for normal, verts in faces:
        glNormal3f(*normal)
        for i, v in enumerate(verts):
            glTexCoord2f((i == 1 or i == 2) * tex_repeat, (i >= 2) * tex_repeat)
            glVertex3f(*v)


def box(x, y, z, sx, sy, sz, c, texture=None):
    color(c)
    bind_texture(texture)
    glBegin(GL_QUADS)
    _emit_box_quads(x, y, z, sx, sy, sz, tex_repeat=2.0)
    glEnd()
    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)


def draw_upright_sign_quad(x, y, z, tex_id, width, height, yaw_deg=0.0):
    if tex_id is None:
        return
    glActiveTexture(GL_TEXTURE0)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    shader_uniform("uUseTexture", 1)
    shader_uniform("uLighting", 0)
    glEnable(GL_TEXTURE_2D)
    glColor3f(1.0, 1.0, 1.0)

    glPushMatrix()
    glTranslatef(x, y, z)
    glRotatef(yaw_deg, 0, 1, 0)
    hw, hh = width * 0.5, height * 0.5
    glBegin(GL_QUADS)
    glNormal3f(0, 0, 1)
    glTexCoord2f(0.0, 0.0); glVertex3f(-hw, -hh, 0.09)
    glTexCoord2f(1.0, 0.0); glVertex3f(hw, -hh, 0.09)
    glTexCoord2f(1.0, 1.0); glVertex3f(hw, hh, 0.09)
    glTexCoord2f(0.0, 1.0); glVertex3f(-hw, hh, 0.09)

    glNormal3f(0, 0, -1)
    glTexCoord2f(1.0, 0.0); glVertex3f(-hw, -hh, -0.09)
    glTexCoord2f(0.0, 0.0); glVertex3f(hw, -hh, -0.09)
    glTexCoord2f(0.0, 1.0); glVertex3f(hw, hh, -0.09)
    glTexCoord2f(1.0, 1.0); glVertex3f(-hw, hh, -0.09)
    glEnd()
    glPopMatrix()

    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    shader_uniform("uLighting", 1)


def draw_station_signboard(x, y, z, station_key, width=4.6, height=1.35):
    post_offset = width * 0.38
    for px in (x - post_offset, x + post_offset):
        box(px, y * 0.5, z, 0.14, y, 0.14, (0.20, 0.24, 0.28), 'metal')
    box(x, y, z, width + 0.18, height + 0.18, 0.16, (0.14, 0.18, 0.24), 'metal')
    draw_upright_sign_quad(x, y, z, STATION_SIGN_TEXTURES.get(station_key), width, height)


def draw_person_sprite(x, foot_y, z, variant_idx=0):
    if not PEOPLE_TEXTURES:
        return
    tex_id = PEOPLE_TEXTURES[variant_idx % len(PEOPLE_TEXTURES)]
    w, h = 0.65, 1.55
    glActiveTexture(GL_TEXTURE0)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    shader_uniform("uUseTexture", 1)
    shader_uniform("uLighting", 0)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glColor3f(1.0, 1.0, 1.0)
    hw = w * 0.5
    glBegin(GL_QUADS)
    glNormal3f(0, 0, 1)
    glTexCoord2f(0.0, 0.0); glVertex3f(x - hw, foot_y, z)
    glTexCoord2f(1.0, 0.0); glVertex3f(x + hw, foot_y, z)
    glTexCoord2f(1.0, 1.0); glVertex3f(x + hw, foot_y + h, z)
    glTexCoord2f(0.0, 1.0); glVertex3f(x - hw, foot_y + h, z)
    glEnd()
    glDisable(GL_BLEND)
    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    shader_uniform("uLighting", 1)


def draw_station_doors(wall_x, z, door_z_offsets, y_base=0.44):
    for dz in door_z_offsets:
        box(wall_x, y_base + 1.05, z + dz, 0.12, 2.1, 1.25, (0.22, 0.26, 0.30), 'metal')
        box(wall_x - 0.02, y_base + 1.0, z + dz, 0.06, 1.95, 1.05, (0.22, 0.52, 0.68), 'glass')


def sphere(x, y, z, r, c, slices=18, stacks=12):
    color(c)
    glPushMatrix()
    glTranslatef(x, y, z)
    gluSphere(quadric, r, slices, stacks)
    glPopMatrix()


def cylinder_z(x, y, z, r, length, c, slices=24, r2=None):
    color(c)
    glPushMatrix()
    glTranslatef(x, y, z - length / 2)
    if r2 is None:
        gluCylinder(quadric, r, r, length, slices, 2)
    else:
        gluCylinder(quadric, r, r2, length, slices, 2)
    gluDisk(quadric, 0, r, slices, 1)
    glTranslatef(0, 0, length)
    gluDisk(quadric, 0, r if r2 is None else r2, slices, 1)
    glPopMatrix()


def cone_y(x, y, z, r, h, c, segments=18):
    color(c)
    glPushMatrix()
    glTranslatef(x, y, z)
    glRotatef(-90, 1, 0, 0)
    gluCylinder(quadric, r, 0, h, segments, 2)
    gluDisk(quadric, 0, r, segments, 1)
    glPopMatrix()


def cloud(x, y, z, s=1.0):
    for dx, dy, dz, r in [(-.8, 0, 0, .65), (0, .2, 0, .82), (.8, 0, 0, .58), (.25, -.1, .25, .58)]:
        sphere(x + dx * s, y + dy * s, z + dz * s, r * s, (.96, .98, 1.0), 14, 10)


def color(c):
    glColor3f(*c)
    if _COMPILING:
        glBindTexture(GL_TEXTURE_2D, WHITE_TEXTURE or 0)
    else:
        shader_uniform("uUseTexture", 0)


def compile_static(fn, *args):
    global _COMPILING
    lst = glGenLists(1)
    _COMPILING = True
    glNewList(lst, GL_COMPILE)
    try:
        fn(*args)
    finally:
        glEndList()
        _COMPILING = False
    return lst


def call_static(lst):
    begin_textured()
    glCallList(lst)
    end_textured()


def bind_texture(name):
    glActiveTexture(GL_TEXTURE0)
    if _COMPILING:
        glBindTexture(GL_TEXTURE_2D, TEXTURES[name] if (name and name in TEXTURES) else (WHITE_TEXTURE or 0))
        return
    if name and name in TEXTURES:
        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, TEXTURES[name])
        shader_uniform("uUseTexture", 1)
    else:
        glBindTexture(GL_TEXTURE_2D, 0)
        shader_uniform("uUseTexture", 0)


def shader_uniform(name, value):
    if SHADER_PROGRAM is None or name not in SHADER_UNIFORMS:
        return
    if _UNIFORM_CACHE.get(name) == value:
        return
    _UNIFORM_CACHE[name] = value
    if isinstance(value, (tuple, list)):
        glUniform3f(SHADER_UNIFORMS[name], *value)
    elif isinstance(value, float):
        glUniform1f(SHADER_UNIFORMS[name], value)
    else:
        glUniform1i(SHADER_UNIFORMS[name], int(value))


