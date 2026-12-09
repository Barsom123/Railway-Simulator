"""Shared track chunks, curved turnout geometry, bridges, and precompiled track meshes.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _build_single_track_chunk_lists():
    """Build one untextured track chunk from the shared track profile."""
    profile = TRACK_DRAW_PROFILE
    chunk_length = float(profile["chunk_length"])
    half = chunk_length * 0.5
    gauge = float(profile["gauge_half_width"])
    ballast_width = float(profile["ballast_width"])
    sleeper_width = float(profile["sleeper_width"])
    sleeper_spacing = float(profile["sleeper_spacing"])
    sleeper_depth = float(profile["sleeper_depth"])
    web_width, web_height = float(profile["rail_web_width"]), float(profile["rail_web_height"])
    head_width, head_height = float(profile["rail_head_width"]), float(profile["rail_head_height"])

    def build_gravel():
        glColor3f(0.52, 0.48, 0.41)
        glBegin(GL_QUADS)
        _emit_box_quads(0.0, -.02, 0.0, ballast_width, .24, chunk_length, tex_repeat=2.0)
        glEnd()

    def build_metal():
        glColor3f(0.43, 0.47, 0.51)
        glBegin(GL_QUADS)
        for rail_offset in (-gauge, gauge):
            _emit_box_quads(rail_offset, .20, 0.0, web_width, web_height,
                            chunk_length, tex_repeat=2.0)
        glEnd()
        glColor3f(0.86, 0.88, 0.90)
        glBegin(GL_QUADS)
        for rail_offset in (-gauge, gauge):
            _emit_box_quads(rail_offset, .31, 0.0, head_width, head_height,
                            chunk_length, tex_repeat=2.0)
        glEnd()

    def build_wood():
        glColor3f(0.34, 0.25, 0.18)
        glBegin(GL_QUADS)
        count = max(1, round(chunk_length / sleeper_spacing))
        for index in range(count):
            sleeper_z = -half + (index + 0.5) * chunk_length / count
            _emit_box_quads(0.0, .105, sleeper_z, sleeper_width, .18, sleeper_depth, tex_repeat=2.0)
        glEnd()

    return (compile_static(build_gravel), compile_static(build_metal), compile_static(build_wood))


def _turnout_sleeper_poses(centres, spacing_m):
    """Interpolate individual sleepers by physical distance along the rail."""
    along_m = 0.0
    next_m = spacing_m * 0.5
    for (x0, z0), (x1, z1) in zip(centres, centres[1:]):
        dx, dz = x1 - x0, z1 - z0
        segment_m = math.hypot(dx, dz * SCENE_METERS_PER_UNIT)
        end_m = along_m + segment_m
        if segment_m > 0.0:
            yaw = math.degrees(math.atan2(dx, dz))
            while next_m <= end_m:
                fraction = (next_m - along_m) / segment_m
                yield x0 + dx * fraction, z0 + dz * fraction, yaw
                next_m += spacing_m
        along_m = end_m


def _builder_custom_bridge_specs():
    """Detect custom tracks at river crossings and classify them as shared or standalone spans.

    If a custom track lies inside the existing railway bridge footprint, the existing
    bridge already carries it. A nearby track extends that bridge deck; a distant
    track receives its own narrow bridge deck.
    """
    specs = []
    for bridge_index, bridge_m in enumerate(BRIDGE_POSITIONS_M):
        if bridge_index < len(BRIDGE_KINDS) and BRIDGE_KINDS[bridge_index] == "tunnel":
            continue
        merged_bounds = None
        standalone = []
        for item in _builder_track_items():
            lo, hi = sorted((item["p0"][1], item["p1"][1]))
            half_m = BRIDGE_DECK_LENGTH * SCENE_METERS_PER_UNIT / 2
            lo, hi = max(lo, bridge_m - half_m), min(hi, bridge_m + half_m)
            if lo > hi:
                continue
            xs = [_builder_curve_x_at_chainage(item, m) for m in (lo, hi)]
            track_lo = min(xs) - CUSTOM_BRIDGE_TRACK_HALF_WIDTH
            track_hi = max(xs) + CUSTOM_BRIDGE_TRACK_HALF_WIDTH
            if track_lo >= BR_LEFT and track_hi <= BR_RIGHT:
                continue  # Already fully carried by the existing bridge deck.
            if track_lo > BR_RIGHT:
                gap = track_lo - BR_RIGHT
            elif track_hi < BR_LEFT:
                gap = BR_LEFT - track_hi
            else:
                gap = 0.0  # The track overlaps the existing deck edge: extend it.
            if gap <= CUSTOM_BRIDGE_MERGE_GAP_X:
                bounds = (min(BR_LEFT, track_lo), max(BR_RIGHT, track_hi))
                if merged_bounds is None:
                    merged_bounds = bounds
                else:
                    merged_bounds = (min(merged_bounds[0], bounds[0]),
                                     max(merged_bounds[1], bounds[1]))
            else:
                standalone.append((track_lo - 0.25, track_hi + 0.25, item))
        if merged_bounds is not None:
            specs.append({"bridge_m": float(bridge_m), "x0": merged_bounds[0],
                          "x1": merged_bounds[1], "mode": "merged"})
        for x0, x1, item in standalone:
            specs.append({"bridge_m": float(bridge_m), "x0": x0, "x1": x1,
                          "mode": "standalone", "item": item})
    for zone in BUILDER_ITEMS:
        if zone.get("zone") == "bridge":
            (x0, m0), (x1, m1) = zone["p0"], zone["p1"]
            specs.append({"bridge_m": (m0 + m1) / 2, "x0": x0, "x1": x1,
                          "length": (m1 - m0) / SCENE_METERS_PER_UNIT, "mode": "placed",
                          "angle": _bridge_angle(zone)})
    return specs


def _builder_draw_custom_rail_bridges_3d(off):
    """Draw rail decks below user tracks where they cross water, merging nearby spans."""
    specs = _builder_custom_bridge_specs()
    if not specs:
        return
    for spec in specs:
        if spec["mode"] == "merged":
            continue  # The existing deck and trusses are widened together.
        bridge_m = spec["bridge_m"]
        zc = (progress_m - bridge_m) / SCENE_METERS_PER_UNIT - off
        length = spec.get("length", BRIDGE_DECK_LENGTH)
        half = length * 0.5
        if spec["mode"] == "placed" and (spec["angle"] or not _placed_bridge_uses_stock(
                spec["x0"], spec["x1"], bridge_m - half * SCENE_METERS_PER_UNIT,
                bridge_m + half * SCENE_METERS_PER_UNIT)):
            continue  # Independent spans render their own deck, river, and crossing.
        if zc + half < TRACK_Z_MIN - 2.0 or zc - half > TRACK_Z_MAX + 2.0:
            continue
        x0, x1 = spec["x0"], spec["x1"]
        width = max(4.8, x1 - x0)
        cx = (x0 + x1) * 0.5
        # Top of deck is 0.08, matching the top of the normal siding ballast bed.
        tex_box(cx, -0.10, zc, width, 0.36, length,
                (0.34, 0.38, 0.42), "metal", 2.0)
        # Longitudinal steel girders and cross members make the extension legible.
        steel = (0.27, 0.33, 0.38)
        for edge_x in (x0 + 0.16, x1 - 0.16):
            box(edge_x, 0.27, zc, 0.30, 0.74, length,
                steel, "metal")
            for dz in np.arange(-half + 1.0, half, 3.0):
                box(edge_x, 0.27, zc + float(dz), 0.38, 0.82, 0.22,
                    (0.32, 0.38, 0.42), "metal")
        for dz in (-half + 0.6, half - 0.6):
            box(cx, -0.43, zc + dz, width, 0.70, 1.0,
                (0.48, 0.49, 0.47), "concrete")
        # The driver's view can distinguish whether the rail was attached to the
        # existing bridge or received an independent narrow span.
        if spec["mode"] == "standalone":
            for edge_x in (x0 + 0.12, x1 - 0.12):
                _beam((edge_x, 1.05, zc - half), (edge_x, 1.05, zc + half),
                      0.16, (0.22, 0.31, 0.37), "metal")


def _build_yard_chunk_list():
    """Compatibility alias: yard tracks now reuse the same single-track chunk."""
    return _build_single_track_chunk_lists()


def draw_extra_lines():
    """Draw station sidings using the same cached geometry as main/custom lines."""
    off = current_scenery_offset()
    half_yard = STATION_YARD_RADIUS_M / SCENE_METERS_PER_UNIT
    half_chunk = YARD_TRACK_CHUNK_LENGTH * 0.5
    chunk_count = int(math.ceil((2.0 * half_yard) / YARD_TRACK_CHUNK_LENGTH))
    for station_m in STATION_POSITIONS_M:
        if abs(progress_m - station_m) > STATION_YARD_RADIUS_M + 400.0:
            continue
        centre_z = (progress_m - station_m) / SCENE_METERS_PER_UNIT - off
        for line_x in LINE_X[2:]:
            for chunk_idx in range(chunk_count):
                local_start = -half_yard + chunk_idx * YARD_TRACK_CHUNK_LENGTH
                zc = centre_z + local_start + half_chunk
                if TRACK_Z_MIN - YARD_TRACK_CHUNK_LENGTH <= zc <= TRACK_Z_MAX + YARD_TRACK_CHUNK_LENGTH:
                    _draw_track_chunk_at(line_x, zc)


def _station_hall_roof(left, right, length):
    xc, hw = (left + right) * .5, (right - left) * .5
    eave, crown = 5.5, 12.0
    steel, glass = (0.30, 0.36, 0.42), (0.55, 0.70, 0.78)
    n = 12
    pts = []
    for i in range(n + 1):
        t = -1.0 + 2.0 * i / n
        pts.append((xc + t * hw, eave + (crown - eave) * (1.0 - t * t)))
    pieces = max(2, round(length / 4.6))
    zs = [-length * .5 + length * i / pieces for i in range(pieces + 1)]
    for z in zs:
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            _beam((x0, y0, z), (x1, y1, z), 0.28, steel)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        for z in (zs[0], zs[-1]):
            _beam((x0, y0 + 0.2, z), (x1, y1 + 0.2, z), 0.12, steel)
    for side in (pts[0], pts[-1]):
        for z in zs[::2]:
            _beam((side[0], 0.0, z), (side[0], side[1], z), 0.22, steel)
    color(glass)
    glBegin(GL_QUADS)
    for za, zb in zip(zs, zs[1:]):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            dx, dy = x1 - x0, y1 - y0
            nx, ny = dy, -dx
            if ny < 0:
                nx, ny = -nx, -ny
            norm = math.hypot(nx, ny) or 1.0
            glNormal3f(nx / norm, ny / norm, 0.0)
            glVertex3f(x0, y0 + 0.12, za)
            glVertex3f(x1, y1 + 0.12, za)
            glVertex3f(x1, y1 + 0.12, zb)
            glVertex3f(x0, y0 + 0.12, zb)
    glEnd()
def _hall_geometry():
    _station_hall_roof(-22.0, 22.0, 46.0)
    box(11.6, .22, 0.0, 2.4, .44, 46.0, (.9, .9, .9), 'concrete')
    box(11.6, .46, 0.0, 2.4, .06, 46.0, (.96, .72, .10), None)
    box(-16.4, .22, 0.0, 2.4, .44, 46.0, (.9, .9, .9), 'concrete')
    box(-16.4, .46, 0.0, 2.4, .06, 46.0, (.96, .72, .10), None)
    for px, tex in ((5.6, "plat1"), (-10.1, "plat2"), (11.6, "plat34"), (-16.4, "plat5")):
        for z in (-18.0, 0.0, 18.0):
            box(px, 2.3, z, 0.12, 4.6, 0.12, (0.22, 0.24, 0.27), 'metal')
            sphere(px, 4.6, z, 0.25, (1.0, 0.93, 0.70), 10, 8)
        tex_box(px, 3.6, 0.0, 0.10, 0.9, 3.6, (1.0, 1.0, 1.0), tex, 3.6)


def _draw_custom_route_signals():
    route_id = _player_custom_route_context()
    if route_id is None:
        return
    records = _player_route_signal_records(route_id, direction=1, offset_fn=line_offset_at)
    for index, record in enumerate(records):
        pos = record["pos_m"]
        if abs(progress_m - pos) > 650.0:
            continue
        z = (progress_m - pos) / SCENE_METERS_PER_UNIT
        x = record["signal_x"]
        aspect = _custom_route_signal_aspect(route_id, records, index, 1, "PLAYER", line_offset_at)
        box(x, 2.5, z, 0.18, 5.0, 0.18, (0.20, 0.22, 0.25), "metal")
        box(x, 0.14, z, 0.6, 0.28, 0.6, (0.55, 0.55, 0.52), "concrete")
        _signal_head(x, 4.15, z + 0.05, 0.0, aspect, 0.23)


def _points_text():
    custom_ahead = _builder_point_list_items()
    if custom_ahead:
        item = next((candidate for candidate in custom_ahead
                     if candidate.get("points_id") == BUILDER_POINTS_LIST_FOCUS), custom_ahead[0])
        pid = item.get("points_id", "P?")
        report = point_geometry_report(item)
        if not report["valid"]:
            return (f"CUSTOM POINTS {pid}: INVALID  Rmin {report['min_radius_m']:.1f} m "
                    f"/ NEED {report['required_radius_m']:.0f} m - REDRAW")
        selected = BUILDER_POINTS_ROUTE_SELECTION.get(pid, False)
        return f"CUSTOM POINTS {pid}: {'DIVERGING ROUTE' if selected else 'MAIN ROUTE'}  J/K LIST  L SET"
    k = next_points_index()
    if k is None:
        return "MAIN LINES (NO POINTS AHEAD)"
    where = "BASHTIL" if k == 0 else "GIZA"
    return f"TURNOUTS {where}: {LINE_NAMES[_effective_routes()[k]]}"


def _turnout_geometry_lists(a, b):
    """Compile turnout geometry once for each pair of connected track IDs."""
    key = (int(a), int(b))
    cached = TURNOUT_GEOMETRY_LISTS.get(key)
    if cached is not None:
        return cached

    profile = TRACK_DRAW_PROFILE
    rail_gauge = float(profile["gauge_half_width"])
    rail_web_width = float(profile["rail_web_width"])
    rail_web_height = float(profile["rail_web_height"])
    rail_head_width = float(profile["rail_head_width"])
    rail_head_height = float(profile["rail_head_height"])
    ballast_half_width = float(profile["ballast_width"]) * 0.5
    sleeper_width = float(profile["sleeper_width"])
    sleeper_spacing_m = float(profile["sleeper_spacing"]) * SCENE_METERS_PER_UNIT
    sleeper_depth = float(profile["sleeper_depth"])
    overlap_m = 8.0
    samples = 160
    x_start, x_end = LINE_X[a], LINE_X[b]
    centres = []
    for i in range(samples + 1):
        route_offset = -overlap_m + (XO_LENGTH_M + 2.0 * overlap_m) * i / samples
        t = max(0.0, min(1.0, route_offset / XO_LENGTH_M))
        blend = t * t * t * (10.0 + t * (-15.0 + 6.0 * t))
        x = x_start + (x_end - x_start) * blend
        z = -route_offset / SCENE_METERS_PER_UNIT
        centres.append((x, z))

    normals = []
    for i, (x, z) in enumerate(centres):
        prev_pt = centres[max(0, i - 1)]
        next_pt = centres[min(samples, i + 1)]
        dx, dz = next_pt[0] - prev_pt[0], next_pt[1] - prev_pt[1]
        norm = math.hypot(dx, dz) or 1.0
        normals.append((-dz / norm, dx / norm))

    rail_paths = [[], []]
    for (x, z), (nx, nz) in zip(centres, normals):
        for side_idx, side in enumerate((-1.0, 1.0)):
            rail_paths[side_idx].append((x + nx * rail_gauge * side, z + nz * rail_gauge * side))

    def build_ballast():
        glColor3f(0.56, 0.52, 0.45)
        glBegin(GL_QUAD_STRIP)
        for i, ((x, z), (nx, nz)) in enumerate(zip(centres, normals)):
            u = i / 7.0
            glTexCoord2f(u, 0.0); glVertex3f(x - nx * ballast_half_width, 0.105, z - nz * ballast_half_width)
            glTexCoord2f(u, 1.0); glVertex3f(x + nx * ballast_half_width, 0.105, z + nz * ballast_half_width)
        glEnd()

    def emit_beam(p1, p2, width, height, rgb):
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if length < 1e-6:
            return
        glPushMatrix()
        glTranslatef((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5,
                     (p1[2] + p2[2]) * 0.5)
        ax, ay = -dy, dx
        if abs(ax) + abs(ay) > 1e-9:
            glRotatef(math.degrees(math.acos(max(-1.0, min(1.0, dz / length)))), ax, ay, 0.0)
        elif dz < 0.0:
            glRotatef(180.0, 1.0, 0.0, 0.0)
        glColor3f(*rgb)
        glBegin(GL_QUADS)
        _emit_box_uv(0.0, 0.0, 0.0, width, height, length, 2.0)
        glEnd()
        glPopMatrix()

    def build_metal():
        for rail_path in rail_paths:
            for p0, p1 in zip(rail_path, rail_path[1:]):
                emit_beam((p0[0], 0.20, p0[1]), (p1[0], 0.20, p1[1]), rail_web_width, rail_web_height, (0.43, 0.47, 0.51))
                emit_beam((p0[0], 0.31, p0[1]), (p1[0], 0.31, p1[1]), rail_head_width, rail_head_height, (0.86, 0.88, 0.90))

    def build_sleepers():
        glColor3f(0.34, 0.25, 0.18)
        for x, z, yaw in _turnout_sleeper_poses(centres, sleeper_spacing_m):
            glPushMatrix()
            glTranslatef(x, 0.105, z)
            glRotatef(yaw, 0.0, 1.0, 0.0)
            glBegin(GL_QUADS)
            _emit_box_quads(0.0, 0.0, 0.0, sleeper_width, 0.18, sleeper_depth, tex_repeat=2.0)
            glEnd()
            glPopMatrix()

    result = (compile_static(build_ballast), compile_static(build_metal), compile_static(build_sleepers))
    TURNOUT_GEOMETRY_LISTS[key] = result
    return result


def _draw_one_turnout_connection(a, b, start_m):
    lists = _turnout_geometry_lists(a, b)
    glPushMatrix()
    glTranslatef(0.0, 0.0, (progress_m - start_m) / SCENE_METERS_PER_UNIT)
    glDisable(GL_TEXTURE_2D); shader_uniform("uUseTexture", 0)
    for display_list in lists:
        glCallList(display_list)
    glPopMatrix()


def _draw_crossovers():
    """Draw direction-correct entry/exit turnouts for both opposing running lines.

    At the low-metre throat: MAIN_UP branches to the right siding for an up train,
    while the opposing down train travels the left turnout from siding -> MAIN_DOWN.
    At the high-metre throat the reverse happens: the up train returns right siding
    -> MAIN_UP, while a down train enters from MAIN_DOWN -> left siding.
    """
    groups = []

    # Ramses is the route origin: render its departure throat.
    groups.append((XO_EXIT_STARTS_M[0], EXIT_TURNOUT_GEOMETRY))

    # Both Bashtil and Giza have an approach throat and a departure throat.
    for k in range(2):
        groups.append((XO_STARTS_M[k], ENTRY_TURNOUT_GEOMETRY))
        groups.append((XO_EXIT_STARTS_M[k + 1], EXIT_TURNOUT_GEOMETRY))

    begin_textured()
    for group_start, connections in groups:
        for a, b, offset in connections:
            start_m = group_start + offset
            end_m = start_m + XO_LENGTH_M
            if abs(progress_m - (start_m + end_m) * 0.5) > 1650.0:
                continue
            # Pass ordered track IDs: swapping a/b reverses the switch blade
            # direction along the route while preserving the same two track ends.
            _draw_one_turnout_connection(a, b, start_m)
    end_textured()


def precompile_performance_geometry():
    """Compile reusable static OpenGL lists before the real-time driving loop."""
    global EXTRA_YARD_CHUNK_LIST, CUSTOM_TRACK_CHUNK_LISTS
    print("Preparing cached railway geometry...")

    if EXTRA_YARD_CHUNK_LIST is None:
        EXTRA_YARD_CHUNK_LIST = _build_yard_chunk_list()
    if CUSTOM_TRACK_CHUNK_LISTS is None:
        CUSTOM_TRACK_CHUNK_LISTS = _build_single_track_chunk_lists()

    # Both directions and all configured station throat pairs.
    pairs = set()
    for connection_set in (ENTRY_TURNOUT_GEOMETRY, EXIT_TURNOUT_GEOMETRY):
        for a, b, _offset in connection_set:
            pairs.add((a, b))
    for a, b in sorted(pairs):
        _turnout_geometry_lists(a, b)

    # Buildings are selected from these fixed combinations; compiling them now
    # avoids a visible hitch when a new style/floor count first enters view.
    for side in (-1, 1):
        for style in range(len(BUILDING_STYLES)):
            for floors in range(3, 10):
                key = (side, style, floors)
                if key not in BUILDING_LISTS:
                    BUILDING_LISTS[key] = _build_building_list(side, style, floors)

    for variant in range(3):
        if variant not in PALM_LISTS:
            PALM_LISTS[variant] = _build_palm(variant)

    for arm in (-1.0, 1.0):
        if arm not in LAMP_LISTS:
            LAMP_LISTS[arm] = compile_static(_lamp_geometry, arm)

    for side_sign in (-1, 1):
        key = (side_sign, 46)
        if key not in STATION_LISTS:
            STATION_LISTS[key] = compile_static(_station_static, side_sign, 46)

    # The station hall mesh is identical at all three stations; one list is reused.
    if "ramses" not in HALL_LISTS:
        hall_list = compile_static(_hall_geometry)
        HALL_LISTS["ramses"] = hall_list
        HALL_LISTS["bashtil"] = hall_list
        HALL_LISTS["giza"] = hall_list

    for key in {B.get("steel", 0) for B in BRIDGES}:
        if key not in BRIDGE_LISTS:
            BRIDGE_LISTS[key] = _build_bridge_list(key)

    for name in ("coach", "loco", "gangway"):
        _train_list(name)
    for radius in (0.52, 0.46):
        if radius not in WHEEL_LISTS:
            WHEEL_LISTS[radius] = compile_static(_wheel_geometry, radius)
    _bogie_list(2.8)
    _bogie_list(2.5)

    print("Cached railway geometry ready.")


