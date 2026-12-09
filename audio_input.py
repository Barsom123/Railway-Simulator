"""Route map, audio creation, mouse callbacks, and common shader controls.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def load_route_map():
    global MAP_TEXTURE
    path = ASSETS / "egypt_route_map.png"
    if not path.exists():
        return
    image = Image.open(path).convert("RGB").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    tex = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, tex)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, image.width, image.height, 0, GL_RGB, GL_UNSIGNED_BYTE, image.tobytes())
    MAP_TEXTURE = tex


def draw_map_hud(width, height):
    if not map_visible or MAP_TEXTURE is None:
        return
    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, width, 0, height, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    shader_uniform("uLighting", 0)
    shader_uniform("uFog", 0)
    shader_uniform("uUseTexture", 1)
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, MAP_TEXTURE)
    glColor3f(1, 1, 1)
    x, y, w, h = 18, 18, 270, 185
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(x, y)
    glTexCoord2f(1, 0); glVertex2f(x + w, y)
    glTexCoord2f(1, 1); glVertex2f(x + w, y + h)
    glTexCoord2f(0, 1); glVertex2f(x, y + h)
    glEnd()
    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    p0 = (x + w * xy_map[0][0], y + h * xy_map[0][1])
    p1 = (x + w * xy_map[1][0], y + h * xy_map[1][1])
    p2 = (x + w * xy_map[2][0], y + h * xy_map[2][1])
    if progress_m <= BASHTIL_DIST_M:
        t = max(0.0, min(1.0, progress_m / BASHTIL_DIST_M))
        px = p0[0] * (1 - t) + p1[0] * t
        py = p0[1] * (1 - t) + p1[1] * t
    else:
        t = max(0.0, min(1.0, (progress_m - BASHTIL_DIST_M) / (GIZA_DIST_M - BASHTIL_DIST_M)))
        px = p1[0] * (1 - t) + p2[0] * t
        py = p1[1] * (1 - t) + p2[1] * t
    glColor3f(1.0, .22, .08)
    glPointSize(11)
    glBegin(GL_POINTS)
    glVertex2f(px, py)
    glEnd()
    glEnable(GL_LIGHTING)
    glEnable(GL_DEPTH_TEST)
    shader_uniform("uLighting", 1)
    shader_uniform("uFog", 1)
    glMatrixMode(GL_MODELVIEW)
    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)


def make_wheel_rail_sound(reference_speed_kmh):
    sample_rate = 22050
    duration = 2.0
    count = int(sample_rate * duration)
    rng = random.Random(int(reference_speed_kmh * 17))
    speed_mps = max(5.0, (reference_speed_kmh / 3.6) * SPEED_DISTANCE_SCALE)
    clack_period = 18.0 / speed_mps
    clack_centres = []
    t = 0.0
    while t < duration:
        clack_centres.append(int(t * sample_rate))
        t += clack_period

    frames = bytearray()
    for i in range(count):
        t = i / sample_rate
        rumble = (0.12 * math.sin(2.0 * math.pi * 48.0 * t)
                  + 0.055 * math.sin(2.0 * math.pi * 93.0 * t))
        noise = (rng.random() * 2.0 - 1.0) * 0.035
        clack = 0.0
        for centre in clack_centres:
            delta = i - centre
            if 0 <= delta < int(0.045 * sample_rate):
                envelope = math.exp(-delta / (0.008 * sample_rate))
                clack += envelope * (0.42 * math.sin(2 * math.pi * 780 * t)
                                     + 0.18 * math.sin(2 * math.pi * 1250 * t))
        sample = max(-0.85, min(0.85, rumble + noise + clack))
        edge = min(1.0, i / 220.0, (count - 1 - i) / 220.0)
        sample *= max(0.0, edge)
        value = int(sample * 32767)
        frames.extend(struct.pack("<hh", value, value))
    return pygame.mixer.Sound(buffer=bytes(frames))


def make_train_horn_sound():
    """Create a short, layered railway horn when assets/horn.wav is not supplied."""
    if not AUDIO_OK:
        return None
    sample_rate, duration = 22050, 2.1
    frames = bytearray()
    count = int(sample_rate * duration)
    for i in range(count):
        t = i / sample_rate
        attack = min(1.0, t / 0.12)
        release = min(1.0, max(0.0, (duration - t) / 0.38))
        pulse = 0.78 if t < 1.45 else 0.0
        env = attack * release * pulse
        tone = (0.42 * math.sin(2.0 * math.pi * 392.0 * t)
                + 0.34 * math.sin(2.0 * math.pi * 494.0 * t)
                + 0.20 * math.sin(2.0 * math.pi * 587.3 * t))
        sample = max(-0.95, min(0.95, tone * env * 0.82))
        value = int(sample * 32767)
        frames.extend(struct.pack("<hh", value, value))
    return pygame.mixer.Sound(buffer=bytes(frames))


def init_audio():
    global horn, engine, wheel_sound_bank, bridge_sound
    if not AUDIO_OK:
        return
    try:
        pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=512)
        if (ASSETS / "horn.wav").exists():
            horn = pygame.mixer.Sound(str(ASSETS / "horn.wav"))
        else:
            horn = make_train_horn_sound()
        if horn is not None:
            horn.set_volume(0.72)
        if (ASSETS / "engine.wav").exists():
            engine = pygame.mixer.Sound(str(ASSETS / "engine.wav"))
            engine.set_volume(.18)
        bridge_candidates = (
            ASSETS / "train_pridge.wav",
            ASSETS / "train_bridge.wav",
            ASSETS / "train_pridge.ogg",
            ASSETS / "train_bridge.ogg",
        )
        bridge_file = next((f for f in bridge_candidates if f.exists()), None)
        if bridge_file is not None:
            bridge_sound = pygame.mixer.Sound(str(bridge_file))
            bridge_sound.set_volume(0.85)
        wheel_sound_bank = {
            band: make_wheel_rail_sound(band) for band in (40, 80, 120, 160, 200, 220)
        }
    except Exception as e:
        print("Audio disabled:", e)


def mouse_button_callback(window, button, action, mods):
    global camera_dragging, mouse_last_x, mouse_last_y
    global BUILDER_PAN_ACTIVE, BUILDER_LAST_MOUSE, BUILDER_PENDING_START
    global BUILDER_AUTOSAVE_MESSAGE, BUILDER_ORBIT_ACTIVE, BUILDER_BRIDGE_DRAFT, BUILDER_CITY_SNAPPED

    if BUILDER_MODE:
        if button == glfw.MOUSE_BUTTON_LEFT and action == glfw.PRESS:
            xpos, ypos = glfw.get_cursor_pos(window)
            _builder_add_click(window, xpos, ypos)
            return
        if button == glfw.MOUSE_BUTTON_RIGHT and action == glfw.PRESS:
            if BUILDER_BRIDGE_DRAFT is not None:
                BUILDER_BRIDGE_DRAFT = None
                BUILDER_AUTOSAVE_MESSAGE = "Bridge edit cancelled"
                return
            BUILDER_PENDING_START = None
            BUILDER_CITY_SNAPPED = False
            BUILDER_AUTOSAVE_MESSAGE = "Pending segment cancelled"
            return
        if button == glfw.MOUSE_BUTTON_MIDDLE:
            if action == glfw.PRESS:
                BUILDER_PAN_ACTIVE = True
                BUILDER_ORBIT_ACTIVE = BUILDER_3D_ENABLED and bool(mods & glfw.MOD_SHIFT)
                BUILDER_LAST_MOUSE = glfw.get_cursor_pos(window)
            elif action == glfw.RELEASE:
                BUILDER_PAN_ACTIVE = False
                BUILDER_ORBIT_ACTIVE = False
            return
        return

    if button != glfw.MOUSE_BUTTON_RIGHT:
        return

    if action == glfw.PRESS:
        camera_dragging = True
        glfw.set_input_mode(window, glfw.CURSOR, glfw.CURSOR_DISABLED)
        mouse_last_x, mouse_last_y = glfw.get_cursor_pos(window)
    elif action == glfw.RELEASE:
        camera_dragging = False
        glfw.set_input_mode(window, glfw.CURSOR, glfw.CURSOR_NORMAL)


def cursor_position_callback(window, xpos, ypos):
    global camera_yaw, camera_pitch, mouse_last_x, mouse_last_y
    global BUILDER_CURSOR, BUILDER_LAST_MOUSE, BUILDER_CENTER_X, BUILDER_CENTER_CHAINAGE_M
    global BUILDER_YAW, BUILDER_PITCH
    if BUILDER_MODE:
        ww, wh = glfw.get_window_size(window)
        fbw, fbh = glfw.get_framebuffer_size(window)
        if ww > 0 and wh > 0 and fbw > 0 and fbh > 0:
            sx, sy = fbw / ww, fbh / wh
            BUILDER_CURSOR = (xpos * sx, ypos * sy)
            if BUILDER_PAN_ACTIVE:
                dx = (xpos - BUILDER_LAST_MOUSE[0]) * sx
                dy = (ypos - BUILDER_LAST_MOUSE[1]) * sy
                BUILDER_LAST_MOUSE = (xpos, ypos)
                if BUILDER_ORBIT_ACTIVE:
                    BUILDER_YAW = (BUILDER_YAW + dx * 0.24) % 360.0
                    BUILDER_PITCH = max(30.0, min(82.0, BUILDER_PITCH + dy * 0.20))
                else:
                    wx, dm = _builder_ground_delta(dx, dy, fbw, fbh)
                    BUILDER_CENTER_X -= wx
                    BUILDER_CENTER_CHAINAGE_M = max(0.0, min(GIZA_DIST_M, BUILDER_CENTER_CHAINAGE_M - dm))
        return
    if not camera_dragging:
        return
    dx = xpos - mouse_last_x
    dy = ypos - mouse_last_y
    mouse_last_x = xpos
    mouse_last_y = ypos
    camera_yaw += dx * MOUSE_SENSITIVITY
    camera_pitch -= dy * MOUSE_SENSITIVITY
    if camera_mode == 4:
        camera_yaw = _clamp(camera_yaw, -CAB_YAW_LIMIT, CAB_YAW_LIMIT)
        camera_pitch = _clamp(camera_pitch, -CAB_PITCH_LIMIT, CAB_PITCH_LIMIT)
    else:
        camera_pitch = _clamp(camera_pitch, -CAMERA_PITCH_LIMIT, CAMERA_PITCH_LIMIT)


