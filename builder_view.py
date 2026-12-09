"""Orthographic 3D view of the F6 editor. Placement stays in builder_editor."""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *


def _builder_preview_3d(width, height):
    x, m = builder_screen_to_world(*BUILDER_CURSOR, width, height)
    start = BUILDER_PENDING_START
    trackside_city = BUILDER_TOOL == "city_rail" and BUILDER_CITY_SNAPPED
    zone = BUILDER_TOOL in ("bridge", "road", "city", "grass") or (BUILDER_TOOL == "city_rail" and not trackside_city)
    if zone:
        x, m = round(x * 2.0) / 2.0, round(m / 5.0) * 5.0
        snapped = False
    elif BUILDER_TOOL == "erase":
        snapped = False
    else:
        x, m, snapped, _ = _builder_snap_world(x, m, width, height)

    shader_uniform("uLighting", 0)
    shader_uniform("uUseTexture", 0)
    # Overlay a ground-projected marker so the pick point remains visible above meshes.
    glDisable(GL_DEPTH_TEST)
    glColor3f(*(0.23, 1.0, 0.85) if snapped else (1.0, 0.78, 0.31))
    glLineWidth(2.0)
    if start is not None and trackside_city:
        if snapped:
            interval = _city_rail_alignment(start, (x, m), step=18.0)
            _draw_city_ground_strip(interval, 0.0, (0.91, 0.70, 0.34, 0.40))
        glColor3f(0.23, 1.0, 0.85) if snapped else glColor3f(1.0, 0.78, 0.31)
    elif start is not None:
        x0, m0 = start
        if zone:
            line = ((x0, m0), (x, m0), (x, m), (x0, m), (x0, m0))
        elif BUILDER_TOOL in ("curve", "points") or abs(x - x0) > 0.35:
            line = _builder_curve_between(x0, m0, x, m)
        else:
            line = (start, (x, m))
        glBegin(GL_LINE_STRIP)
        for wx, wm in line:
            glVertex3f(wx, 0.0, (BUILDER_CENTER_CHAINAGE_M - wm) / SCENE_METERS_PER_UNIT)
        glEnd()
    if BUILDER_BRIDGE_DRAFT is not None:
        corners = tuple((wx, (BUILDER_CENTER_CHAINAGE_M - wm) / SCENE_METERS_PER_UNIT)
                        for wx, wm in _bridge_footprint(BUILDER_BRIDGE_DRAFT[1]))
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glColor4f(.35, .95, 1.0, .20)
        glBegin(GL_QUADS)
        for wx, wz in corners:
            glVertex3f(wx, .40, wz)
        glEnd()
        glDisable(GL_BLEND)
        glColor3f(.35, .95, 1.0)
        glBegin(GL_LINE_LOOP)
        for wx, wz in corners:
            glVertex3f(wx, .40, wz)
        glEnd()
    z = (BUILDER_CENTER_CHAINAGE_M - m) / SCENE_METERS_PER_UNIT
    arm = 7.0 / _builder_view_scale(width, height)
    glBegin(GL_LINES)
    glVertex3f(x - arm, 0, z); glVertex3f(x + arm, 0, z)
    glVertex3f(x, 0, z - arm); glVertex3f(x, 0, z + arm)
    glEnd()
    glLineWidth(1.0)
    glEnable(GL_DEPTH_TEST)


def _builder_overview_3d(ground_x, ground_z):
    """Draw the whole route at a useful level of detail when ties are subpixel."""
    chainage = BUILDER_CENTER_CHAINAGE_M
    shader_uniform("uLighting", 0)
    shader_uniform("uUseTexture", 0)
    glColor3f(0.26, 0.35, 0.25)
    glBegin(GL_QUADS)
    _hquad(BUILDER_CENTER_X - ground_x, BUILDER_CENTER_X + ground_x,
           -ground_z, ground_z, -0.02, 0, 1, 0, 1)
    glEnd()
    for item in BUILDER_ITEMS:
        if item["type"] == "environment":
            if item.get("zone") == "bridge":
                continue
            if item.get("alignment"):
                _draw_city_ground_strip(item["alignment"], 0.05, (0.56, 0.46, 0.35, 1.0))
                continue
            (x0, m0), (x1, m1) = item["p0"], item["p1"]
            palette = {"grass": (0.33, 0.45, 0.28), "city": (0.43, 0.40, 0.34),
                       "road": (0.26, 0.27, 0.31), "bridge": (0.50, 0.54, 0.56)}
            box((x0 + x1) / 2, 0.1, (chainage - (m0 + m1) / 2) / SCENE_METERS_PER_UNIT,
                x1 - x0, 0.20, (m1 - m0) / SCENE_METERS_PER_UNIT, palette[item["zone"]])
        elif item["type"] in ("station", "signal"):
            station = item["type"] == "station"
            box(item["x"], 2, (chainage - item["chainage_m"]) / SCENE_METERS_PER_UNIT,
                5 if station else 2, 4, 36 if station else 2,
                (0.82, 0.78, 0.59) if station else (0.88, 0.38, 0.29))
    for b in BRIDGES:
        z = (chainage - b["dist"]) / SCENE_METERS_PER_UNIT
        box(0, 0, z, 190, 0.12, BRIDGE_DECK_LENGTH, (0.26, 0.42, 0.49))
        box((BR_LEFT + BR_RIGHT) / 2, 0.12, z,
            BR_RIGHT - BR_LEFT, 0.24, BRIDGE_DECK_LENGTH, (0.53, 0.57, 0.59))
    for bridge in _placed_bridge_crossings():
        z = (chainage - bridge["dist"]) / SCENE_METERS_PER_UNIT
        glPushMatrix()
        glTranslatef(bridge["cx"], 0.0, z)
        glRotatef(-bridge["angle"], 0, 1, 0)
        left, right = bridge["water"]
        box((left + right) * .5, 0.0, 0.0, right - left, .14, 2 * bridge["half"], (.26, .42, .49))
        left, right = bridge["x0"], bridge["x1"]
        box((left + right) * .5, .12, 0.0, right - left, .24, 2 * bridge["half"], (.53, .57, .59))
        glPopMatrix()
    for m in (RAMSES_DIST_M, BASHTIL_DIST_M, GIZA_DIST_M):
        box(12, 2, (chainage - m) / SCENE_METERS_PER_UNIT, 18, 4, 49, (0.80, 0.76, 0.63))

    glLineWidth(2.0)
    glColor3f(0.85, 0.84, 0.77)
    route_samples = range(0, int(GIZA_DIST_M) + 1, 25)
    for x in (MAIN_UP_X, MAIN_DOWN_X):
        glBegin(GL_LINE_STRIP)
        for m in route_samples:
            glVertex3f(x + _mainline_offset(m), 0.50, (chainage - m) / SCENE_METERS_PER_UNIT)
        glEnd()
    glColor3f(0.43, 0.94, 0.83)
    for item in (*_builder_track_items(), *_station_siding_items()):
        glBegin(GL_LINE_STRIP)
        for x, m in _builder_track_points(item):
            glVertex3f(x, 0.54, (chainage - m) / SCENE_METERS_PER_UNIT)
        glEnd()
    glLineWidth(1.0)


def draw_builder_3d(width, height):
    """Render the same track and structure meshes used in the driving scene."""
    global progress_m, TRACK_Z_MIN, TRACK_Z_MAX, VISIBLE_Z_MIN, VISIBLE_Z_MAX
    half_h = BUILDER_VIEW_HEIGHT_UNITS * 0.5
    half_w = half_h * width / height
    c, s, pitch_sin = _builder_camera_basis()
    # The four ground corners bound the chainage range at any camera yaw.
    ground_x = abs(c) * half_w + abs(s) * half_h / pitch_sin
    ground_z = abs(s) * half_w + abs(c) * half_h / pitch_sin
    radius = max(90.0, math.hypot(ground_x, ground_z))
    distance = radius * 1.5
    x = BUILDER_CENTER_X
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    glOrtho(-half_w, half_w, -half_h, half_h, 0.1, distance + radius * 2)
    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()
    horizontal = distance * math.cos(math.radians(BUILDER_PITCH))
    gluLookAt(x + s * horizontal, distance * pitch_sin, c * horizontal,
              x, 0, 0, 0, 1, 0)
    shader_uniform("uFog", 0)
    shader_uniform("uNightMode", 0)
    shader_uniform("uHeadlightPower", 0.0)
    shader_uniform("uLighting", 1)
    update_view_lighting_uniforms()
    if max(ground_x, ground_z) > 290.0:
        _builder_overview_3d(ground_x + 2, ground_z + 2)
    else:
        # Existing scene draw calls accept a chainage-based render origin.
        state = progress_m, TRACK_Z_MIN, TRACK_Z_MAX, VISIBLE_Z_MIN, VISIBLE_Z_MAX
        progress_m = BUILDER_CENTER_CHAINAGE_M
        VISIBLE_Z_MIN, VISIBLE_Z_MAX = -ground_z - 18, ground_z + 18
        off = current_scenery_offset()
        TRACK_Z_MIN, TRACK_Z_MAX = VISIBLE_Z_MIN - off, VISIBLE_Z_MAX + off
        try:
            glPushMatrix()
            glTranslatef(0, 0, off)
            landscape()
            _builder_draw_environment_3d(off)
            railway()
            draw_extra_lines()
            draw_builder_layout_3d(editor=True)
            glPopMatrix()
            draw_stations()
            _draw_crossovers()
            for bridge in BRIDGES:
                z = (progress_m - bridge["dist"]) / SCENE_METERS_PER_UNIT
                if abs(z) <= ground_z + BRIDGE_DECK_LENGTH / 2:
                    draw_bridge(bridge, z)
            for bridge in _placed_bridge_crossings():
                z = (progress_m - bridge["dist"]) / SCENE_METERS_PER_UNIT
                reach = abs(bridge["c"]) * (bridge["half"] + 10.0) + abs(bridge["s"]) * max(map(abs, bridge["road"]))
                if abs(z) <= ground_z + reach:
                    draw_placed_bridge(bridge, z)
        finally:
            progress_m, TRACK_Z_MIN, TRACK_Z_MAX, VISIBLE_Z_MIN, VISIBLE_Z_MAX = state
    _builder_preview_3d(width, height)
