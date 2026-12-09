"""Procedural world materials, ground, stations, and scenery geometry.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _periodic_noise(size, falloff, seed):
    rng = np.random.default_rng(seed)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.fftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    f2[0, 0] = 1.0
    spec = (rng.normal(size=(size, size)) + 1j * rng.normal(size=(size, size))) / np.power(f2, falloff / 2.0)
    spec[0, 0] = 0.0
    n = np.fft.ifft2(spec).real
    return (n - n.mean()) / (n.std() + 1e-9)


def _u8(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _make_ground():
    s = 256
    n1, n2, n3 = _periodic_noise(s, 1.6, 1), _periodic_noise(s, 0.7, 2), _periodic_noise(s, 2.4, 3)
    img = np.array([198.0, 172.0, 132.0])[None, None, :] + n1[..., None] * 9 + n2[..., None] * 6
    img -= (np.clip(n3 - 0.5, 0, None) * 16)[..., None] * np.array([1.0, 1.1, 1.3])
    rng = np.random.default_rng(4)
    r = rng.random((s, s))
    img[r < 0.018] *= 0.72
    img[r > 0.993] += 30
    return _u8(img)


def _make_asphalt():
    W, H = 512, 256
    n = _periodic_noise(512, 1.4, 5)[:H, :]
    fine = _periodic_noise(512, 0.3, 6)[:H, :]
    base = 60 + n * 4 + fine * 5
    img = np.stack([base, base, base + 3], -1)
    for r0, r1 in ((52, 108), (148, 204)):
        img[r0:r1] -= (5 + 3 * np.clip(n[r0:r1, :, None], -1, 1))
    mark = np.zeros((H, W))
    for x0, x1 in ((0, 170), (256, 426)):
        mark[124:133, x0:x1] = 1.0
    mark[12:18, :] = 1.0
    mark[238:244, :] = 1.0
    wear = np.clip(0.72 + 0.35 * _periodic_noise(512, 1.0, 7)[:H, :], 0.25, 1.0)
    a = (mark * wear)[..., None]
    img = img * (1 - a) + np.array([226.0, 224.0, 212.0]) * a
    return _u8(img)


def _make_sidewalk():
    s, tile = 256, 32
    rng = np.random.default_rng(8)
    img = np.zeros((s, s, 3))
    for ty in range(s // tile):
        for tx in range(s // tile):
            v = rng.uniform(-9, 9)
            img[ty * tile:(ty + 1) * tile, tx * tile:(tx + 1) * tile] = (176 + v, 171 + v, 162 + v)
    img[::tile, :] *= 0.72
    img[:, ::tile] *= 0.72
    img[1::tile, :] *= 0.85
    img[:, 1::tile] *= 0.85
    img += _periodic_noise(s, 1.2, 9)[..., None] * 4
    return _u8(img)


def _make_water():
    s = 256
    n1, n2 = _periodic_noise(s, 1.9, 11), _periodic_noise(s, 1.1, 12)
    ridged = 1.0 - np.abs(_periodic_noise(s, 1.15, 13))
    deep, shallow = np.array([20.0, 66.0, 88.0]), np.array([52.0, 122.0, 126.0])
    t = np.clip(0.5 + 0.28 * n1 + 0.12 * n2, 0, 1)[..., None]
    img = deep * (1 - t) + shallow * t
    glint = (np.clip(ridged - 0.86, 0, None) * 2.4)[..., None]
    img += glint * np.array([105.0, 140.0, 150.0])
    return _u8(img)


def _make_stone():
    s, course, block = 256, 64, 128
    rng = np.random.default_rng(14)
    img = np.zeros((s, s, 3))
    for row in range(s // course):
        shift = (block // 2) * (row % 2)
        for k in range(-1, s // block + 1):
            x0 = k * block + shift
            v = rng.uniform(-12, 12)
            xa, xb = max(0, x0), min(s, x0 + block)
            if xb > xa:
                img[row * course:(row + 1) * course, xa:xb] = (203 + v, 191 + v, 162 + v)
            if 0 <= x0 < s:
                img[row * course:(row + 1) * course, x0:x0 + 3] = (140, 130, 112)
        img[row * course:row * course + 3, :] = (140, 130, 112)
    img += _periodic_noise(s, 1.3, 15)[..., None] * 7
    return _u8(img)


def _make_roofpave():
    s = 128
    n = _periodic_noise(s, 1.2, 16)
    img = np.stack([112 + n * 7, 109 + n * 7, 104 + n * 7], -1)
    return _u8(img)


def _make_stripes():
    img = np.zeros((16, 128, 3), np.uint8)
    for k in range(4):
        img[:, k * 32:(k + 1) * 32] = (205, 32, 32) if k % 2 == 0 else (240, 240, 240)
    return Image.fromarray(img)


def _make_palm():
    W, H = 256, 96
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    mid = H // 2
    d.line((0, mid, W - 6, mid), fill=(92, 112, 52, 255), width=3)
    rng = np.random.default_rng(17)
    for i in range(2, 41):
        x = 6 + i * 6
        span = 40 * math.sin(math.pi * (i / 43.0) ** 0.8) + 5
        for sgn in (-1, 1):
            g = int(rng.integers(95, 150))
            d.line((x, mid, x + 22, mid + sgn * span), fill=(38, g, 44, 255), width=3)
    return img


def _draw_window(d, x0, y0, w, h, trim, rng):
    d.rectangle((x0 - 7, y0 - 7, x0 + w + 7, y0 + h + 7), fill=(0, 0, 0, 60))
    d.rectangle((x0 - 4, y0 - 4, x0 + w + 4, y0 + h + 4), fill=trim + (255,))
    for yy in range(h):
        t = yy / h
        d.line((x0, y0 + yy, x0 + w, y0 + yy),
               fill=(int(32 + 54 * t), int(46 + 60 * t), int(60 + 62 * t), 255))
    d.polygon([(x0 + w * .10, y0), (x0 + w * .38, y0), (x0 + w * .08, y0 + h), (x0 - 2, y0 + h)],
              fill=(255, 255, 255, 34))
    if rng.random() < 0.45:
        d.rectangle((x0, y0, x0 + w, y0 + int(h * rng.uniform(.18, .5))), fill=(214, 205, 182, 235))
    d.rectangle((x0 + w // 2 - 2, y0, x0 + w // 2 + 2, y0 + h), fill=trim + (255,))
    d.rectangle((x0, y0 + int(h * .34) - 2, x0 + w, y0 + int(h * .34) + 2), fill=trim + (255,))


def _make_facade(style):
    W, H = 512, 256
    wall, trim, accent = _FACADE_PALETTES[style % 4]
    rng = np.random.default_rng(100 + style)
    arr = np.array(wall, float)[None, None, :] + _periodic_noise(256, 1.5, 20 + style).repeat(1, 0)[:H, :].repeat(2, 1)[:, :W, None] * 6
    arr *= (1.0 - 0.07 * (np.arange(H)[:, None, None] / H))
    img = _u8(arr)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 238, W, H), fill=trim + (255,))
    d.rectangle((0, 238, W, 244), fill=(0, 0, 0, 38))
    for bay, cx in enumerate((128, 384)):
        x0, y0, w, h = cx - 59, 38, 118, 140
        _draw_window(d, x0, y0, w, h, trim, rng)
        if style in (0, 1):
            for sx in (x0 - 38, x0 + w + 10):
                d.rectangle((sx, y0 - 4, sx + 28, y0 + h + 4), fill=accent + (255,))
                for yy in range(y0, y0 + h, 8):
                    d.line((sx, yy, sx + 28, yy), fill=(0, 0, 0, 70), width=1)
        if style in (1, 2) and bay == 0:
            d.rectangle((cx - 92, y0 + h + 12, cx + 92, y0 + h + 30), fill=(216, 210, 198, 255))
            d.rectangle((cx - 92, y0 + h + 30, cx + 92, y0 + h + 40), fill=(0, 0, 0, 55))
            for bx in range(cx - 88, cx + 90, 11):
                d.rectangle((bx, y0 + h - 28, bx + 3, y0 + h + 12), fill=(44, 44, 50, 255))
            d.rectangle((cx - 92, y0 + h - 32, cx + 92, y0 + h - 27), fill=(44, 44, 50, 255))
        else:
            d.rectangle((x0 - 12, y0 + h + 4, x0 + w + 12, y0 + h + 14), fill=trim + (255,))
        if style in (0, 3) and bay == 1:
            ax, ay = cx + 70, y0 + h + 22
            d.rectangle((ax, ay, ax + 40, ay + 28), fill=(222, 222, 218, 255), outline=(120, 120, 120, 255))
            d.ellipse((ax + 8, ay + 4, ax + 32, ay + 24), outline=(90, 90, 90, 255), width=2)
    return img


def _make_shopfront(style):
    W, H = 512, 256
    wall, trim, accent = _FACADE_PALETTES[style % 4]
    sign_a = _SHOP_SIGN_COLOURS[style % 4]
    sign_b = _SHOP_SIGN_COLOURS[(style + 2) % 4]
    rng = np.random.default_rng(200 + style)
    arr = np.array(wall, float)[None, None, :] + _periodic_noise(256, 1.5, 30 + style)[:H, :].repeat(2, 1)[:, :W, None] * 6
    img = _u8(arr)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 238, W, H), fill=(150, 145, 135, 255))
    d.rectangle((26, 14, 230, 60), fill=sign_a + (255,), outline=(255, 255, 255, 220), width=3)
    for k in range(5):
        d.rectangle((44 + k * 36, 28, 44 + k * 36 + 22, 46), fill=(250, 250, 250, 235))
    d.rectangle((30, 68, 226, 238), fill=(118, 124, 128, 255), outline=(60, 60, 60, 255), width=3)
    d.rectangle((282, 12, 486, 54), fill=sign_b + (255,), outline=(255, 255, 255, 220), width=3)
    d.rectangle((282, 96, 486, 232), fill=trim + (255,))
    for k in range(12):
        d.polygon([(276 + k * 18, 60), (276 + (k + 1) * 18, 60),
                   (280 + (k + 1) * 18, 94), (280 + k * 18, 94)],
                  fill=(accent + (255,)) if k % 2 == 0 else (240, 240, 236, 255))
    return img


def _wide_noise(h, w, falloff, seed):
    n = _periodic_noise(512, falloff, seed)
    return np.tile(n, (1, 2))[:h, :w]


def _make_coach_side():
    W, H = 1024, 384
    rng = np.random.default_rng(300)
    base = np.array([236.0, 232.0, 220.0])[None, None, :] + _wide_noise(H, W, 1.6, 301)[..., None] * 4
    img = _u8(base)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 262, W, H), fill=(26, 66, 124, 255))
    d.rectangle((0, 250, W, 262), fill=(236, 138, 34, 255))
    d.rectangle((0, 12, W, 24), fill=(26, 66, 124, 255))
    d.rectangle((0, 24, W, 30), fill=(236, 138, 34, 255))
    d.rectangle((0, 60, W, 223), fill=(34, 48, 61, 255))
    d.polygon([(0, 235), (W, 225), (W, 246), (0, 257)], fill=(166, 36, 43, 255))
    for x0, x1 in ((31, 161), (863, 993)):
        d.rectangle((x0, 52, x1, 344), fill=(30, 52, 92, 255), outline=(18, 30, 54, 255), width=4)
        d.rectangle((x0 + 18, 76, x1 - 18, 196), fill=(78, 104, 128, 255))
    for x0 in (197, 419, 641):
        d.rectangle((x0 - 6, 64, x0 + 192, 226), fill=(206, 204, 196, 255))
        for yy in range(72, 218):
            t = (yy - 72) / 146.0
            d.line((x0, yy, x0 + 186, yy), fill=(int(40 + 60 * t), int(58 + 62 * t), int(76 + 62 * t), 255))
        d.rectangle((x0 + 90, 72, x0 + 96, 218), fill=(206, 204, 196, 255))
        d.rectangle((x0 - 8, 226, x0 + 194, 236), fill=(190, 188, 180, 255))
    return img


def _make_loco_side():
    W, H = 1024, 396
    arr = np.array([16.0, 40.0, 66.0])[None, None, :] + _wide_noise(H, W, 1.5, 311)[..., None] * 3
    img = _u8(arr)
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle((0, 150, W, 214), fill=(238, 238, 232, 255))
    d.rectangle((0, 214, W, 238), fill=(204, 40, 34, 255))
    d.rectangle((0, 330, W, H), fill=(40, 42, 46, 255))
    for gx in range(60, 560, 118):
        d.rectangle((gx, 52, gx + 96, 138), fill=(10, 20, 32, 255), outline=(60, 80, 100, 255), width=3)
    for x0 in (690, 800):
        d.rectangle((x0 - 5, 44, x0 + 95, 140), fill=(200, 200, 196, 255))
        for yy in range(50, 134):
            t = (yy - 50) / 84.0
            d.line((x0, yy, x0 + 90, yy), fill=(int(36 + 54 * t), int(60 + 60 * t), int(80 + 60 * t), 255))
    d.rectangle((620, 160, 780, 204), fill=(250, 250, 246, 255), outline=(204, 40, 34, 255), width=3)
    return img


def _make_train_roof():
    s = 128
    n = _periodic_noise(s, 1.2, 320)
    img = np.stack([172 + n * 6, 175 + n * 6, 178 + n * 6], -1)
    img[::16, :] *= 0.86
    return _u8(img)


def _make_glass():
    s = 128
    t = np.linspace(0.0, 1.0, s)[:, None]
    img = np.zeros((s, s, 3))
    img[..., 0] = 30 + 40 * t
    img[..., 1] = 60 + 60 * t
    img[..., 2] = 80 + 60 * t
    return _u8(img)


def _make_train_textures():
    return {
        "coach_side": _make_coach_side(),
        "loco_side": _make_loco_side(),
        "train_roof": _make_train_roof(),
        "glass": _make_glass(),
    }


def _upload_world_texture(image, clamp_t=False):
    has_alpha = image.mode == "RGBA"
    upright = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE if clamp_t else GL_REPEAT)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    fmt = GL_RGBA if has_alpha else GL_RGB
    glTexImage2D(GL_TEXTURE_2D, 0, fmt, upright.width, upright.height, 0, fmt,
                 GL_UNSIGNED_BYTE, upright.tobytes())
    glGenerateMipmap(GL_TEXTURE_2D)
    try:
        glTexParameterf(GL_TEXTURE_2D, 0x84FE, min(8.0, float(glGetFloatv(0x84FF))))
    except Exception:
        pass
    return tex_id


def world_texture_images():
    images = {
        "ground": (_make_ground(), False),
        "asphalt": (_make_asphalt(), True),
        "sidewalk": (_make_sidewalk(), False),
        "water": (_make_water(), False),
        "stone": (_make_stone(), False),
        "roofpave": (_make_roofpave(), False),
        "stripes": (_make_stripes(), False),
        "palm": (_make_palm(), True),
    }
    for name, img in _make_train_textures().items():
        images[name] = (img, False)
    for name, lab in (("plat1", "PLATFORM 1"), ("plat2", "PLATFORM 2"),
                       ("plat34", "PLATFORMS 3 / 4"), ("plat5", "PLATFORM 5")):
        images[name] = (_make_platform_sign(lab), False)
    for style in range(4):
        images[f"facade{style}"] = (_make_facade(style), False)
        images[f"shop{style}"] = (_make_shopfront(style), False)
    return images


def create_world_textures():
    for name, (image, clamp_t) in world_texture_images().items():
        try:
            TEXTURES[name] = _upload_world_texture(image, clamp_t)
        except Exception as exc:
            print("[WARNING] Cannot create texture", name, exc)
    glBindTexture(GL_TEXTURE_2D, 0)


def _tex_id(name):
    return TEXTURES.get(name) or WHITE_TEXTURE or 0


def begin_textured():
    glActiveTexture(GL_TEXTURE0)
    glEnable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 1)


def end_textured():
    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)


def _emit_box_uv(x, y, z, sx, sy, sz, scale):
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    x0, x1, y0, y1, z0, z1 = x - hx, x + hx, y - hy, y + hy, z - hz, z + hz
    faces = (
        ((0, 0, 1), ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), sx, sy, False),
        ((0, 0, -1), ((x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)), sx, sy, False),
        ((-1, 0, 0), ((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)), sz, sy, False),
        ((1, 0, 0), ((x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)), sz, sy, False),
        ((0, 1, 0), ((x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)), sz, sx, True),
        ((0, -1, 0), ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)), sz, sx, True),
    )
    for normal, verts, w, h, swap in faces:
        u, v = w / scale, h / scale
        uvs = ((0, 0), (0, v), (u, v), (u, 0)) if swap else ((0, 0), (u, 0), (u, v), (0, v))
        glNormal3f(*normal)
        for (s, t), p in zip(uvs, verts):
            glTexCoord2f(s, t)
            glVertex3f(*p)


def tex_box(x, y, z, sx, sy, sz, c, tex=None, scale=2.0):
    glColor3f(*c)
    glBindTexture(GL_TEXTURE_2D, _tex_id(tex))
    glBegin(GL_QUADS)
    _emit_box_uv(x, y, z, sx, sy, sz, scale)
    glEnd()


def _hquad(x0, x1, z0, z1, y, s0, s1, t0, t1, along="z"):
    glNormal3f(0.0, 1.0, 0.0)
    if along == "z":
        pts = ((x0, z0, s0, t0), (x0, z1, s1, t0), (x1, z1, s1, t1), (x1, z0, s0, t1))
    else:
        pts = ((x0, z0, s0, t0), (x1, z0, s1, t0), (x1, z1, s1, t1), (x0, z1, s0, t1))
    for px, pz, s, t in pts:
        glTexCoord2f(s, t)
        glVertex3f(px, y, pz)


def _free_segments(lo, hi, cuts):
    segs = [(lo, hi)]
    for c0, c1 in cuts:
        out = []
        for a, b in segs:
            if c1 <= a or c0 >= b:
                out.append((a, b))
                continue
            if c0 > a:
                out.append((a, c0))
            if c1 < b:
                out.append((c1, b))
        segs = out
    return segs


def _in_zones(z, zones, margin=0.0):
    return any(lo - margin <= z <= hi + margin for lo, hi in zones)


def _beam(p1, p2, thick, c, tex="metal"):
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-6:
        return
    glPushMatrix()
    glTranslatef((p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0, (p1[2] + p2[2]) / 2.0)
    ax, ay = -dy, dx
    if abs(ax) + abs(ay) > 1e-9:
        glRotatef(math.degrees(math.acos(max(-1.0, min(1.0, dz / length)))), ax, ay, 0.0)
    elif dz < 0:
        glRotatef(180.0, 1.0, 0.0, 0.0)
    tex_box(0.0, 0.0, 0.0, thick, thick, length, c, tex, 2.0)
    glPopMatrix()


def _build_building_list(side, style, floors):
    st = BUILDING_STYLES[style]
    w, h, depth = st["width"], floors * FLOOR_H, BUILDING_DEPTH
    cx = side * w / 2.0
    tint = st["wall"]
    lst = glGenLists(1)
    glNewList(lst, GL_COMPILE)
    tex_box(cx, h / 2.0, 0.0, w, h, depth, tint, "concrete", 4.0)

    margin = (BAY_W - depth) / (2.0 * BAY_W)
    u0, u1 = margin, 1.0 - margin
    fx = -side * 0.02
    for y0, y1, v1, tex in ((0.0, FLOOR_H, 1.0, f"shop{style}"),
                            (FLOOR_H, h, float(floors - 1), f"facade{style}")):
        glColor3f(1.0, 1.0, 1.0)
        glBindTexture(GL_TEXTURE_2D, _tex_id(tex))
        glBegin(GL_QUADS)
        glNormal3f(-side, 0.0, 0.0)
        glTexCoord2f(u0, 0.0); glVertex3f(fx, y0, -depth / 2.0)
        glTexCoord2f(u1, 0.0); glVertex3f(fx, y0, depth / 2.0)
        glTexCoord2f(u1, v1); glVertex3f(fx, y1, depth / 2.0)
        glTexCoord2f(u0, v1); glVertex3f(fx, y1, -depth / 2.0)
        glEnd()

    tex_box(cx, h + 0.10, 0.0, w + 0.3, 0.2, depth + 0.3, (0.33, 0.32, 0.31), "roofpave", 3.0)
    tex_box(side * 0.08, h + 0.45, 0.0, 0.16, 0.6, depth + 0.3, tint, "concrete", 4.0)
    tex_box(side * (w - 0.08), h + 0.45, 0.0, 0.16, 0.6, depth + 0.3, tint, "concrete", 4.0)
    for zz in (-depth / 2.0 - 0.07, depth / 2.0 + 0.07):
        tex_box(cx, h + 0.45, zz, w, 0.6, 0.14, tint, "concrete", 4.0)
    glEndList()
    return lst


def draw_building(side, style, floors, x_face, z):
    key = (side, style, floors)
    lst = BUILDING_LISTS.get(key)
    if lst is None:
        lst = BUILDING_LISTS[key] = _build_building_list(side, style, floors)
    glPushMatrix()
    glTranslatef(x_face, 0.0, z)
    glCallList(lst)
    glPopMatrix()


def _build_palm(variant):
    height = (6.4, 7.4, 8.4)[variant % 3]
    trunk = glGenLists(1)
    glNewList(trunk, GL_COMPILE)
    glColor3f(0.50, 0.40, 0.30)
    glBindTexture(GL_TEXTURE_2D, _tex_id("bark"))
    glPushMatrix()
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(quadric, 0.30, 0.17, height, 10, 4)
    glPopMatrix()
    glEndList()

    crown = glGenLists(1)
    glNewList(crown, GL_COMPILE)
    glColor3f(1.0, 1.0, 1.0)
    glBindTexture(GL_TEXTURE_2D, _tex_id("palm"))
    count, segs = 10, 7
    for k in range(count):
        phi = 2.0 * math.pi * k / count + 0.35 * variant
        dx, dz = math.cos(phi), math.sin(phi)
        px, pz = -dz, dx
        length = 3.2 + 0.4 * ((k * 7 + variant) % 3)
        glBegin(GL_QUAD_STRIP)
        for j in range(segs + 1):
            s = j / segs
            r = length * s * 0.95
            y = height + length * (0.55 * s - 0.95 * s * s)
            half = 0.72 * math.sin(math.pi * min(1.0, s * 1.05)) ** 0.6 + 0.05
            glNormal3f(0.0, 1.0, 0.0)
            glTexCoord2f(s, 0.0); glVertex3f(dx * r - px * half, y, dz * r - pz * half)
            glTexCoord2f(s, 1.0); glVertex3f(dx * r + px * half, y, dz * r + pz * half)
        glEnd()
    glEndList()
    return trunk, crown


def draw_palms(items):
    if not items:
        return
    for key in {v % 3 for _, _, v in items}:
        if key not in PALM_LISTS:
            PALM_LISTS[key] = _build_palm(key)
    begin_textured()
    for x, z, v in items:
        glPushMatrix()
        glTranslatef(x, -0.02, z)
        glRotatef(v * 47.0, 0.0, 1.0, 0.0)
        glCallList(PALM_LISTS[v % 3][0])
        glPopMatrix()
    shader_uniform("uAlphaTest", 1)
    for x, z, v in items:
        glPushMatrix()
        glTranslatef(x, -0.02, z)
        glRotatef(v * 47.0, 0.0, 1.0, 0.0)
        glCallList(PALM_LISTS[v % 3][1])
        glPopMatrix()
    shader_uniform("uAlphaTest", 0)
    end_textured()


def draw_sky():
    if night_mode:
        # Night sky moon & stars
        sphere(24, 28, -110, 2.2, (0.86, 0.91, 1.0), 20, 14)
        return
    sphere(-30, 24, -110, 3.2, (1.0, .84, .43), 24, 16)
    cloud(-18, 20, -82, 1.1)
    cloud(13, 23, -112, 1.0)
    cloud(36, 18, -65, 1.1)


def _hash(i, side):
    return ((i * 2654435761 + (side + 2) * 40503) & 0xFFFFFFFF) >> 3


def _find_track_photo():
    for folder in (ASSETS, ROOT):
        for name in TRACK_PHOTO_NAMES:
            if (folder / name).is_file():
                return folder / name
    return None


def make_seamless_track_tile(image):
    if image.size != (1525, 1164):
        return image.resize((1364, 1048), Image.LANCZOS)
    src = np.asarray(image.convert("RGB"), dtype=np.float32)
    x0, x1 = 134, 1498
    y0, y1 = 106, 1154
    blend = 40
    tile = src[y0:y1, x0:x1].copy()
    width = tile.shape[1]
    before = src[y0:y1, x0 - blend:x0]
    alpha = ((np.arange(blend) + 1.0) / (blend + 1.0))[None, :, None]
    tile[:, width - blend:] = tile[:, width - blend:] * (1.0 - alpha) + before * alpha
    return Image.fromarray(np.clip(tile, 0, 255).astype(np.uint8))


def _load_track_texture():
    path = _find_track_photo()
    if path is None:
        return
    try:
        tile = make_seamless_track_tile(Image.open(path).convert("RGB"))
        tex_id = _upload_pil_rgb(tile, GL_REPEAT, mipmaps=True)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        try:
            glTexParameterf(GL_TEXTURE_2D, 0x84FE,
                            min(8.0, float(glGetFloatv(0x84FF))))
        except Exception:
            pass
        TEXTURES["track"] = tex_id
    except Exception as exc:
        print("[ERROR] Cannot load track photo:", exc)
    glBindTexture(GL_TEXTURE_2D, 0)


def _draw_embankment(river_cut=None):
    """Untextured common ballast shoulders; custom and built-in rails share one profile."""
    inner_l = MAIN_DOWN_X - TRACK_TILE_WIDTH / 2.0
    inner_r = MAIN_UP_X + TRACK_TILE_WIDTH / 2.0
    foot, bottom = 0.55, -0.03
    rise = BALLAST_TOP_Y - bottom
    norm = math.hypot(rise, foot)
    nx, ny = rise / norm, foot / norm
    cuts = list(river_cut or [])
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    glColor3f(0.48, 0.44, 0.38)
    glBegin(GL_QUADS)
    off = current_scenery_offset()
    for lo, hi in _free_segments(TRACK_Z_MIN, TRACK_Z_MAX, cuts):
        za = lo
        while za < hi:
            zb = min(hi, za + 6.0)
            start_x = _mainline_offset(progress_m - (za + off) * SCENE_METERS_PER_UNIT)
            end_x = _mainline_offset(progress_m - (zb + off) * SCENE_METERS_PER_UNIT)
            for sign, edge in ((1.0, inner_r), (-1.0, inner_l)):
                glNormal3f(sign * nx, ny, 0.0)
                glVertex3f(edge + start_x, BALLAST_TOP_Y, za)
                glVertex3f(edge + start_x + sign * foot, bottom, za)
                glVertex3f(edge + end_x + sign * foot, bottom, zb)
                glVertex3f(edge + end_x, BALLAST_TOP_Y, zb)
            za = zb
    glEnd()
    shader_uniform("uUseTexture", 0)


def _draw_track_chunk_at(center_x, center_z, yaw_deg=0.0, lists=None):
    """Draw one standardized, untextured V9 track chunk at any centreline tangent."""
    global CUSTOM_TRACK_CHUNK_LISTS
    if lists is None:
        if CUSTOM_TRACK_CHUNK_LISTS is None:
            CUSTOM_TRACK_CHUNK_LISTS = _build_single_track_chunk_lists()
        lists = CUSTOM_TRACK_CHUNK_LISTS
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    glPushMatrix()
    glTranslatef(float(center_x), 0.0, float(center_z))
    if abs(yaw_deg) > 1e-5:
        glRotatef(float(yaw_deg), 0.0, 1.0, 0.0)
    for display_list in lists:
        glCallList(display_list)
    glPopMatrix()


def _draw_box_track_line(center_x):
    """Render an entire straight line by reusing the same chunk used by sidings."""
    half_chunk = YARD_TRACK_CHUNK_LENGTH * 0.5
    start = math.floor(TRACK_Z_MIN / YARD_TRACK_CHUNK_LENGTH) * YARD_TRACK_CHUNK_LENGTH
    end = TRACK_Z_MAX + YARD_TRACK_CHUNK_LENGTH
    z = start + half_chunk
    while z < end:
        _draw_track_chunk_at(center_x, z)
        z += YARD_TRACK_CHUNK_LENGTH


def railway():
    """Render the same stock alignment used by train motion and the Builder."""
    off = current_scenery_offset()
    _draw_embankment(_river_cuts_local(off))
    for x in (MAIN_UP_X, MAIN_DOWN_X):
        previous = -800.0
        for start, middle, end, shift in (*MAINLINE_BENDS,
                                         (GIZA_DIST_M + 800, GIZA_DIST_M + 800,
                                          GIZA_DIST_M + 800, 0.0)):
            lo = max(previous, progress_m - TRACK_Z_MAX * SCENE_METERS_PER_UNIT)
            first = previous + max(0, math.floor((lo - previous) / 160.0)) * 160.0
            last = min(start, progress_m - TRACK_Z_MIN * SCENE_METERS_PER_UNIT + 160.0)
            for a in range(int(first), math.ceil(last), 160):
                _builder_draw_3d_track_item({"type": "track", "style": "straight",
                                             "p0": (x, a), "p1": (x, min(a + 160, start))}, off)
            if start < end:
                for a, b, xa, xb in ((start, middle, x, x + shift), (middle, end, x + shift, x)):
                    _builder_draw_3d_track_item({"type": "track", "style": "curve",
                                                 "p0": (xa, a), "p1": (xb, b)}, off)
            previous = end


def platform_at(z, length=23, x_center=4.25, edge_x=2.63, *, width=3.25, second_edge=None):
    box(x_center, .22, z, width, .44, length, (.9, .9, .9), 'concrete')
    box(edge_x, .46, z, .12, .06, length, (.96, .72, .10))
    if second_edge is not None:
        box(second_edge, .46, z, .12, .06, length, (.96, .72, .10))
    for zz in np.arange(z - length / 2 + 1, z + length / 2, 1.2):
        box(edge_x + 0.22, .48, float(zz), .18, .025, .32, (.86, .78, .56))


def draw_ramses_station(z):
    _station_side_geometry(z, "ramses", 46, side_sign=1)
    _station_side_geometry(z, "ramses", 46, side_sign=-1)


def draw_bashtil_station(z):
    _station_side_geometry(z, "bashtil", 46, side_sign=1)
    _station_side_geometry(z, "bashtil", 46, side_sign=-1)


def draw_giza_station(z):
    _station_side_geometry(z, "giza", 46, side_sign=1)
    _station_side_geometry(z, "giza", 46, side_sign=-1)


def current_scenery_offset():
    return (progress_m / SCENE_METERS_PER_UNIT) % SCENERY_LOOP_LENGTH


def draw_stations():
    metres_per_unit = SCENE_METERS_PER_UNIT
    ramses_z = (progress_m - RAMSES_DIST_M) / metres_per_unit
    bashtil_z = (progress_m - BASHTIL_DIST_M) / metres_per_unit
    giza_z = (progress_m - GIZA_DIST_M) / metres_per_unit
    if abs(progress_m - RAMSES_DIST_M) <= 800:
        draw_ramses_station(ramses_z)
        draw_station_hall(ramses_z, "ramses")
    if abs(progress_m - BASHTIL_DIST_M) <= 1000:
        draw_bashtil_station(bashtil_z)
        draw_station_hall(bashtil_z, "bashtil")
    if abs(progress_m - GIZA_DIST_M) <= 1000:
        draw_giza_station(giza_z)
        draw_station_hall(giza_z, "giza")


