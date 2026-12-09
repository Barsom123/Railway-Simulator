"""Shared consist rendering, coach/loco models, wheel alignment, and train visuals.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _wheel_geometry(r):
    glTranslatef(0, 0, -0.10)
    color((0.31, 0.33, 0.35))
    gluCylinder(quadric, r, r, 0.20, 32, 2)
    gluDisk(quadric, 0, r, 32, 1)
    glTranslatef(0, 0, 0.20)
    gluDisk(quadric, 0, r, 32, 1)
    color((0.55, 0.57, 0.58))
    glLineWidth(3)
    glBegin(GL_LINES)
    for i in range(10):
        a = i * math.pi / 5
        glVertex3f(0, 0, 0.004)
        glVertex3f(math.cos(a) * r * .82, math.sin(a) * r * .82, 0.004)
    glEnd()
    glTranslatef(0, 0, 0.008)
    color(GOLD)
    gluDisk(quadric, 0, r * .19, 20, 1)


def wheel(x, y, z, r, angle, outward=1):
    lst = WHEEL_LISTS.get(r)
    if lst is None:
        lst = WHEEL_LISTS[r] = compile_static(_wheel_geometry, r)
    glPushMatrix()
    glTranslatef(x, y, z)
    glRotatef(90.0 * outward, 0, 1, 0)
    glRotatef(-angle * outward, 0, 0, 1)
    glCallList(lst)
    glPopMatrix()


def _side_quad(sgn, x, y0, y1, z0, z1, tex, flip_for_negative=True):
    glColor3f(1.0, 1.0, 1.0)
    glBindTexture(GL_TEXTURE_2D, _tex_id(tex))
    glBegin(GL_QUADS)
    glNormal3f(sgn, 0.0, 0.0)
    ua, ub = (0.0, 1.0) if (sgn > 0 or not flip_for_negative) else (1.0, 0.0)
    glTexCoord2f(ua, 0.0); glVertex3f(sgn * x, y0, z0)
    glTexCoord2f(ub, 0.0); glVertex3f(sgn * x, y0, z1)
    glTexCoord2f(ub, 1.0); glVertex3f(sgn * x, y1, z1)
    glTexCoord2f(ua, 1.0); glVertex3f(sgn * x, y1, z0)
    glEnd()


def _build_coach_body():
    tex_box(0, 1.60, 0, 2.35, 1.72, 4.65, (0.93, 0.91, 0.86), None)
    for sgn in (-1, 1):
        _side_quad(sgn, 1.1775, 0.74, 2.46, -2.325, 2.325, "coach_side")
    tex_box(0, 2.50, 0, 2.28, 0.16, 4.55, (0.88, 0.89, 0.90), "train_roof", 1.5)
    for zz in (-1.3, 1.3):
        tex_box(0, 2.70, zz, 1.1, 0.24, 0.8, (0.78, 0.80, 0.82), "train_roof", 1.5)
    tex_box(0, 0.78, 0, 2.42, 0.18, 4.75, BLACK, None)
    for zz in (-2.34, 2.34):
        tex_box(0, 1.55, zz, .72, 1.2, .06, (0.17, 0.18, 0.20), None)
    for sgn in (-1, 1):
        for zz in (-1.03, 1.03):
            tex_box(sgn * 0.53, 0.61, zz, 0.12, 0.12, 1.10, (0.12, 0.12, 0.14), "metal", 2.0)


def _build_loco_body():
    body, silver = (0.10, 0.25, 0.40), (0.72, 0.74, 0.76)
    z = 0.0
    tex_box(0, 1.48, z - 0.10, 2.72, 1.72, 4.45, body, None)
    for sgn in (-1, 1):
        _side_quad(sgn, 1.364, 0.62, 2.34, z - 2.325, z + 2.125, "loco_side")
    tex_box(0, 2.62, z + 1.42, 2.62, 0.34, 1.6, body, None)
    tex_box(0, 2.30, z + 1.92, 2.54, 0.30, 0.50, (0.07, 0.15, 0.24), None)
    tex_box(0, 1.70, z + 2.13, 2.68, 1.35, 0.34, body, None)
    for k, xx in enumerate((-0.86, 0.0, 0.86)):
        tex_box(xx, 2.30, z + 2.315, 0.74 if k != 1 else 0.58, 0.62, 0.035, (0.12, 0.29, 0.38), "glass", 2.0)
    tex_box(0, 2.50, z - 0.35, 2.55, 0.30, 2.8, (0.62, 0.64, 0.66), "train_roof", 1.5)
    tex_box(0, 0.82, z + 2.23, 2.60, 0.26, 0.18, (0.26, 0.28, 0.30), "metal", 2.0)
    tex_box(0, 0.65, z - 2.40, 0.40, 0.24, 0.38, (0.2, 0.2, 0.22), "metal", 2.0)
    tex_box(0, 0.65, z + 2.43, 0.40, 0.24, 0.40, (0.2, 0.2, 0.22), "metal", 2.0)
    for sgn in (-1, 1):
        tex_box(sgn * 1.20, 0.82, z - 0.65, 0.30, 0.55, 3.15, (0.12, 0.12, 0.14), "metal", 2.0)
        tex_box(sgn * 0.52, 0.60, z + 1.1, 0.16, 0.20, 2.6, (0.12, 0.12, 0.14), "metal", 2.0)
        tex_box(sgn * 0.52, 0.60, z - 1.1, 0.16, 0.20, 2.6, (0.12, 0.12, 0.14), "metal", 2.0)
        tex_box(sgn * 0.5, 2.95, z - 0.4, 0.5, 0.5, 0.5, silver, "metal", 2.0)
    for sgn in (-1, 1):
        sphere(sgn * LOCO_LAMP_X, LOCO_LAMP_Y, z + LOCO_LAMP_Z, 0.19, (1.0, 0.90, 0.62), 12, 8)
    for zz in (-1.4, 0.0, 1.0):
        glPushMatrix()
        glTranslatef(0, 2.78, z + zz)
        glRotatef(-90, 1, 0, 0)
        color((0.45, 0.46, 0.48))
        gluCylinder(quadric, 0.34, 0.34, 0.16, 16, 1)
        gluDisk(quadric, 0, 0.34, 16, 1)
        glPopMatrix()


def _build_gangway():
    tex_box(0, 1.55, 0, 1.72, 1.40, 1.1, (0.18, 0.19, 0.20), None)
    for z in (-0.45, -0.22, 0.0, 0.22, 0.45):
        tex_box(0, 1.55, z, 1.80, 1.46, 0.065, (0.34, 0.35, 0.37), None)
    tex_box(0, 0.95, 0, 1.7, 0.12, 1.1, (0.20, 0.20, 0.22), "metal", 2.0)


def _train_list(name):
    lst = TRAIN_LISTS.get(name)
    if lst is None:
        lst = TRAIN_LISTS[name] = compile_static({
            "coach": _build_coach_body,
            "loco": _build_loco_body,
            "gangway": _build_gangway,
        }[name])
    return lst


def _body_transform(scale=1.0):
    glTranslatef(vib_lat * scale, BALLAST_TOP_Y + vib_y * scale, 0.0)
    glRotatef(vib_r * scale, 0.0, 0.0, 1.0)
    glTranslatef(0.0, -BALLAST_TOP_Y, 0.0)


def _vehicles_state(on):
    if on:
        glUseProgram(SHADER_PROGRAM)
        glActiveTexture(GL_TEXTURE0)
        glEnable(GL_TEXTURE_2D)
        shader_uniform("uLighting", 1)
        shader_uniform("uFog", 0)
    else:
        shader_uniform("uUseTexture", 0)
        shader_uniform("uFog", 1)
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)


def draw_obj_vehicle(name, x, y, z, scale=1.0, facing=1, yaw=0.0, state=True):
    model = CAR_MODELS.get(name)
    if model is None or SHADER_PROGRAM is None:
        return
    if state:
        _vehicles_state(True)
    glPushMatrix()
    glTranslatef(x, y, z)
    if facing < 0:
        glRotatef(180.0, 0.0, 1.0, 0.0)
    if yaw:
        glRotatef(yaw, 0.0, 1.0, 0.0)
    if scale != 1.0:
        glScalef(scale, scale, scale)
    for display_list, texture, rgba in model.parts:
        if texture is not None:
            glBindTexture(GL_TEXTURE_2D, texture)
            shader_uniform("uUseTexture", 1)
            glColor4f(1.0, 1.0, 1.0, 1.0)
        else:
            glBindTexture(GL_TEXTURE_2D, WHITE_TEXTURE or 0)
            shader_uniform("uUseTexture", 0)
            glColor4f(*rgba)
        glCallList(display_list)
    glPopMatrix()
    if state:
        _vehicles_state(False)


def draw_headlight_beams(loco):
    """Soft forward-facing headlight beams, with a slight downward pitch."""
    beam_alpha = 0.20 if night_mode else 0.035
    beam_len = 48.0 if night_mode else 22.0
    radius_end = 5.6 if night_mode else 2.8
    shader_uniform("uLighting", 0)
    shader_uniform("uUseTexture", 0)
    glDisable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)
    glDepthMask(GL_FALSE)
    glPushMatrix()
    glTranslatef(loco["body_x"], LOCO_MESH_HEIGHT, loco["body_z"])
    glRotatef(loco["body_heading_deg"], 0.0, 1.0, 0.0)
    for hx in (-LOCO_LAMP_X, LOCO_LAMP_X):
        glPushMatrix()
        glTranslatef(hx, LOCO_LAMP_Y, LOCO_LAMP_Z * loco["render_scale_z"])
        glRotatef(math.degrees(math.atan(LOCO_BEAM_DROP)), 1.0, 0.0, 0.0)
        glBegin(GL_TRIANGLE_FAN)
        glColor4f(1.0, 0.94, 0.72, beam_alpha)
        glVertex3f(0.0, 0.0, 0.0)
        for i in range(25):
            ang = 2.0 * math.pi * i / 24.0
            glColor4f(1.0, 0.88, 0.58, 0.0)
            glVertex3f(math.cos(ang) * radius_end, math.sin(ang) * radius_end, beam_len)
        glEnd()
        glPopMatrix()
    glPopMatrix()
    glDepthMask(GL_TRUE)
    glDisable(GL_BLEND)
    shader_uniform("uLighting", 1)


def _draw_consist_wheels(center_x, center_z, heading_deg, loco=False):
    """Place both wheelsets in the same local frame as the corresponding car body."""
    glPushMatrix()
    glTranslatef(center_x, 0.0, center_z)
    glRotatef(heading_deg, 0.0, 1.0, 0.0)
    if loco:
        for side in (-1, 1):
            for zz in WHEEL_ZS:
                wheel(side * WHEEL_TRACK_X, 0.66, zz, 0.39, wheel_rotation, outward=side)
    else:
        for side in (-1, 1):
            for zz in WHEEL_ZS:
                wheel(side * WHEEL_TRACK_X, 0.65, zz, 0.38, wheel_rotation, outward=side)
    glPopMatrix()


def _draw_oncoming_open_doors(door_fraction):
    """Draw two sliding leaves on the platform side of a D-101 coach."""
    if door_fraction <= 0.02:
        return
    opening = _clamp(door_fraction, 0.0, 1.0)
    # Coach side is local -X; the dark aperture is exposed as the leaves slide away.
    box(-1.405, 1.48, 0.0, 0.055, 1.72, 1.12, (0.025, 0.035, 0.045), None)
    slide = 0.43 * opening
    for sign in (-1.0, 1.0):
        box(-1.455, 1.48, sign * (0.28 + slide), 0.085, 1.62, 0.34,
            (0.63, 0.67, 0.70), 'metal')
        box(-1.505, 1.48, sign * (0.28 + slide), 0.035, 1.50, 0.035,
            (0.92, 0.72, 0.22), None)


def draw_oncoming_passenger_exchange(train, rel_z, coach_z, coach_x):
    """Animate passenger exchange for a particular scheduled train instance."""
    if train["state"] != "dwell" or train["door_fraction"] < 0.20:
        return
    total = max(0.1, train["dwell_total_s"])
    phase = _clamp(train["dwell_elapsed_s"] / total, 0.0, 1.0)
    for i in range(min(4, len(coach_z))):
        base_z = rel_z + coach_z[i] + (-0.6 if i % 2 == 0 else 0.6)
        train_x = coach_x[i]
        if phase < 0.48 and i < train["alighting"]:
            t = phase / 0.48
            px = train_x - 1.75 - 1.65 * t
        elif phase >= 0.55 and i < train["boarding"]:
            t = (phase - 0.55) / 0.45
            px = train_x - 3.40 + 1.65 * _clamp(t, 0.0, 1.0)
        else:
            continue
        draw_person_sprite(px, 0.45, base_z, variant_idx=i + (1 if phase >= 0.55 else 0))


def _build_bogie_frame(axle_spacing_m):
    """Compact, reusable two-axle bogie frame beneath the original V9 car mesh."""
    axle_span = float(axle_spacing_m) / SCENE_METERS_PER_UNIT
    frame_depth = axle_span + 0.24
    box(0.0, 0.55, 0.0, 1.02, 0.16, frame_depth, (0.16, 0.19, 0.22), "metal")
    for side in (-1.0, 1.0):
        box(side * 0.48, 0.53, 0.0, 0.16, 0.18, frame_depth + 0.12,
            (0.09, 0.11, 0.13), "metal")
        for axle_z in (-axle_span * 0.5, axle_span * 0.5):
            box(side * 0.70, 0.61, axle_z, 0.25, 0.30, 0.34,
                (0.24, 0.27, 0.30), "metal")
            box(side * 0.53, 0.77, axle_z, 0.18, 0.22, 0.22,
                (0.31, 0.34, 0.37), "metal")
    box(0.0, 0.39, 0.0, 1.05, 0.16, 0.46, (0.12, 0.14, 0.16), "metal")


def _bogie_list(axle_spacing_m):
    key = round(float(axle_spacing_m), 4)
    if key not in BOGIE_LISTS:
        BOGIE_LISTS[key] = compile_static(_build_bogie_frame, float(axle_spacing_m))
    return BOGIE_LISTS[key]


def _draw_running_gear(vehicle_pose):
    """Draw each bogie and wheelset at its own arc-length pose on the track."""
    radius = float(vehicle_pose["wheel_radius_m"])
    wheel_y = float(vehicle_pose["wheel_center_y"])
    axle_spacing = float(vehicle_pose["axle_spacing_m"])
    bogie_list = _bogie_list(axle_spacing)
    for bogie_pose in vehicle_pose["bogies"]:
        glPushMatrix()
        glTranslatef(bogie_pose["x"], 0.0, bogie_pose["z"])
        glRotatef(bogie_pose["yaw_deg"], 0.0, 1.0, 0.0)
        glCallList(bogie_list)
        glPopMatrix()
        for wheelset in bogie_pose["wheelsets"]:
            glPushMatrix()
            glTranslatef(wheelset["x"], 0.0, wheelset["z"])
            glRotatef(wheelset["yaw_deg"], 0.0, 1.0, 0.0)
            for side in (-1.0, 1.0):
                wheel(side * WHEEL_TRACK_X, wheel_y, 0.0, radius,
                      wheelset["wheel_angle_deg"], outward=side)
            glPopMatrix()


def _apply_body_dynamics(roll_rad, pitch_rad):
    """Apply small carbody roll/pitch about its sprung-mass centre."""
    glTranslatef(0.0, 1.25, 0.0)
    glRotatef(math.degrees(roll_rad), 0.0, 0.0, 1.0)
    glRotatef(math.degrees(pitch_rad), 1.0, 0.0, 0.0)
    glTranslatef(0.0, -1.25, 0.0)


def draw_train_consist_shared(loco_pose, coach_poses, gangway_poses, *,
                             show_loco=True, vibration=False, door_fraction=0.0,
                             vehicle_render_data=None):
    """Draw the original V9 detailed meshes using independently computed multibody poses."""
    coach_list = _train_list("coach")
    loco_list = _train_list("loco")
    gangway_list = _train_list("gangway")
    begin_textured()
    glColor3f(1.0, 1.0, 1.0)

    if vehicle_render_data:
        for index, pose in enumerate(vehicle_render_data):
            is_loco = pose["kind"] == "locomotive"
            if is_loco and (not show_loco or index != 0):
                continue
            glPushMatrix()
            glTranslatef(pose["body_x"], LOCO_MESH_HEIGHT, pose["body_z"])
            glRotatef(pose["body_heading_deg"], 0.0, 1.0, 0.0)
            # The V9 locomotive and coach meshes share a 4.65-scene-unit body
            # envelope. Match it to each vehicle's physical length so couplers,
            # bellows and visible body ends agree with the consist dynamics.
            glScalef(1.0, 1.0, pose["render_scale_z"])
            attitude_sign = 1.0 if is_loco else -1.0
            # Keep the exterior shell above its running gear under traction.
            _apply_body_dynamics(0.4 * attitude_sign * pose["roll_rad"],
                                 0.25 * attitude_sign * pose["pitch_rad"])
            glCallList(loco_list if is_loco else coach_list)
            if not is_loco and door_fraction > 0.02:
                _draw_oncoming_open_doors(door_fraction)
            glPopMatrix()

        for front, rear in zip(vehicle_render_data, vehicle_render_data[1:]):
            # Join the actual body ends in render space. Longitudinal scenery
            # compression changes their visible separation on sweeping curves.
            ends = []
            for car, sign in ((front, -1), (rear, 1)):
                yaw = math.radians(car["track_heading_deg"])
                half = sign * 2.325 * car["render_scale_z"]
                ends.append((car["body_x"] + half * math.sin(yaw),
                             car["body_z"] + half * math.cos(yaw)))
            (ax, az), (bx, bz) = ends
            gangway = {"x": (ax + bx) / 2, "z": (az + bz) / 2,
                       "yaw_deg": math.degrees(math.atan2(bx - ax, bz - az)),
                       "gap_scene": math.hypot(bx - ax, bz - az) + 0.10}
            glPushMatrix()
            glTranslatef(gangway["x"], 0.32, gangway["z"])
            glRotatef(gangway["yaw_deg"], 0.0, 1.0, 0.0)
            # The V9 bellows mesh is 1.1 scene units deep; scale it to the
            # actual drawgear gap rather than letting it overlap adjacent cars.
            glScalef(1.0, 1.0, max(0.025, gangway["gap_scene"] / 1.1))
            glCallList(gangway_list)
            glPopMatrix()
            glPushMatrix()
            glTranslatef(gangway["x"], 0.77, gangway["z"])
            glRotatef(gangway["yaw_deg"], 0.0, 1.0, 0.0)
            box(0.0, 0.0, 0.0, 0.20, 0.14, max(0.035, gangway["gap_scene"]),
                (0.22, 0.24, 0.26), "metal")
            glPopMatrix()

        for index, pose in enumerate(vehicle_render_data):
            if index == 0 and not show_loco:
                continue
            _draw_running_gear(pose)
    else:
        # Compatibility path for older callers. New player and timetable trains
        # always provide vehicle_render_data and use the multibody renderer above.
        if show_loco and loco_pose is not None:
            lx, lz, lh = loco_pose
            glPushMatrix()
            glTranslatef(lx, 0.0, lz)
            if vibration:
                _body_transform()
            glRotatef(lh, 0.0, 1.0, 0.0)
            glCallList(loco_list)
            glPopMatrix()
        for cx, cz, heading in coach_poses:
            glPushMatrix()
            glTranslatef(cx, 0.0, cz)
            if vibration:
                _body_transform()
            glRotatef(heading, 0.0, 1.0, 0.0)
            glCallList(coach_list)
            if door_fraction > 0.02:
                _draw_oncoming_open_doors(door_fraction)
            glPopMatrix()
        for gx, gz, heading in gangway_poses:
            glPushMatrix()
            glTranslatef(gx, 0.0, gz)
            if vibration:
                _body_transform()
            glRotatef(heading, 0.0, 1.0, 0.0)
            glCallList(gangway_list)
            glPopMatrix()
        if show_loco and loco_pose is not None:
            _draw_consist_wheels(*loco_pose, loco=True)
        for cx, cz, heading in coach_poses:
            _draw_consist_wheels(cx, cz, heading, loco=False)
    end_textured()

def _draw_one_service_train(train):
    direction = train["direction"]
    route_offset = lambda chainage: track_offset_for_train(train, chainage)
    rel_z = (progress_m - train["progress_m"]) / SCENE_METERS_PER_UNIT
    ai_owns_visible_bridge = any(_service_train_blocks_bridge(train, B["dist"], BRIDGE_SOUND_RANGE_M)
                                  for B in BRIDGES)
    if not (-330.0 <= rel_z <= 95.0) and not ai_owns_visible_bridge:
        return

    consist = get_consist_render_data(
        str(train.get("train_id", train.get("service_id", "AI"))),
        float(train["progress_m"]), direction, route_offset, progress_m, train)
    vehicles = consist["vehicles"]
    loco = vehicles[0]
    coach_poses = vehicles[1:]
    coach_z = [pose["z"] - rel_z for pose in coach_poses]
    coach_x = [pose["x"] for pose in coach_poses]
    draw_train_consist_shared(
        (loco["x"], loco["z"], loco["body_heading_deg"]),
        [(p["x"], p["z"], p["body_heading_deg"]) for p in coach_poses],
        consist["gangways"], show_loco=True, vibration=False,
        door_fraction=train["door_fraction"] if train["state"] == "dwell" else 0.0,
        vehicle_render_data=vehicles)
    draw_oncoming_passenger_exchange(train, rel_z, coach_z, coach_x)


def draw_oncoming_train():
    """Render every active timetable service through the same consist pose engine."""
    for train in AI_FLEET:
        if train.get("active", False):
            _draw_one_service_train(train)


def draw_train(consist):
    show_loco = camera_mode != 4
    vehicles = consist["vehicles"]
    loco = vehicles[0]
    coach_poses = vehicles[1:]
    draw_train_consist_shared(
        (loco["x"], loco["z"], loco["body_heading_deg"]),
        [(p["x"], p["z"], p["body_heading_deg"]) for p in coach_poses],
        consist["gangways"], show_loco=show_loco, vibration=True,
        door_fraction=0.0, vehicle_render_data=vehicles)
    draw_headlight_beams(loco)
    if camera_mode == 4:
        draw_cab_interior(loco)


def draw_cab_interior(loco):
    glPushMatrix()
    glTranslatef(loco["body_x"], 0.0, loco["body_z"])
    glRotatef(loco["body_heading_deg"] + 180.0, 0.0, 1.0, 0.0)
    _body_transform()
    dark, panel_c, steel = (0.07, 0.08, 0.10), (0.15, 0.17, 0.20), (0.45, 0.47, 0.50)
    box(0.0, 1.28, -1.95, 2.50, 1.00, 0.55, panel_c)
    box(0.0, 1.80, -1.62, 2.50, 0.06, 0.10, dark)
    for sx in (-1.18, 1.18):
        box(sx, 2.30, -2.28, 0.16, 1.2, 0.16, dark)
    box(0.0, 2.30, -2.28, 0.10, 1.2, 0.10, dark)
    box(0.0, 2.80, -1.55, 2.60, 0.12, 1.5, (0.20, 0.21, 0.23))
    for sx in (-1.30, 1.30):
        box(sx, 1.4, -1.0, 0.08, 1.0, 2.0, panel_c)
        box(sx, 2.55, -1.0, 0.08, 0.5, 2.0, panel_c)
    glPushMatrix()
    glTranslatef(0.95, 1.80, -1.62)
    glRotatef(-throttle * 38.0 + 8.0 * brake_level, 1.0, 0.0, 0.0)
    box(0.0, 0.15, 0.0, 0.06, 0.34, 0.06, steel)
    sphere(0.0, 0.34, 0.0, 0.07, (0.8, 0.12, 0.10), 10, 8)
    glPopMatrix()
    glPushMatrix()
    glTranslatef(0.55, 1.80, -1.85)
    glRotatef(-22.0 + 11.0 * next_points_route(), 1.0, 0.0, 0.0)
    box(0.0, 0.08, 0.0, 0.03, 0.16, 0.03, steel)
    sphere(0.0, 0.17, 0.0, 0.035, (0.95, 0.80, 0.20), 10, 8)
    glPopMatrix()
    info = signal_hud_info()
    lamps = (("red", (1.0, 0.16, 0.12)), ("yellow", (1.0, 0.76, 0.12)), ("green", (0.18, 1.0, 0.42)))
    for k, (name, rgb) in enumerate(lamps):
        lit = info["aspect"] == name
        shader_uniform("uLighting", 0 if lit else 1)
        sphere(-0.35 + k * 0.17, 1.82, -1.70, 0.05, rgb if lit else tuple(c * 0.15 for c in rgb), 10, 8)
    warn = atp_active or eb_latched or yellow_zone_active
    shader_uniform("uLighting", 0 if warn else 1)
    sphere(-0.95, 1.82, -1.70, 0.06, (1.0, 0.65, 0.1) if yellow_zone_active else (1.0, 0.25, 0.1), 10, 8)
    shader_uniform("uLighting", 1)
    glPopMatrix()


