"""F6 water crossings, road approaches and bridge traffic state."""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *


def _placed_bridge_uses_stock(x0, x1, m0, m1):
    """A drawn span through a stock river shares that river's crossing."""
    half_m = BRIDGE_DECK_LENGTH * SCENE_METERS_PER_UNIT * .5
    return x0 < 95.0 and x1 > -95.0 and any(
        m0 < m + half_m and m1 > m - half_m
        for m, kind in zip(BRIDGE_POSITIONS_M, BRIDGE_KINDS) if kind != "tunnel")


def _bridge_angle(item):
    return float(item.get("angle_deg", 0.0))


def _bridge_local(x, m, cx, mid, c, s):
    dx = x - cx
    z = (mid - m) / SCENE_METERS_PER_UNIT
    return c * dx + s * z, -s * dx + c * z


def _bridge_footprint(item):
    (x0, m0), (x1, m1) = item["p0"], item["p1"]
    cx, mid = (x0 + x1) * .5, (m0 + m1) * .5
    width, half = (x1 - x0) * .5, (m1 - m0) / (2 * SCENE_METERS_PER_UNIT)
    angle = math.radians(_bridge_angle(item))
    c, s = math.cos(angle), math.sin(angle)
    return tuple((cx + c * u - s * v, mid - (s * u + c * v) * SCENE_METERS_PER_UNIT)
                 for u, v in ((-width, -half), (width, -half), (width, half), (-width, half)))


def _bridge_item_at(x, m, margin=0.0):
    visible = {b["span_key"]: b for b in _placed_bridge_crossings()}
    for i in range(len(BUILDER_ITEMS) - 1, -1, -1):
        item = BUILDER_ITEMS[i]
        if item.get("zone") != "bridge":
            continue
        (x0, m0), (x1, m1) = item["p0"], item["p1"]
        a = math.radians(_bridge_angle(item))
        u, v = _bridge_local(x, m, (x0 + x1) * .5, (m0 + m1) * .5, math.cos(a), math.sin(a))
        bridge = visible.get((tuple(item["p0"]), tuple(item["p1"]), _bridge_angle(item)))
        half_width = (x1 - x0) * .5
        left, right = (bridge["x0"], bridge["x1"]) if bridge else (-half_width, half_width)
        if left - margin <= u <= right + margin and abs(v) <= (m1 - m0) / (2 * SCENE_METERS_PER_UNIT) + margin:
            return i
    return None


def _begin_bridge_edit(index):
    global BUILDER_BRIDGE_DRAFT, BUILDER_AUTOSAVE_MESSAGE
    BUILDER_BRIDGE_DRAFT = (index, dict(BUILDER_ITEMS[index]))
    _show_bridge_edit()


def _show_bridge_edit():
    global BUILDER_AUTOSAVE_MESSAGE
    _, item = BUILDER_BRIDGE_DRAFT
    (x0, m0), (x1, m1) = item["p0"], item["p1"]
    BUILDER_AUTOSAVE_MESSAGE = f"Bridge  {m1 - m0:.0f} m span   {x1 - x0:.1f} m wide   {_bridge_angle(item):+.0f}°"


def _set_bridge_draft(x, m, width, length, angle):
    _, item = BUILDER_BRIDGE_DRAFT
    hw, hm = max(4.8, width) * .5, _clamp(length, 12.0, GIZA_DIST_M) * .5
    m = _clamp(m, hm, GIZA_DIST_M - hm)
    item.update(p0=[x - hw, m - hm], p1=[x + hw, m + hm], angle_deg=(angle + 180.0) % 360.0 - 180.0)
    _show_bridge_edit()


def _move_bridge_draft(x, m):
    _, item = BUILDER_BRIDGE_DRAFT
    (x0, m0), (x1, m1) = item["p0"], item["p1"]
    _set_bridge_draft(x, m, x1 - x0, m1 - m0, _bridge_angle(item))


def _bridge_rail_heading(x, m):
    candidates = [(_mainline_offset(m) + side, _mainline_offset(m - 4), _mainline_offset(m + 4))
                  for side in (MAIN_UP_X, MAIN_DOWN_X)]
    for rail in (*_builder_track_items(), *_station_siding_items()):
        x_at_m = _builder_track_x_at_chainage(rail, m)
        if x_at_m is not None:
            candidates.append((x_at_m, _builder_curve_x_at_chainage(rail, m - 4),
                               _builder_curve_x_at_chainage(rail, m + 4)))
    _, a, b = min(candidates, key=lambda point: abs(point[0] - x))
    return math.degrees(math.atan2((b - a) * SCENE_METERS_PER_UNIT, 8.0))


def _handle_bridge_edit_key(key, action, mods):
    global BUILDER_BRIDGE_DRAFT, BUILDER_AUTOSAVE_MESSAGE
    if BUILDER_BRIDGE_DRAFT is None:
        return False
    index, item = BUILDER_BRIDGE_DRAFT
    if key == glfw.KEY_ENTER and action == glfw.PRESS:
        _remember_builder_edit()
        BUILDER_ITEMS[index] = item
        BUILDER_BRIDGE_DRAFT = None
        save_builder_layout("Bridge position, size, and angle saved")
        return True
    if key == glfw.KEY_ESCAPE and action == glfw.PRESS:
        BUILDER_BRIDGE_DRAFT = None
        BUILDER_AUTOSAVE_MESSAGE = "Bridge edit cancelled"
        return True
    (x0, m0), (x1, m1) = item["p0"], item["p1"]
    x, m = (x0 + x1) * .5, (m0 + m1) * .5
    width, length, angle = x1 - x0, m1 - m0, _bridge_angle(item)
    if key == glfw.KEY_A:
        angle = _bridge_rail_heading(x, m)
    elif key in (glfw.KEY_Q, glfw.KEY_E):
        angle += (1.0 if mods & glfw.MOD_SHIFT else 5.0) * (1 if key == glfw.KEY_E else -1)
    elif key in (glfw.KEY_LEFT_BRACKET, glfw.KEY_RIGHT_BRACKET):
        width += 2.0 if key == glfw.KEY_RIGHT_BRACKET else -2.0
    elif key in (glfw.KEY_MINUS, glfw.KEY_EQUAL):
        length += 10.0 if key == glfw.KEY_EQUAL else -10.0
    elif key in (glfw.KEY_LEFT, glfw.KEY_RIGHT):
        x += 1.0 if key == glfw.KEY_RIGHT else -1.0
    elif key in (glfw.KEY_UP, glfw.KEY_DOWN):
        m += 5.0 if key == glfw.KEY_UP else -5.0
    else:
        return False
    _set_bridge_draft(x, m, width, length, angle)
    return True


def _bridge_local_rail_paths(cx, mid, radius, c, s):
    """Sample physical rails in the bridge's ground frame."""
    lo, hi = max(0.0, mid - radius), min(GIZA_DIST_M, mid + radius)
    tracks = [(lo, hi, lambda m, x=x: x + _mainline_offset(m)) for x in (MAIN_UP_X, MAIN_DOWN_X)]
    tracks.extend((m - STATION_YARD_RADIUS_M, m + STATION_YARD_RADIUS_M, lambda q, x=x: x)
                  for m in STATION_POSITIONS_M for x in LINE_X[2:])
    tracks.extend((a, b, lambda m, a=a, b=b, x=x, y=y: x + (y - x) * _turnout_blend((m - a) / (b - a)))
                  for a, b, x, y in _city_stock_turnouts())
    for rail in (*_builder_track_items(), *_station_siding_items()):
        a, b = sorted((rail["p0"][1], rail["p1"][1]))
        tracks.append((a, b, lambda m, rail=rail: _builder_curve_x_at_chainage(rail, m)))
    for a, b, rail in tracks:
        a, b = max(a, lo), min(b, hi)
        if b <= a:
            continue
        count = max(1, math.ceil((b - a) / 6.0))
        yield tuple(_bridge_local(rail(m), m, cx, mid, c, s)
                    for m in (a + (b - a) * i / count for i in range(count + 1)))


def _bridge_band_openings(paths, lo, hi, margin=3.0):
    """Clip each rail run to a local Z strip and return its clearance across X."""
    openings = []
    for points in paths:
        run = []
        for (ax, az), (bx, bz) in zip(points, points[1:]):
            if min(az, bz) > hi or max(az, bz) < lo:
                if run:
                    openings.append((min(run) - margin, max(run) + margin))
                    run.clear()
                continue
            dx, dz = bx - ax, bz - az
            if abs(dz) < 1e-9:
                run.extend((ax, bx))
            else:
                t0, t1 = sorted(((lo - az) / dz, (hi - az) / dz))
                run.extend((ax + dx * max(0.0, t0), ax + dx * min(1.0, t1)))
        if run:
            openings.append((min(run) - margin, max(run) + margin))
    return openings


def _placed_bridge_crossings():
    global PLACED_BRIDGE_SIGNATURE
    spans = tuple(dict.fromkeys((tuple(entry["p0"]), tuple(entry["p1"]), _bridge_angle(entry))
                               for entry in BUILDER_ITEMS if entry.get("zone") == "bridge"))
    signature = (spans, _crossing_track_geometry() if spans else (),
                 tuple((p["p0"], p["p1"]) for p in _station_siding_items()) if spans else ())
    if signature == PLACED_BRIDGE_SIGNATURE:
        return tuple(PLACED_BRIDGE_STATES.values())
    for key in tuple(PLACED_BRIDGE_STATES):
        if key not in spans:
            del PLACED_BRIDGE_STATES[key]
    for key in spans:
        (x0, m0), (x1, m1), angle = key
        if not angle and _placed_bridge_uses_stock(x0, x1, m0, m1):
            continue
        old = PLACED_BRIDGE_STATES.get(key)
        bridge = _plan_placed_bridge(x0, x1, m0, m1, angle)
        bridge["span_key"] = key
        if old:
            old.update(bridge)
        else:
            bridge.update(light="green", timer=0.0, gate_in=GATE_UP_DEG, gate_out=GATE_UP_DEG, cars=[])
            for direction, model in ((1, "jeep"), (-1, "van")):
                half = CAR_TARGET_LENGTH[model] * .5
                bridge["cars"].append({"name": model, "dir": direction,
                                       "u": _bridge_spawn_u(bridge, direction) - half,
                                       "half": half, "v": CAR_CRUISE_SPEED * .6, "waiting": False})
            PLACED_BRIDGE_STATES[key] = bridge
    PLACED_BRIDGE_SIGNATURE = signature
    return tuple(PLACED_BRIDGE_STATES.values())


def _plan_placed_bridge(x0, x1, m0, m1, angle=0.0):
    mid = (m0 + m1) * .5
    cx = (x0 + x1) * .5
    half = (m1 - m0) / (2 * SCENE_METERS_PER_UNIT)
    width = (x1 - x0) * .5
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    paths = tuple(_bridge_local_rail_paths(cx, mid,
                  (half + width + 110.0) * SCENE_METERS_PER_UNIT, c, s))
    lane = -half - 5.4
    deck_corridors = [(a, b) for a, b in _bridge_band_openings(paths, -half, half)
                      if a < width and b > -width]
    left = min(-width, min((a - .25 for a, _ in deck_corridors), default=0.0))
    right = max(width, max((b + .25 for _, b in deck_corridors), default=0.0))
    if angle:
        # A rail running almost along a bank should not make the deck span the entire route.
        left, right = max(left, -width - 12.0), min(right, width + 12.0)
    if right - left < 4.8:
        left, right = (left + right) * .5 - 2.4, (left + right) * .5 + 2.4

    # Include every rail reached by the generated road in the protected corridor.
    openings = _bridge_band_openings(paths, lane - CROSSING_HALF, lane + CROSSING_HALF)
    road_left, road_right = left - 46.0, right + 46.0
    road_rails = [(a, b) for a, b in openings if a < road_right and b > road_left]
    gate_in = min(left - 1.0, min((a - .6 for a, _ in road_rails), default=left))
    gate_out = max(right + 1.0, max((b + .6 for _, b in road_rails), default=right))
    road_left, road_right = min(road_left, gate_in - 27.0), max(road_right, gate_out + 27.0)
    # End a road approach short of the next unrelated rail.
    for a, b in openings:
        if road_left <= b < gate_in and (a, b) not in road_rails:
            road_left = max(road_left, b + .4)
        if gate_out < a <= road_right and (a, b) not in road_rails:
            road_right = min(road_right, a - .4)
    river_margin = max(9.0, (right - left) * .28)
    banks = tuple(tuple(_bridge_band_openings(paths, v - .28, v + .28)) for v in (-half, half))
    across_deck = tuple(tuple((v, u) for u, v in path) for path in paths)
    sides = tuple(tuple(_bridge_band_openings(across_deck, u - .2, u + .2))
                  for u in (left, right))
    return {"dist": mid, "cx": cx, "angle": angle, "c": c, "s": s,
            "m0": m0, "m1": m1, "half": half, "road_z": lane, "banks": banks,
            "sides": sides, "route_hits": {},
            "x0": left, "x1": right, "water": (left - river_margin, right + river_margin),
            "road": (road_left, road_right), "road_rails": tuple(road_rails),
            "gate_in_x": gate_in, "gate_out_x": gate_out}


def _placed_bridge_overlaps(bridge, x0, x1, m0, m1):
    local = [_bridge_local(x, m, bridge["cx"], bridge["dist"], bridge["c"], bridge["s"])
             for x in (x0, x1) for m in (m0, m1)]
    xs, zs = zip(*local)
    half, lane = bridge["half"] + 1.2, bridge["road_z"]
    for (left, right), lo, hi in ((bridge["water"], -half, half),
                                  (bridge["road"], lane - 4.0, lane + 4.0)):
        if min(xs) < right and max(xs) > left and min(zs) < hi and max(zs) > lo:
            return True
    return False


def _placed_bridge_train_near(bridge, warn, *, crossing=False, train=None):
    """Protect only a train whose actual selected alignment uses the span or the road."""
    if crossing:
        z0, z1 = bridge["road_z"] - CROSSING_HALF, bridge["road_z"] + CROSSING_HALF
        x0, x1 = bridge["gate_in_x"], bridge["gate_out_x"]
    else:
        z0, z1 = -bridge["half"], bridge["half"]
        x0, x1 = bridge["x0"], bridge["x1"]
    position = progress_m if train is None else train["progress_m"]
    direction = 1 if train is None else train["direction"]
    front = _front_position_m(position, direction)
    rear = position - direction * TRAIN_REAR_Z * SCENE_METERS_PER_UNIT
    cx, mid, c, s = (bridge[name] for name in ("cx", "dist", "c", "s"))
    corners = tuple(mid - (s * x + c * z) * SCENE_METERS_PER_UNIT
                    for x in (x0, x1) for z in (z0, z1))
    m0, m1 = max(0.0, min(corners)), min(GIZA_DIST_M, max(corners))
    entry, exit_m = (m0, m1) if direction > 0 else (m1, m0)
    if m1 <= m0 or direction * (entry - front) > warn or direction * (exit_m - rear) < -2.0:
        return False
    key = crossing, _route_signature(direction, train)
    cache = bridge["route_hits"]
    if key not in cache:
        if len(cache) >= 12:
            cache.clear()
        cache[key] = _bridge_route_hits(bridge, direction, train, m0, m1, (x0, x1, z0, z1))
    return any((a - front <= warn and rear <= b + 2.0) if direction > 0
               else (front - b <= warn and rear >= a - 2.0) for a, b in cache[key])


def _bridge_route_hits(bridge, direction, train, m0, m1, bounds):
    route_ids = None if train is None else _train_route_points(train)
    end = branch_end_at(direction, route_ids)
    if end is not None:
        if direction > 0:
            m1 = min(m1, end)
        else:
            m0 = max(m0, end)
    if m1 <= m0:
        return ()
    cx, mid, c, s = (bridge[name] for name in ("cx", "dist", "c", "s"))
    count = max(1, math.ceil((m1 - m0) / 5.0))
    step = (m1 - m0) / count
    prev = _bridge_local(route_offset_at(m0, direction, route_ids), m0, cx, mid, c, s)
    hits = []
    for i in range(1, count + 1):
        m = m0 + i * step
        current = _bridge_local(route_offset_at(m, direction, route_ids), m, cx, mid, c, s)
        clip = _bridge_clip_segment(prev, current, bounds)
        if clip:
            a, b = (m - step + t * step for t in clip)
            if hits and a <= hits[-1][1] + 1e-6:
                hits[-1] = hits[-1][0], b
            else:
                hits.append((a, b))
        prev = current
    return tuple(hits)


def _bridge_clip_segment(start, end, bounds):
    t0, t1 = 0.0, 1.0
    for a, b, lo, hi in ((start[0], end[0], *bounds[:2]),
                         (start[1], end[1], *bounds[2:])):
        if abs(b - a) < 1e-9:
            if not lo <= a <= hi:
                return None
            continue
        enter, leave = sorted(((lo - a) / (b - a), (hi - a) / (b - a)))
        t0, t1 = max(t0, enter), min(t1, leave)
        if t0 > t1:
            return None
    return t0, t1


def _update_placed_bridge_crossings(dt, player_warn):
    for bridge in _placed_bridge_crossings():
        if not _bridge_visible_to_scene(bridge, distance=CROSSING_ACTIVE_M + TRAIN_LENGTH_M):
            continue
        player = _placed_bridge_train_near(bridge, player_warn, crossing=True)
        ai = next((train for train in AI_FLEET if train.get("active") and _placed_bridge_train_near(
            bridge, max(1200.0, train["speed_kmh"] / 3.6 * SPEED_DISTANCE_SCALE * 12),
            crossing=True, train=train)), None)
        bridge["protecting_train"] = "PLAYER" if player else ai["service_id"] if ai else "NONE"
        update_crossing(bridge, dt, player or ai is not None)
        blocked = bridge["light"] != "green" or min(bridge["gate_in"], bridge["gate_out"]) < GATE_UP_DEG
        update_bridge_traffic(bridge, dt, blocked)


def _placed_road_height(x, rails):
    distance = min((max(a - x, x - b, 0.0) for a, b in rails), default=1.5)
    return ROAD_Y + (CROSSING_SURFACE_Y - ROAD_Y) * max(0.0, 1.0 - distance / 1.5)


def _build_placed_bridge_road(lane, left, right, rails):
    edges = sorted({left, right, *(x for a, b in rails for x in (a - 1.5, a, b, b + 1.5)
                                  if left < x < right)})
    glBindTexture(GL_TEXTURE_2D, _tex_id("asphalt"))
    glColor3f(1, 1, 1)
    glNormal3f(0.0, 1.0, 0.0)
    glBegin(GL_QUAD_STRIP)
    for x in edges:
        y = _placed_road_height(x, rails)
        glTexCoord2f(x / 8.0, 0); glVertex3f(x, y, lane - 3.0)
        glTexCoord2f(x / 8.0, 1); glVertex3f(x, y, lane + 3.0)
    glEnd()
    for x in np.arange(left + 2.0, right - 1.0, 4.0):
        if not any(a - 1.0 < x < b + 1.0 for a, b in rails):
            box(float(x), ROAD_Y + .005, lane, 1.65, .012, .09, (.88, .83, .66))
    for edge in (lane - 2.92, lane + 2.92):
        for a, b in _free_segments(left, right, rails):
            if b - a > .25:
                box((a + b) * .5, ROAD_Y + .12, edge, b - a, .24, .16,
                    (.42, .45, .48), "concrete")
                _beam((a, ROAD_Y + .70, edge), (b, ROAD_Y + .70, edge), .10, (.27, .33, .38))


def _build_placed_bridge_deck(half, left, right, sides):
    steel = STEEL_COLOURS[0]
    width, cx = right - left, (right + left) * .5
    tex_box(cx, BALLAST_TOP_Y - .15, 0, width, .28, half * 2, (.30, .32, .35), "metal")
    for pier in (-half * .63, 0.0, half * .63):
        tex_box(cx, -.25, pier, width - .6, .74, min(half, 1.4), (1, 1, 1), "stone")
    for x, cuts in zip((left, right), sides):
        _beam((x, 4.7, -half), (x, 4.7, half), .26, steel)
        for a, b in _free_segments(-half, half, cuts):
            count = max(1, math.ceil((b - a) / 3.2))
            _beam((x, .55, a), (x, .55, b), .25, steel)
            for i in range(count + 1):
                z = a + (b - a) * i / count
                _beam((x, .55, z), (x, 4.7, z), .22, steel)
                if i < count:
                    end = a + (b - a) * (i + 1) / count
                    y0, y1 = (.55, 4.7) if i % 2 == 0 else (4.7, .55)
                    _beam((x, y0, z), (x, y1, end), .18, steel)
    for z in np.linspace(-half, half, max(2, math.ceil(half / 3.0) + 1)):
        _beam((left, 4.7, float(z)), (right, 4.7, float(z)), .19, steel)


def _placed_bridge_list(cache, key, build):
    if key not in cache:
        if len(cache) >= 32:
            glDeleteLists(cache.pop(next(iter(cache))), 1)
        cache[key] = compile_static(build, *key)
    return cache[key]


def draw_placed_bridge(bridge, z):
    now = glfw.get_time()
    half, lane = bridge["half"], bridge["road_z"]
    left, right = bridge["water"]
    x0, x1 = bridge["x0"], bridge["x1"]
    road = _placed_bridge_list(PLACED_BRIDGE_ROAD_LISTS,
                               (lane, *bridge["road"], bridge["road_rails"]), _build_placed_bridge_road)
    deck = _placed_bridge_list(PLACED_BRIDGE_DECK_LISTS,
                               (half, x0, x1, bridge["sides"]), _build_placed_bridge_deck)
    glPushMatrix()
    glTranslatef(bridge["cx"], 0, z)
    glRotatef(-bridge["angle"], 0, 1, 0)
    begin_textured()
    glBindTexture(GL_TEXTURE_2D, _tex_id("water"))
    glColor3f(1, 1, 1)
    glBegin(GL_QUADS)
    _hquad(left, right, -half, half, .065, -half / 12.0, half / 12.0,
           left / 12.0 + now * .02, right / 12.0 + now * .02)
    glEnd()
    for bank, openings in zip((-half, half), bridge["banks"]):
        for a, b in _free_segments(left, right, [(x0 - .1, x1 + .1), *openings]):
            tex_box((a + b) * .5, .15, bank, b - a, .36, .55, (1, 1, 1), "stone")
    glCallList(deck)
    glCallList(road)
    end_textured()
    draw_crossing_equipment(bridge, int(now * 2.0) % 2)
    _vehicles_state(True)
    for car in bridge["cars"]:
        x = car["dir"] * car["u"]
        draw_obj_vehicle(car["name"], x, _placed_road_height(x, bridge["road_rails"]),
                         lane + 1.5 * car["dir"], facing=car["dir"], state=False)
    _vehicles_state(False)
    glPopMatrix()
