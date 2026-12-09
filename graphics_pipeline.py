"""GLSL programs, lighting modes, and image/texture uploads.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _compile_shader(shader_type, source):
    shader = glCreateShader(shader_type)
    glShaderSource(shader, source)
    glCompileShader(shader)
    if not glGetShaderiv(shader, GL_COMPILE_STATUS):
        log = glGetShaderInfoLog(shader).decode("utf-8", "replace")
        raise RuntimeError("GLSL shader compilation failed:\n" + log)
    return shader


def init_shader_pipeline():
    global SHADER_PROGRAM, WHITE_TEXTURE, SHADER_UNIFORMS
    vs = _compile_shader(GL_VERTEX_SHADER, VERTEX_SHADER)
    fs = _compile_shader(GL_FRAGMENT_SHADER, FRAGMENT_SHADER)
    program = glCreateProgram()
    glAttachShader(program, vs)
    glAttachShader(program, fs)
    glLinkProgram(program)
    if not glGetProgramiv(program, GL_LINK_STATUS):
        log = glGetProgramInfoLog(program).decode("utf-8", "replace")
        raise RuntimeError("GLSL shader link failed:\n" + log)
    glDeleteShader(vs)
    glDeleteShader(fs)
    SHADER_PROGRAM = program
    glUseProgram(program)
    for name in ("uDiffuse", "uUseTexture", "uLighting", "uFog", "uAlphaTest",
                 "uNightMode", "uHeadlightPower", "uLocoPos", "uHeadlightDir",
                 "uLightDirection", "uFogColor"):
        SHADER_UNIFORMS[name] = glGetUniformLocation(program, name)
    glUniform1i(SHADER_UNIFORMS["uDiffuse"], 0)
    glUniform3f(SHADER_UNIFORMS["uLightDirection"], -0.35, 0.82, 0.44)
    glUniform3f(SHADER_UNIFORMS["uHeadlightDir"], 0.0, 0.0, -1.0)
    glUniform3f(SHADER_UNIFORMS["uFogColor"], *DAY_SKY_COLOR)
    glUniform1i(SHADER_UNIFORMS["uLighting"], 1)
    glUniform1i(SHADER_UNIFORMS["uFog"], 1)
    glUniform1i(SHADER_UNIFORMS["uAlphaTest"], 0)
    glUniform1i(SHADER_UNIFORMS["uNightMode"], 0)
    glUniform1f(SHADER_UNIFORMS["uHeadlightPower"], 1.0)
    glUniform3f(SHADER_UNIFORMS["uLocoPos"], 0.0, 1.55, -2.6)

    WHITE_TEXTURE = glGenTextures(1)
    glActiveTexture(GL_TEXTURE0)
    glBindTexture(GL_TEXTURE_2D, WHITE_TEXTURE)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 1, 1, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, bytes((255, 255, 255, 255)))
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glUseProgram(0)


def apply_lighting_mode():
    if night_mode:
        glClearColor(0.025, 0.035, 0.085, 1.0)
        glLightfv(GL_LIGHT0, GL_DIFFUSE, (GLfloat * 4)(0.48, 0.54, 0.70, 1.0))
        glLightModelfv(GL_LIGHT_MODEL_AMBIENT, (GLfloat * 4)(0.24, 0.27, 0.34, 1.0))
        shader_uniform("uNightMode", 1)
        shader_uniform("uFogColor", (0.045, 0.060, 0.095))
        shader_uniform("uHeadlightPower", 1.0)
    else:
        glClearColor(*DAY_SKY_COLOR, 1.0)
        glLightfv(GL_LIGHT0, GL_DIFFUSE, (GLfloat * 4)(1.0, 1.0, 0.96, 1.0))
        glLightModelfv(GL_LIGHT_MODEL_AMBIENT, (GLfloat * 4)(0.46, 0.46, 0.44, 1.0))
        shader_uniform("uNightMode", 0)
        shader_uniform("uFogColor", DAY_SKY_COLOR)
        shader_uniform("uHeadlightPower", 0.22)


def _upload_pil_rgb(image, wrap_mode=GL_CLAMP_TO_EDGE, nearest=False, mipmaps=False):
    upright = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_mode)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_mode)
    if nearest:
        min_filter = mag_filter = GL_NEAREST
    elif mipmaps:
        min_filter, mag_filter = GL_LINEAR_MIPMAP_LINEAR, GL_LINEAR
    else:
        min_filter = mag_filter = GL_LINEAR
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, min_filter)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, mag_filter)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, upright.width, upright.height, 0,
                 GL_RGB, GL_UNSIGNED_BYTE, upright.tobytes())
    if mipmaps:
        glGenerateMipmap(GL_TEXTURE_2D)
    return tex_id


def _upload_pil_rgba(image):
    upright = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    tex_id = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex_id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, upright.width, upright.height, 0,
                 GL_RGBA, GL_UNSIGNED_BYTE, upright.tobytes())
    return tex_id


def create_station_sign_textures():
    stations = {
        "ramses": ("RAMSES STATION", "CAIRO TERMINAL  •  0.0 KM"),
        "bashtil": ("BASHTIL STATION", "UPPER EGYPT HUB  •  5.9 KM"),
        "giza": ("GIZA STATION", "TERMINUS  •  13.0 KM"),
    }
    try:
        title_font = ImageFont.truetype("arialbd.ttf", 52)
        sub_font = ImageFont.truetype("arial.ttf", 24)
    except Exception:
        title_font = ImageFont.load_default()
        sub_font = title_font

    for key, (title, subtitle) in stations.items():
        w, h = 640, 192
        img = Image.new("RGB", (w, h), (16, 36, 68))
        draw = ImageDraw.Draw(img)
        draw.rectangle((6, 6, w - 7, h - 7), outline=(245, 185, 55), width=6)
        draw.rectangle((16, 16, w - 17, h - 17), outline=(220, 230, 240), width=2)
        draw.text((34, 34), title, font=title_font, fill=(255, 255, 255))
        draw.text((36, 118), subtitle, font=sub_font, fill=(255, 200, 75))
        STATION_SIGN_TEXTURES[key] = _upload_pil_rgb(img)

    outfits = [
        ((42, 78, 128), (225, 180, 145), (30, 35, 45)),
        ((145, 62, 52), (210, 165, 130), (50, 55, 65)),
        ((235, 228, 210), (195, 150, 118), (40, 45, 55)),
        ((55, 115, 85), (220, 175, 140), (35, 40, 50)),
    ]
    for coat_rgb, skin_rgb, pants_rgb in outfits:
        w, h = 128, 256
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((46, 16, 82, 52), fill=skin_rgb + (255,), outline=(20, 20, 20, 255), width=2)
        d.pieslice((46, 14, 82, 36), 180, 360, fill=(25, 22, 20, 255))
        d.rounded_rectangle((36, 54, 92, 145), radius=10, fill=coat_rgb + (255,), outline=(20, 20, 20, 255), width=2)
        d.rounded_rectangle((20, 58, 35, 132), radius=6, fill=coat_rgb + (255,))
        d.rounded_rectangle((93, 58, 108, 132), radius=6, fill=coat_rgb + (255,))
        d.rectangle((40, 145, 60, 244), fill=pants_rgb + (255,))
        d.rectangle((68, 145, 88, 244), fill=pants_rgb + (255,))
        PEOPLE_TEXTURES.append(_upload_pil_rgba(img))

    glBindTexture(GL_TEXTURE_2D, 0)


def load_textures():
    for name in ("grass", "wood", "gravel", "metal", "concrete", "redpaint",
                 "bluepaint", "roof", "bark", "leaves", "glass", "gold"):
        path = ASSETS / f"{name}.png"
        if not path.exists():
            continue
        image = Image.open(path).convert("RGB").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        data = image.tobytes()
        tex_id = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, image.width, image.height, 0,
                     GL_RGB, GL_UNSIGNED_BYTE, data)
        glGenerateMipmap(GL_TEXTURE_2D)
        TEXTURES[name] = tex_id
    glBindTexture(GL_TEXTURE_2D, 0)
    # Railway geometry intentionally uses one shared untextured profile;
    # world, vehicle and building textures remain enabled.
    create_world_textures()
    _load_car_palette()
    create_station_sign_textures()


def _load_car_palette():
    global CAR_PALETTE_TEXTURE
    palette_path = ASSETS / "texture-palette.png"
    if palette_path.exists():
        CAR_PALETTE_TEXTURE = _upload_pil_rgb(
            Image.open(palette_path).convert("RGB"), GL_CLAMP_TO_EDGE, nearest=True)
        glBindTexture(GL_TEXTURE_2D, 0)


