"""Train-follow camera and Builder camera/navigation controls.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def _bridge_camera_pose(B, follow_ai=False):
    """Place the crossing camera over the bridge and frame whichever train owns it."""
    bz = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT
    half = BRIDGE_DECK_LENGTH / 2.0
    eye = (line_offset_at(progress_m) + GATE_IN_X - 9.5, 5.6, bz + BRIDGE_ROAD_Z_OFFSET + 1.4)
    if follow_ai and oncoming_train_active:
        # D-101 faces toward decreasing route metres. Its locomotive is the
        # high-local-Z end and the coaches trail toward lower local-Z values.
        loco_rel_to_bridge = (B["dist"] - oncoming_train_progress) / SCENE_METERS_PER_UNIT
        front_l = loco_rel_to_bridge + 2.6
        rear_l = loco_rel_to_bridge - TRAIN_REAR_Z
        lo, hi = min(front_l, rear_l), max(front_l, rear_l)
    else:
        front_l, rear_l = TRAIN_FRONT_Z, TRAIN_REAR_Z
        lo, hi = min(front_l, rear_l) - bz, max(front_l, rear_l) - bz
    if lo > half:
        tz = half
    elif hi < -half:
        tz = -half
    else:
        tz = (max(lo, -half) + min(hi, half)) / 2.0
    return eye, bz, tz


def _loco_rotate(vector, loco):
    """Rotate a locomotive-local vector whose positive Z points out of the nose."""
    x, y, z = vector
    yaw = math.radians(loco["body_heading_deg"])
    c, s = math.cos(yaw), math.sin(yaw)
    return x * c + z * s, y, -x * s + z * c


def _loco_headlight_pose(loco):
    lamp = (0.0, LOCO_LAMP_Y, LOCO_LAMP_Z * loco["render_scale_z"])
    x, y, z = _loco_rotate(lamp, loco)
    origin = (loco["body_x"] + x, LOCO_MESH_HEIGHT + y, loco["body_z"] + z)
    return origin, _loco_rotate((0.0, -LOCO_BEAM_DROP, 1.0), loco)


def _cab_camera_pose(loco):
    """The eye and look direction share the cab mesh's forward frame."""
    yaw = math.radians(_clamp(camera_yaw, -CAB_YAW_LIMIT, CAB_YAW_LIMIT))
    pitch = math.radians(_clamp(camera_pitch, -CAB_PITCH_LIMIT, CAB_PITCH_LIMIT))
    x, y, z = CAB_EYE
    dx, dy, dz = _loco_rotate((-x - vib_lat, y + vib_y, -z), loco)
    eye = (loco["body_x"] + dx, dy, loco["body_z"] + dz)
    forward = _loco_rotate((-math.sin(yaw) * math.cos(pitch), math.sin(pitch),
                            math.cos(yaw) * math.cos(pitch)), loco)
    return eye, tuple(a + b * 10 for a, b in zip(eye, forward))


def set_camera(loco):
    """Camera positioning without applying train vibration to static world/external views."""
    up = (0.0, 1.0, 0.0)
    if camera_mode == 4:
        eye, target = _cab_camera_pose(loco)
        roll = math.radians(vib_r * 1.1)
        up = _loco_rotate((-math.sin(roll), math.cos(roll), 0.0), loco)
    else:
        if camera_mode == 0:
            eye, target = (11.0, 6.2, 15.5), (0.0, 1.35, -4.5)
        elif camera_mode == 1:
            eye, target = (0.0, 5.0, 14.0), (0.0, 1.5, -4.0)
        elif camera_mode == 2:
            eye, target = (0.0, 25.0, 2.0), (0.0, 0.0, -3.0)
        else:
            eye, target = (20.0, 7.0, 2.0), (0.0, 1.2, -1.0)
        route_x = line_offset_at(progress_m)
        route_heading = math.radians(_track_heading_deg_at(progress_m, line_offset_at))
        eye = (eye[0] + route_x, eye[1], eye[2])
        target = (target[0] + route_x, target[1], target[2])
        dx, dy, dz = eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]
        radius = math.sqrt(dx * dx + dy * dy + dz * dz)
        yaw = math.atan2(dx, dz) + route_heading + math.radians(camera_yaw)
        pitch = _clamp(math.asin(_clamp(dy / radius, -1.0, 1.0)) + math.radians(camera_pitch),
                       math.radians(-80), math.radians(80))
        eye = (target[0] + radius * math.cos(pitch) * math.sin(yaw),
               target[1] + radius * math.sin(pitch),
               target[2] + radius * math.cos(pitch) * math.cos(yaw))
        if bridge_cam_blend > 0.001 and bridge_cam_bridge is not None:
            beye, bz, _ = _bridge_camera_pose(bridge_cam_bridge, bridge_cam_follow_ai)
            btarget = (route_x - 2.3, 1.6, bz + bridge_cam_z)
            k = bridge_cam_blend * bridge_cam_blend * (3.0 - 2.0 * bridge_cam_blend)
            eye = tuple(e + (b - e) * k for e, b in zip(eye, beye))
            target = tuple(e + (b - e) * k for e, b in zip(target, btarget))

    gluLookAt(eye[0], eye[1], eye[2], target[0], target[1], target[2], up[0], up[1], up[2])


def update_bridge_camera(dt):
    """Auto-frame the player's train at a bridge; never let D-101 take the camera.

    The opposing service still reserves the crossing, controls signals and road
    gates, and is rendered normally.  It simply cannot seize the player's view.
    """
    global bridge_cam_blend, bridge_cam_bridge, bridge_cam_z, bridge_cam_follow_ai
    active = None
    follow_ai = False  # Deliberately player-only: D-101 must not change the view.
    if bridge_cam_enabled and camera_mode != 4:
        for B in BRIDGES:
            player_owns = train_blocks_bridge(BRIDGE_SOUND_RANGE_M, 2.0, 0.0, None, B["dist"])
            if player_owns:
                active = B
                break
    if active is not None:
        if bridge_cam_bridge is not active or bridge_cam_follow_ai:
            bridge_cam_bridge = active
            bridge_cam_follow_ai = False
            bridge_cam_z = _bridge_camera_pose(active, False)[2]
        bridge_cam_blend = min(1.0, bridge_cam_blend + dt / 0.9)
        tz = _bridge_camera_pose(active, False)[2]
        bridge_cam_z += (tz - bridge_cam_z) * min(1.0, dt * 3.0)
    else:
        # Smoothly return to the driver's selected camera when only the AI train
        # is using a bridge (or when the player has cleared it).
        bridge_cam_blend = max(0.0, bridge_cam_blend - dt / 0.9)
        if bridge_cam_blend <= 0.001:
            bridge_cam_follow_ai = False
            bridge_cam_bridge = None


def _builder_contiguous_runs(points):
    if not points:
        return []
    # The incoming polyline is ordered in route chainage; separated visible samples
    # can occur only when a segment crosses the render window edge.
    return [points]


def builder_scroll_callback(window, xoffset, yoffset):
    global BUILDER_VIEW_HEIGHT_UNITS, BUILDER_CENTER_CHAINAGE_M, BUILDER_CENTER_X, BUILDER_CURSOR
    if not BUILDER_MODE:
        return
    fbw, fbh = glfw.get_framebuffer_size(window)
    if fbw <= 0 or fbh <= 0:
        return
    control = any(glfw.get_key(window, key) == glfw.PRESS
                  for key in (glfw.KEY_LEFT_CONTROL, glfw.KEY_RIGHT_CONTROL))
    if not control:
        shift = any(glfw.get_key(window, key) == glfw.PRESS
                    for key in (glfw.KEY_LEFT_SHIFT, glfw.KEY_RIGHT_SHIFT))
        step = fbh * 0.085
        dx = step * (xoffset + (yoffset if shift else 0.0))
        dy = -step * (0.0 if shift else yoffset)
        wx, dm = _builder_ground_delta(dx, dy, fbw, fbh)
        BUILDER_CENTER_X += wx
        BUILDER_CENTER_CHAINAGE_M = _clamp(BUILDER_CENTER_CHAINAGE_M + dm, 0.0, GIZA_DIST_M)
        return
    window_width, window_height = glfw.get_window_size(window)
    if window_width <= 0 or window_height <= 0:
        return
    x, y = glfw.get_cursor_pos(window)
    cursor_x, cursor_y = x * fbw / window_width, y * fbh / window_height
    BUILDER_CURSOR = (cursor_x, cursor_y)
    dx, dy = cursor_x - fbw * 0.5, cursor_y - fbh * 0.5
    before_x, before_m = _builder_ground_delta(dx, dy, fbw, fbh)
    factor = 0.84 ** float(yoffset)
    BUILDER_VIEW_HEIGHT_UNITS = max(35.0, min(4200.0, BUILDER_VIEW_HEIGHT_UNITS * factor))
    after_x, after_m = _builder_ground_delta(dx, dy, fbw, fbh)
    BUILDER_CENTER_X += before_x - after_x
    BUILDER_CENTER_CHAINAGE_M += before_m - after_m
    BUILDER_CENTER_CHAINAGE_M = max(0.0, min(GIZA_DIST_M, BUILDER_CENTER_CHAINAGE_M))


