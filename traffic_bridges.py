"""Road traffic, crossing protection, bridges, and landscape elements.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *
from functools import lru_cache

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def train_blocks_bridge(warn_m=BRIDGE_SOUND_RANGE_M, clear_margin=2.0, center_offset=0.0,
                        half=None, dist=BRIDGE_POSITIONS_M[0]):
    if half is None:
        half = BRIDGE_DECK_LENGTH / 2.0
    zone_z = (progress_m - dist) / SCENE_METERS_PER_UNIT + center_offset
    warn_units = warn_m / SCENE_METERS_PER_UNIT
    return (zone_z + half + warn_units > TRAIN_FRONT_Z
            and zone_z - half < TRAIN_REAR_Z + clear_margin)


def _bridge_gate_positions(bridge_m):
    z = BRIDGE_ROAD_Z_OFFSET
    openings = _bridge_rail_openings(bridge_m, z - CROSSING_HALF, z + CROSSING_HALF)
    driven = [(lo, hi) for lo, hi in openings if lo <= CAR_EXIT_U and hi >= -CAR_EXIT_U]
    left = min((lo for lo, _ in driven), default=GATE_IN_X)
    right = max((hi for _, hi in driven), default=GATE_OUT_X)
    return min(GATE_IN_X, left), max(GATE_OUT_X, right)


def _bridge_stop_u(B, direction):
    return (B["gate_in_x"] if direction > 0 else -B["gate_out_x"]) - CROSSING_STOP_CLEARANCE


def _bridge_spawn_u(bridge, direction):
    if "road" not in bridge:
        return CAR_SPAWN_U
    left, right = bridge["road"]
    return (left if direction > 0 else -right) + 6.0


def _bridge_exit_u(bridge, direction):
    if "road" not in bridge:
        return CAR_EXIT_U
    left, right = bridge["road"]
    return right if direction > 0 else -left


def reset_bridge_traffic():
    """Build bridges (at least 1 km from stations) and road intersections past the bridge zone."""
    global PLACED_BRIDGE_SIGNATURE
    del BRIDGES[:]
    PLACED_BRIDGE_STATES.clear()
    PLACED_BRIDGE_SIGNATURE = None
    for idx, dist in enumerate(BRIDGE_POSITIONS_M):
        B = {
            "idx": idx,
            "kind": BRIDGE_KINDS[idx % len(BRIDGE_KINDS)],
            "dist": dist,
            "light": "green",
            "timer": 0.0,
            "gate_in": GATE_UP_DEG,
            "gate_out": GATE_UP_DEG,
            "steel": idx % len(STEEL_COLOURS),
            "cars": [],
        }
        B["gate_in_x"], B["gate_out_x"] = _bridge_gate_positions(dist)
        rng = random.Random(idx * 17 + 3)
        for direction, names in ((1, ("jeep", "van")), (-1, ("van", "jeep"))):
            stop_u = _bridge_stop_u(B, direction)
            first_half = CAR_TARGET_LENGTH.get(names[0], 4.5) / 2.0
            # Keep the initial front bumper upstream of the safe stop line.
            upper = min(-20.0, stop_u - first_half - 1.0)
            u = rng.uniform(min(-34.0, upper - 6.0), upper)
            previous_half = None
            for name in names:
                half = CAR_TARGET_LENGTH.get(name, 4.5) / 2.0
                if previous_half is not None:
                    u -= previous_half + CAR_GAP + half + rng.uniform(0.8, 7.0)
                B["cars"].append({
                    "name": name,
                    "u": u,
                    "v": CAR_CRUISE_SPEED * 0.6,
                    "half": half,
                    "dir": direction,
                    "waiting": False,
                })
                previous_half = half
        BRIDGES.append(B)


def road_surface_y(x):
    low, high, ramp = ROAD_Y, CROSSING_SURFACE_Y, 0.35
    left = MAIN_DOWN_X - TRACK_TILE_WIDTH / 2.0 - 0.1
    right = MAIN_UP_X + TRACK_TILE_WIDTH / 2.0 + 0.1
    if left <= x <= right:
        return high
    d = (left - x) if x < left else (x - right)
    return high - (high - low) * min(1.0, d / ramp)


def update_bridge_traffic(B, dt, crossing_blocked):
    """Move both traffic streams in a normalized road coordinate.

    A car that has not crossed its stop line brakes toward it. A car already
    committed to the crossing is never trapped there; it clears the full road
    corridor before the barriers are allowed to descend.
    """
    for direction in (1, -1):
        stop_u = _bridge_stop_u(B, direction)
        cars = sorted((c for c in B["cars"] if c["dir"] == direction),
                      key=lambda c: -c["u"])
        leader = None
        for car in cars:
            half = float(car["half"])
            v = max(0.0, float(car["v"]))
            front = car["u"] + half
            limit = None

            # Stop before the entrance gate. Once the front has passed the
            # stop line, the vehicle is committed and must finish crossing.
            if crossing_blocked and front <= stop_u + 1e-6:
                car["waiting"] = True
                limit = stop_u
            else:
                car["waiting"] = False

            if leader is not None:
                behind_leader = leader["u"] - leader["half"] - CAR_GAP
                limit = behind_leader if limit is None else min(limit, behind_leader)

            if limit is None:
                target = CAR_CRUISE_SPEED
            else:
                distance = max(0.0, limit - front)
                target = min(CAR_CRUISE_SPEED, math.sqrt(2.0 * CAR_BRAKE * distance))

            if v < target:
                v = min(target, v + CAR_ACCEL * dt)
            else:
                v = max(target, v - CAR_BRAKE * 2.0 * dt)

            car["u"] += v * dt
            if limit is not None and car["u"] + half > limit:
                car["u"] = limit - half
                v = 0.0
            car["v"] = v
            leader = car

        # Recycle only after the complete vehicle has cleared the far side.
        for car in cars:
            exit_u = max(_bridge_exit_u(B, direction),
                         B["gate_out_x"] if direction > 0 else -B["gate_in_x"])
            if car["u"] - car["half"] > exit_u:
                spawn = min(_bridge_spawn_u(B, direction), stop_u - 1.0) - car["half"]
                for other in cars:
                    if other is not car and other["u"] < 0.0:
                        spawn = min(spawn, other["u"] - other["half"] - CAR_GAP - car["half"])
                car["u"], car["v"], car["waiting"] = spawn, CAR_CRUISE_SPEED * 0.5, False


def _bridge_gate_arm_overlaps_car(car, gate_x, gate_z, direction, lane=BRIDGE_ROAD_Z_OFFSET):
    """True when the physical vehicle body intersects the swept gate-arm line."""
    centre_x = float(car["dir"]) * float(car["u"])
    half_length = float(car.get("half", 2.5)) + 0.25
    model = CAR_MODELS.get(car.get("name"))
    half_width = max(0.85, float(getattr(model, "width", 2.0)) * 0.5)
    car_z = lane + 1.5 * float(car["dir"])
    car_z0, car_z1 = car_z - half_width, car_z + half_width
    arm_z1 = gate_z + float(direction) * 4.2
    arm_z0, arm_z1 = min(gate_z, arm_z1), max(gate_z, arm_z1)
    x_overlap = (centre_x - half_length <= gate_x + 0.30 and
                 centre_x + half_length >= gate_x - 0.30)
    z_overlap = (car_z1 >= arm_z0 - 0.12 and car_z0 <= arm_z1 + 0.12)
    return x_overlap and z_overlap


def update_crossing(B, dt, train_near):
    """Dynamic level-crossing interlocking; barriers never descend through a vehicle.

    The warning sequence begins before a train reaches the crossing.  Vehicles that
    have already entered the crossing are allowed to clear it.  The full vehicle
    bodies and both arm-swept areas are checked before lowering either barrier.
    """
    if train_near:
        if B["light"] == "green":
            B["light"], B["timer"] = "yellow", 2.5
        elif B["light"] == "yellow":
            B["timer"] = max(0.0, B["timer"] - dt)
            if B["timer"] <= 0.0:
                B["light"] = "red"
    else:
        B["light"], B["timer"] = "green", 0.0

    max_half = max(CAR_TARGET_LENGTH.values()) * 0.5
    lane = B.get("road_z", BRIDGE_ROAD_Z_OFFSET)
    gate_in_x, gate_out_x = B["gate_in_x"], B["gate_out_x"]
    corridor_lo = gate_in_x - max_half - 0.50
    corridor_hi = gate_out_x + max_half + 0.50
    car_in_corridor = False
    gate_in_occupied = False
    gate_out_occupied = False
    for car in B["cars"]:
        centre_x = float(car["dir"]) * float(car["u"])
        half = float(car.get("half", max_half))
        body_lo, body_hi = centre_x - half, centre_x + half
        if body_hi >= corridor_lo and body_lo <= corridor_hi:
            car_in_corridor = True
        if _bridge_gate_arm_overlaps_car(
                car, gate_in_x, lane + 2.5, -1.0, lane):
            gate_in_occupied = True
        if _bridge_gate_arm_overlaps_car(
                car, gate_out_x, lane - 2.5, 1.0, lane):
            gate_out_occupied = True

    red = B["light"] == "red"
    # Both arms stay raised while any vehicle body remains in the swept road
    # crossing.  If a vehicle is detected at an arm, that arm immediately raises.
    crossing_clear = not car_in_corridor
    target_in = 0.0 if red and crossing_clear and not gate_in_occupied else GATE_UP_DEG
    target_out = 0.0 if red and crossing_clear and not gate_out_occupied else GATE_UP_DEG

    step_down = 38.0 * max(0.0, dt)
    step_up = 150.0 * max(0.0, dt)
    for gate_key, target, occupied in (("gate_in", target_in, gate_in_occupied or car_in_corridor),
                                       ("gate_out", target_out, gate_out_occupied or car_in_corridor)):
        current = float(B[gate_key])
        step = step_up if occupied and target >= current else step_down
        B[gate_key] = current + max(-step, min(step, target - current))
    B["cars_on_crossing"] = car_in_corridor
    B["gate_clearance_proved"] = crossing_clear and not gate_in_occupied and not gate_out_occupied


def _ambient_roads():
    yards = [(m - STATION_YARD_RADIUS_M, m + STATION_YARD_RADIUS_M) for m in STATION_POSITIONS_M]
    roads = [(left, right, start, end) for lo, hi in URBAN_SECTIONS
             for start, end in _free_segments(lo, hi, yards) if end - start >= 12
             for left, right in AMBIENT_LANES]
    for item in _builder_environment_items():
        if item["zone"] == "road":
            (left, lo), (right, hi) = item["p0"], item["p1"]
            if right > left and hi - lo >= 12:
                pad = (right - left) * 0.25
                roads.append((left + pad, right - pad, lo, hi))
    return roads


def _crossing_track_geometry():
    return tuple((item["type"], item.get("style"), tuple(item["p0"]), tuple(item["p1"]))
                 for item in BUILDER_ITEMS if item["type"] in ("track", "points"))


def _ambient_crossings(x, right=None):
    """Share the crossing intervals between the road, gates and traffic."""
    return iter(_ambient_crossing_intervals(_crossing_track_geometry(), x, x if right is None else right))


@lru_cache(maxsize=256)
def _ambient_crossing_intervals(geometry, x, right):
    intervals = []
    for kind, style, p0, p1 in geometry:
        (x0, m0), (x1, m1) = p0, p1
        if x0 == x1 or min(x0, x1) > right or max(x0, x1) < x:
            continue
        item = {"type": kind, "style": style, "p0": p0, "p1": p1}
        bounds = []
        for target in (x - 3.0, right + 3.0):
            a, b = (m0, m1) if x0 <= x1 else (m1, m0)
            for _ in range(18):
                mid = (a + b) / 2
                if _builder_curve_x_at_chainage(item, mid) < target:
                    a = mid
                else:
                    b = mid
            bounds.append((a + b) / 2)
        intervals.append(tuple(sorted(bounds)))
    return tuple(intervals)


def _crossing_road_height(chainage, spans, base_y):
    """Raise asphalt over the ties while leaving the railheads exposed."""
    height = base_y
    for start, end in spans:
        distance = max(start - chainage, chainage - end, 0.0)
        blend = max(0.0, 1.0 - distance / 15.0)
        height = max(height, base_y + (RAIL_TOP_Y - 0.035 - base_y) * blend)
    return height


def _draw_crossing_pavement(left, right, m0, m1, off, base_y):
    spans = tuple(_ambient_crossings(left, right))
    if not spans:
        return
    breakpoints = {m0, m1}
    for start, end in spans:
        breakpoints.update(m for m in (start - 15.0, start, end, end + 15.0) if m0 < m < m1)
    samples = sorted(breakpoints)
    glBegin(GL_QUADS)
    glNormal3f(0.0, 1.0, 0.0)
    for a, b in zip(samples, samples[1:]):
        ya = _crossing_road_height(a, spans, base_y)
        yb = _crossing_road_height(b, spans, base_y)
        if max(ya, yb) <= base_y:
            continue
        za = (progress_m - a) / SCENE_METERS_PER_UNIT - off
        zb = (progress_m - b) / SCENE_METERS_PER_UNIT - off
        # Match the existing asphalt mapping at the road surface.
        for x, y, z in ((left, ya, za), (right, ya, za), (right, yb, zb), (left, yb, zb)):
            glTexCoord2f(z / 8.0, x / 8.0)
            glVertex3f(x, y + 0.001, z)
    glEnd()


def _road_edge_segments(edge, za, zb, off):
    gaps = [((progress_m - hi) / SCENE_METERS_PER_UNIT - off,
             (progress_m - lo) / SCENE_METERS_PER_UNIT - off)
            for lo, hi in _ambient_crossings(edge)]
    return _free_segments(za, zb, gaps)


def _ambient_crossing_occupied(x, lo, hi):
    m = (lo + hi) / 2.0
    trains = [(progress_m, 1, speed, line_offset_at)]
    trains.extend((train["progress_m"], train["direction"], train["speed_kmh"],
                   lambda p, train=train: track_offset_for_train(train, p))
                  for train in AI_FLEET if train.get("active"))
    for p, direction, speed_kmh, alignment in trains:
        front = _front_position_m(p, direction)
        tail = p - direction * TRAIN_REAR_Z * SCENE_METERS_PER_UNIT
        approach = lo if direction > 0 else hi
        departure = hi if direction > 0 else lo
        warning = 220 + speed_kmh / 3.6 * SPEED_DISTANCE_SCALE * (12 + (hi - lo) / 25)
        if (direction * (approach - front) <= warning
                and direction * (departure - tail) >= -8
                and abs(alignment(m) - x) < 4.2):
            return True
    return False


def _ambient_gate_stop(lo, hi, direction):
    return lo - AMBIENT_GATE_STOP_M if direction > 0 else hi + AMBIENT_GATE_STOP_M


def _update_ambient_gates(road, road_cars, dt):
    left, right, start, end = road
    lane_crossings = [(x, lo, hi) for x in (left, right) for lo, hi in _ambient_crossings(x)]
    for lo, hi in dict.fromkeys(_ambient_crossings(left, right)):
        if hi <= start or lo >= end:
            continue
        key = (road, lo, hi)
        gate = AMBIENT_CROSSING_GATES.get(key, {"angle": GATE_UP_DEG})
        train_near = any(a <= hi and b >= lo and _ambient_crossing_occupied(x, a, b)
                         for x, a, b in lane_crossings)
        # A committed car can cross the track and clear the exit arm before
        # either arm descends.
        car_committed = False
        for car in road_cars:
            direction = car["dir"]
            entry = _ambient_gate_stop(lo, hi, direction)
            exit_gate = (hi if direction > 0 else lo) + direction * AMBIENT_GATE_OFFSET_M
            half_length = CAR_TARGET_LENGTH[car["name"]] * SCENE_METERS_PER_UNIT / 2
            if 1e-7 < direction * (car["m"] - entry) <= direction * (exit_gate - entry) + half_length:
                car_committed = True
                break
        target = 0.0 if train_near and not car_committed else GATE_UP_DEG
        gate["angle"] += _clamp(target - gate["angle"], -55.0 * dt, 65.0 * dt)
        gate["red"] = train_near or gate["angle"] < GATE_UP_DEG
        yield key, gate


def update_ambient_traffic(dt):
    cars = {(car["road"], car["lane"]): car for car in ambient_cars}
    gates = {}
    ambient_cars[:] = []
    for road in dict.fromkeys(_ambient_roads()):
        left, right, start, end = road
        road_cars = []
        for lane, x in enumerate((left, right)):
            car = cars.get((road, lane), {"road": road, "lane": lane, "x": x,
                                        "dir": 1 if lane == 0 else -1,
                                        "name": ("jeep", "van")[lane], "v": 0.0,
                                        "m": start + (end - start) * (0.40 + 0.24 * lane)})
            road_cars.append(car)
        road_gates = dict(_update_ambient_gates(road, road_cars, dt))
        gates.update(road_gates)
        for car in road_cars:
            direction = car["dir"]
            m = car["m"]
            stop = end - 3 if direction > 0 else start + 3
            room = direction * (stop - m)
            for (_, lo, hi), gate in road_gates.items():
                stop_line = _ambient_gate_stop(lo, hi, direction)
                gap = direction * (stop_line - m)
                # A car already over the stop line can clear the railway.
                if -1e-8 <= gap < room and gate["red"]:
                    room = gap
            target = min(8.0, math.sqrt(2 * 5.0 * max(0.0, room / SCENE_METERS_PER_UNIT)))
            car["v"] += _clamp(target - car["v"], -5.0 * dt, 2.0 * dt)
            car["m"] += direction * min(max(0.0, room), car["v"] * dt * SCENE_METERS_PER_UNIT)
            if abs(car["m"] - stop) < 0.02:
                car["dir"] = -direction
                car["v"] = 0.0
            ambient_cars.append(car)
    AMBIENT_CROSSING_GATES.clear()
    AMBIENT_CROSSING_GATES.update(gates)


def _build_bridge_list(steel_idx):
    half = BRIDGE_DECK_LENGTH / 2.0
    deck_x = (BR_LEFT + BR_RIGHT) / 2.0
    steel = STEEL_COLOURS[steel_idx % len(STEEL_COLOURS)]

    def geometry():
        tex_box(deck_x, BALLAST_TOP_Y - 0.15, 0.0, BR_WIDTH, 0.28, BRIDGE_DECK_LENGTH, (0.30, 0.32, 0.35), "metal", 2.0)
        for pz in (-8.0, 0.0, 8.0):
            tex_box(deck_x, -0.25, pz, BR_WIDTH - 1.0, 0.74, 1.4, (1.0, 1.0, 1.0), "stone", 2.0)
        for sz in (-half + 0.25, half - 0.25):
            tex_box(deck_x, 0.12, sz, BR_WIDTH + 0.5, 0.28, 0.5, (1.0, 1.0, 1.0), "stone", 2.0)
        panels = 8
        pitch = BRIDGE_DECK_LENGTH / panels
        for x in (BR_LEFT, BR_RIGHT):
            _beam((x, 0.55, -half), (x, 0.55, half), 0.30, steel)
            _beam((x, 4.70, -half), (x, 4.70, half), 0.30, steel)
            for k in range(panels + 1):
                z = -half + k * pitch
                _beam((x, 0.55, z), (x, 4.70, z), 0.24, steel)
            for k in range(panels):
                z0, z1 = -half + k * pitch, -half + (k + 1) * pitch
                if k % 2 == 0:
                    _beam((x, 0.55, z0), (x, 4.70, z1), 0.20, steel)
                else:
                    _beam((x, 4.70, z0), (x, 0.55, z1), 0.20, steel)
        for k in range(0, panels + 1, 2):
            z = -half + k * pitch
            _beam((BR_LEFT, 4.70, z), (BR_RIGHT, 4.70, z), 0.22, steel)

    return compile_static(geometry)


def _lamp_disc(x, y, r, rgb, lit):
    glPushMatrix()
    glTranslatef(x, y, 0.0)
    if lit:
        shader_uniform("uLighting", 0)
        glColor3f(*rgb)
        gluDisk(quadric, 0.0, r, 18, 1)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE)
        glDepthMask(GL_FALSE)
        glBegin(GL_TRIANGLE_FAN)
        glColor4f(rgb[0], rgb[1], rgb[2], 0.55)
        glVertex3f(0.0, 0.0, 0.02)
        glColor4f(rgb[0], rgb[1], rgb[2], 0.0)
        for k in range(17):
            a = 2.0 * math.pi * k / 16.0
            glVertex3f(math.cos(a) * r * 3.2, math.sin(a) * r * 3.2, 0.02)
        glEnd()
        glDepthMask(GL_TRUE)
        glDisable(GL_BLEND)
        shader_uniform("uLighting", 1)
    else:
        glColor3f(rgb[0] * 0.14, rgb[1] * 0.14, rgb[2] * 0.14)
        gluDisk(quadric, 0.0, r, 18, 1)
    glPopMatrix()


def _signal_head(x, y, z, yaw, aspect, r):
    pitch = r * 2.55
    height = 3 * pitch + 0.16
    glPushMatrix()
    glTranslatef(x, y, z)
    glRotatef(yaw, 0.0, 1.0, 0.0)
    box(0.0, 0.0, -0.03, r * 2 + 0.5, height + 0.12, 0.10, (0.90, 0.90, 0.90))
    box(0.0, 0.0, 0.0, r * 2 + 0.36, height, 0.16, BLACK)
    for n, name in enumerate(("red", "yellow", "green")):
        ly = height / 2.0 - 0.08 - r - n * pitch
        box(0.0, ly + r * 1.15, 0.14, r * 1.9, 0.04, 0.2, BLACK)
        glPushMatrix()
        glTranslatef(0.0, 0.0, 0.09)
        _lamp_disc(0.0, ly, r, _ASPECT_RGB[name], aspect == name)
        glPopMatrix()
    glPopMatrix()


def _gate_arm(x, z_post, direction, angle_deg, lit, length=4.2, yaw=0.0):
    box(x, 0.45, z_post, 0.5, 0.9, 0.5, (0.78, 0.78, 0.76))
    glPushMatrix()
    glTranslatef(x, 1.0, z_post)
    if yaw:
        glRotatef(yaw, 0.0, 1.0, 0.0)
    glRotatef(-direction * angle_deg, 1.0, 0.0, 0.0)
    begin_textured()
    tex_box(0.0, 0.0, direction * length / 2.0, 0.10, 0.10, length, (1.0, 1.0, 1.0), "stripes", 0.9)
    end_textured()
    if lit:
        shader_uniform("uLighting", 0)
        sphere(0.0, 0.10, direction * (length - 0.15), 0.10, (1.0, 0.15, 0.1), 10, 8)
        shader_uniform("uLighting", 1)
    else:
        sphere(0.0, 0.10, direction * (length - 0.15), 0.10, (0.35, 0.05, 0.04), 10, 8)
    glPopMatrix()


def _crossing_post(x, z, yaw, light, flash):
    glPushMatrix()
    glTranslatef(x, 0.0, z)
    glRotatef(yaw, 0.0, 1.0, 0.0)
    box(0.0, 1.7, 0.0, 0.14, 3.4, 0.14, (0.25, 0.27, 0.30), "metal")
    _signal_head(0.0, 3.05, 0.0, 0.0, light, 0.13)
    glPushMatrix()
    glTranslatef(0.0, 2.15, 0.1)
    for ang in (35.0, -35.0):
        glPushMatrix()
        glRotatef(ang, 0.0, 0.0, 1.0)
        box(0.0, 0.0, 0.0, 1.25, 0.16, 0.05, (0.96, 0.96, 0.96))
        glPopMatrix()
    glPopMatrix()
    box(0.0, 1.55, 0.04, 0.95, 0.12, 0.08, BLACK)
    for k, lx in enumerate((-0.32, 0.32)):
        glPushMatrix()
        glTranslatef(lx, 1.55, 0.09)
        _lamp_disc(0.0, 0.0, 0.11, _ASPECT_RGB["red"], light == "red" and (flash == k))
        glPopMatrix()
    glPopMatrix()


def draw_crossing_equipment(B, flash):
    lane = B.get("road_z", BRIDGE_ROAD_Z_OFFSET)
    light = B["light"]
    if light == "green" and min(B["gate_in"], B["gate_out"]) < GATE_UP_DEG:
        light = "red"
    gate_in_x, gate_out_x = B["gate_in_x"], B["gate_out_x"]
    _crossing_post(gate_in_x, lane + 2.5, -90.0, light, flash)
    _crossing_post(gate_out_x, lane - 2.5, 90.0, light, flash)
    red = light == "red"
    _gate_arm(gate_in_x, lane + 2.5, -1.0, B["gate_in"], red and flash == 0)
    _gate_arm(gate_out_x, lane - 2.5, 1.0, B["gate_out"], red and flash == 1)


def _bridge_rail_openings(bridge_m, z0, z1):
    """Rail clearance across the full depth of a bridge obstacle."""
    m0 = bridge_m - z1 * SCENE_METERS_PER_UNIT
    m1 = bridge_m - z0 * SCENE_METERS_PER_UNIT
    margin = CUSTOM_BRIDGE_TRACK_HALF_WIDTH + 0.30
    openings = list(_custom_track_corridors(m0, m1, margin))
    for m in (m0, m1):
        shift = _mainline_offset(m)
        openings.extend((x + shift - margin, x + shift + margin) for x in (MAIN_UP_X, MAIN_DOWN_X))
        if in_any_station_yard_zone(m):
            openings.extend((x - margin, x + margin) for x in LINE_X[2:])
    return openings


def _bridge_wall_segments(bridge_m, z0, z1):
    """Leave rail and road openings while retaining the rest of the parapet."""
    gaps = [(-8.0, 3.6),
            (STREET_L[0] - 1.8, STREET_L[1] + 1.8),
            (STREET_R[0] - 1.8, STREET_R[1] + 1.8)]
    gaps.extend(_bridge_rail_openings(bridge_m, z0, z1))
    return [(a, b) for a, b in _free_segments(-95.0, 95.0, gaps) if b - a > 0.25]


def _build_bridge_approaches(bridge_m):
    half = BRIDGE_DECK_LENGTH / 2.0
    lane = BRIDGE_ROAD_Z_OFFSET
    for wz in (-half - 0.3, half + 0.3):
        for xa, xb in _bridge_wall_segments(bridge_m, wz - 0.30, wz + 0.30):
            tex_box((xa + xb) / 2.0, 0.43, wz, xb - xa, 0.9, 0.6, (1.0, 1.0, 1.0), "stone", 2.0)
    glBindTexture(GL_TEXTURE_2D, _tex_id("sidewalk"))
    glBegin(GL_QUADS)
    for za, zb in ((-half - 0.6 - 2.6, -half - 0.6), (half + 0.6, half + 0.6 + 2.6)):
        for xa, xb in _bridge_wall_segments(bridge_m, za, zb):
            _hquad(xa, xb, za, zb, 0.08, za / 4.0, zb / 4.0, xa / 4.0, xb / 4.0, "z")
    glEnd()

    glBindTexture(GL_TEXTURE_2D, _tex_id("asphalt"))
    glBegin(GL_QUADS)
    _hquad(-95.0, 95.0, lane - 3.0, lane + 3.0, ROAD_Y, -95.0 / 8.0, 95.0 / 8.0, 0.0, 1.0, "x")
    for cx in (MAIN_UP_X, MAIN_DOWN_X):
        for xa, xb in ((cx - 2.3, cx - 1.24), (cx - 1.0, cx + 1.0), (cx + 1.24, cx + 2.3)):
            _hquad(xa, xb, lane - 3.0, lane + 3.0, CROSSING_SURFACE_Y, xa / 8.0, xb / 8.0, 0.0, 1.0, "x")
    glEnd()

    # Reinstate the two continuous safety edges of the transverse vehicle bridge.
    # These run parallel to vehicle travel and do not form a wall across either approach.
    for edge_z in (lane - 2.92, lane + 2.92):
        openings = _bridge_rail_openings(bridge_m, edge_z - 0.12, edge_z + 0.12)
        for left, right in _free_segments(-95.0, 95.0, openings):
            box((left + right) / 2, ROAD_Y + 0.12, edge_z, right - left, 0.24, 0.20,
                (0.42, 0.45, 0.48), 'concrete')
            _beam((left, ROAD_Y + 0.72, edge_z), (right, ROAD_Y + 0.72, edge_z),
                  0.11, (0.25, 0.30, 0.34), 'metal')
        for post_x in np.arange(-93.0, 95.0, 5.0):
            if any(left <= post_x <= right for left, right in openings):
                continue
            box(float(post_x), ROAD_Y + 0.43, edge_z, 0.10, 0.60, 0.10,
                (0.30, 0.34, 0.38), 'metal')


def draw_bridge(B, z):
    half = BRIDGE_DECK_LENGTH / 2.0
    now = glfw.get_time()
    lane = BRIDGE_ROAD_Z_OFFSET
    flash = int(now * 2.0) % 2
    key = B["steel"]
    if key not in BRIDGE_LISTS:
        BRIDGE_LISTS[key] = _build_bridge_list(key)

    bridge_m = B["dist"]
    geometry = _crossing_track_geometry()
    cached_geometry, approaches = BRIDGE_APPROACH_LISTS.get(bridge_m, (None, None))
    if cached_geometry != geometry:
        if approaches is not None:
            glDeleteLists(approaches, 1)
        approaches = compile_static(_build_bridge_approaches, bridge_m)
        BRIDGE_APPROACH_LISTS[bridge_m] = geometry, approaches

    glPushMatrix()
    glTranslatef(0.0, 0.0, z)
    begin_textured()
    glColor3f(1.0, 1.0, 1.0)
    glBindTexture(GL_TEXTURE_2D, _tex_id("water"))
    glBegin(GL_QUADS)
    _hquad(-95.0, 95.0, -half, half, 0.0, -half / 12.0, half / 12.0,
           -95.0 / 12.0 + now * 0.02, 95.0 / 12.0 + now * 0.02, "z")
    glEnd()
    glCallList(approaches)

    glPushMatrix()
    for span in _builder_custom_bridge_specs():
        if span["mode"] == "merged" and span["bridge_m"] == B["dist"]:
            glTranslatef((span["x0"] + span["x1"]) / 2, 0, 0)
            glScalef((span["x1"] - span["x0"]) / (BR_RIGHT - BR_LEFT), 1, 1)
            glTranslatef(-(BR_LEFT + BR_RIGHT) / 2, 0, 0)
            break
    glCallList(BRIDGE_LISTS[key])
    glPopMatrix()
    if B.get("kind") == "tunnel":
        _draw_tunnel_portals()
    end_textured()

    palms = []
    north_z, south_z = -half - 1.9, half + 1.9
    north_openings = _bridge_rail_openings(B["dist"], north_z - 0.5, north_z + 0.5)
    south_openings = _bridge_rail_openings(B["dist"], south_z - 0.5, south_z + 0.5)
    for k in range(-7, 8):
        px = k * 10.0 + 4.0
        if -9.5 < px < 4.5:
            continue
        if not any(lo <= px <= hi for lo, hi in south_openings):
            palms.append((px, south_z, k % 3))
        if not any(lo <= px + 5.0 <= hi for lo, hi in north_openings):
            palms.append((px + 5.0, north_z, (k + 1) % 3))
    draw_palms(palms)

    draw_crossing_equipment(B, flash)
    _vehicles_state(True)
    for car in B["cars"]:
        x = car["dir"] * car["u"]
        draw_obj_vehicle(car["name"], x, road_surface_y(x), lane + 1.5 * car["dir"],
                         facing=car["dir"], state=False)
    _vehicles_state(False)
    glPopMatrix()


def _bridge_visible_to_scene(B, distance=RIVER_VISIBLE_M):
    """A bridge is rendered when the player or any scheduled service is nearby."""
    distance += B.get("half", 0.0) * SCENE_METERS_PER_UNIT
    player_close = abs(progress_m - B["dist"]) <= distance
    ai_close = any(train.get("active") and
                   abs(train["progress_m"] - B["dist"]) <= distance
                   for train in AI_FLEET)
    return player_close or ai_close


def _river_cuts_local(off):
    half = BRIDGE_DECK_LENGTH / 2.0
    cuts = []
    for B in BRIDGES:
        if _bridge_visible_to_scene(B):
            rz = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT - off
            cuts.append((rz - half, rz + half))
    return cuts


def _road_bridge_centres(off):
    """Local Z centres for the road decks aligned with the four ambient traffic lanes."""
    half = BRIDGE_DECK_LENGTH / 2.0
    centres = []
    yard_zones = _station_yard_zones_local(off)
    for B in BRIDGES:
        # Road traffic uses an exposed deck at bridge sites; tunnel sites keep
        # their portal/tunnel treatment and do not receive a floating deck.
        if B.get("kind", "bridge") == "tunnel":
            continue
        if _bridge_visible_to_scene(B):
            rz = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT - off
            deck_span = half + ROAD_BRIDGE_RAMP
            if any(rz + deck_span >= lo and rz - deck_span <= hi for lo, hi in yard_zones):
                continue
            centres.append((B, rz, deck_span))
    return centres


def _road_bridge_height(z, off):
    """Return road height when z lies on a bridge/ramp, otherwise None."""
    half = BRIDGE_DECK_LENGTH / 2.0
    for _B, centre_z, extent in _road_bridge_centres(off):
        d = abs(z - centre_z)
        if d <= extent + 1e-6:
            if d <= half:
                return ROAD_BRIDGE_Y
            t = (d - half) / max(ROAD_BRIDGE_RAMP, 1e-6)
            smooth = t * t * (3.0 - 2.0 * t)
            return ROAD_BRIDGE_Y * (1.0 - smooth) + ROAD_GROUND_Y * smooth
    return None


def _draw_road_bridge_spans(off):
    """Draw one reusable roadway mesh at each visible riverside road crossing."""
    global ROAD_BRIDGE_SPAN_LIST
    centres = _road_bridge_centres(off)
    if not centres:
        return
    if ROAD_BRIDGE_SPAN_LIST is None:
        ROAD_BRIDGE_SPAN_LIST = compile_static(_build_road_bridge_span)
    begin_textured()
    for _, centre_z, _ in centres:
        glPushMatrix()
        glTranslatef(0, 0, centre_z)
        glCallList(ROAD_BRIDGE_SPAN_LIST)
        glPopMatrix()


def _build_road_bridge_span():
    half = BRIDGE_DECK_LENGTH / 2.0
    extent = half + ROAD_BRIDGE_RAMP
    z_outer0, z_inner0 = -extent, -half
    z_inner1, z_outer1 = half, extent
    for xa, xb in (STREET_R, STREET_L):
        # Reinforced central deck slab, with tapered concrete approaches.
        tex_box((xa + xb) * 0.5, ROAD_BRIDGE_Y - 0.13, 0.0,
                xb - xa, 0.26, BRIDGE_DECK_LENGTH,
                (0.42, 0.45, 0.48), "concrete", 3.0)

        glBindTexture(GL_TEXTURE_2D, _tex_id("asphalt"))
        glColor3f(1.0, 1.0, 1.0)
        glBegin(GL_QUADS)
        # Approach ramp: ground level at the far end, bridge level at the river edge.
        glNormal3f(0.0, 1.0, 0.0)
        glTexCoord2f(xa / 8.0, z_outer0 / 8.0); glVertex3f(xa, ROAD_GROUND_Y, z_outer0)
        glTexCoord2f(xb / 8.0, z_outer0 / 8.0); glVertex3f(xb, ROAD_GROUND_Y, z_outer0)
        glTexCoord2f(xb / 8.0, z_inner0 / 8.0); glVertex3f(xb, ROAD_BRIDGE_Y, z_inner0)
        glTexCoord2f(xa / 8.0, z_inner0 / 8.0); glVertex3f(xa, ROAD_BRIDGE_Y, z_inner0)
        # Asphalt running surface over the main span.
        glTexCoord2f(xa / 8.0, z_inner0 / 8.0); glVertex3f(xa, ROAD_BRIDGE_Y + 0.004, z_inner0)
        glTexCoord2f(xb / 8.0, z_inner0 / 8.0); glVertex3f(xb, ROAD_BRIDGE_Y + 0.004, z_inner0)
        glTexCoord2f(xb / 8.0, z_inner1 / 8.0); glVertex3f(xb, ROAD_BRIDGE_Y + 0.004, z_inner1)
        glTexCoord2f(xa / 8.0, z_inner1 / 8.0); glVertex3f(xa, ROAD_BRIDGE_Y + 0.004, z_inner1)
        # Far-side approach ramp.
        glTexCoord2f(xa / 8.0, z_inner1 / 8.0); glVertex3f(xa, ROAD_BRIDGE_Y, z_inner1)
        glTexCoord2f(xb / 8.0, z_inner1 / 8.0); glVertex3f(xb, ROAD_BRIDGE_Y, z_inner1)
        glTexCoord2f(xb / 8.0, z_outer1 / 8.0); glVertex3f(xb, ROAD_GROUND_Y, z_outer1)
        glTexCoord2f(xa / 8.0, z_outer1 / 8.0); glVertex3f(xa, ROAD_GROUND_Y, z_outer1)
        glEnd()
        glBindTexture(GL_TEXTURE_2D, 0)
        glDisable(GL_TEXTURE_2D)

        # Dashed centre line follows the two traffic directions across the bridge.
        mid_x = (xa + xb) * 0.5
        for dash_z in np.arange(z_inner0 + 1.0, z_inner1 - 0.5, 4.0):
            box(mid_x, ROAD_BRIDGE_Y + 0.008, float(dash_z),
                0.075, 0.018, 1.65, (0.92, 0.88, 0.70), None)

        # Restore guardrails along the two outer edges of each road deck and ramps.
        # They run parallel to traffic; no transverse end wall is placed in front
        # of approaching cars. A small opening is retained at the road junction.
        for edge_x in (xa + 0.10, xb - 0.10):
            for za, zb in _free_segments(z_outer0, z_outer1,
                                          [(BRIDGE_ROAD_Z_OFFSET - 2.8,
                                            BRIDGE_ROAD_Z_OFFSET + 2.8)]):
                box(edge_x, ROAD_GROUND_Y + 0.13, (za + zb) * 0.5,
                    0.14, 0.26, zb - za, (0.42, 0.45, 0.48), 'concrete')
                _beam((edge_x, ROAD_GROUND_Y + 0.76, za),
                      (edge_x, ROAD_GROUND_Y + 0.76, zb), 0.10,
                      (0.25, 0.30, 0.34), 'metal')
                for post_z in np.arange(za + 0.4, zb, 3.5):
                    box(edge_x, ROAD_GROUND_Y + 0.48, float(post_z),
                        0.10, 0.72, 0.10, (0.30, 0.34, 0.38), 'metal')


def _station_yard_zones_local(off):
    """Road/building exclusion bands around station approach and departure turnouts."""
    yard_half_units = STATION_YARD_RADIUS_M / SCENE_METERS_PER_UNIT
    zones = []
    visible_route_range_m = max(abs(VISIBLE_Z_MIN), abs(VISIBLE_Z_MAX)) * SCENE_METERS_PER_UNIT
    for station_m in STATION_POSITIONS_M:
        if abs(progress_m - station_m) > visible_route_range_m + STATION_YARD_RADIUS_M:
            continue
        centre_z = (progress_m - station_m) / SCENE_METERS_PER_UNIT - off
        lo, hi = centre_z - yard_half_units, centre_z + yard_half_units
        if hi >= TRACK_Z_MIN and lo <= TRACK_Z_MAX:
            zones.append((lo, hi))
    return zones


def _scenery_zones(off):
    cuts, skips = [], []
    for lo0, hi0 in _river_cuts_local(off):
        lo, hi = lo0 - 3.4, hi0 + 3.4
        cuts.append((lo, hi))
        skips.append((lo - 3.0, hi + 3.0))
        lane = (lo0 + hi0) / 2.0 + BRIDGE_ROAD_Z_OFFSET
        skips.append((lane - 5.2, lane + 5.2))
    for dist in STATION_POSITIONS_M:
        if abs(progress_m - dist) <= 1000:
            zc = (progress_m - dist) / SCENE_METERS_PER_UNIT - off
            cuts.append((zc - 24.0, zc + 24.0))
            skips.append((zc - 24.0, zc + 24.0))

    # Hide roadside pavement, traffic, roadside buildings and street furniture
    # throughout station approach/departure yards, while leaving the railway visible.
    yard_zones = _station_yard_zones_local(off)
    cuts.extend(yard_zones)
    skips.extend(yard_zones)
    return cuts, skips


def _lamp_geometry(arm):
    box(0.0, 3.0, 0.0, .10, 6.0, .10, (.22, .24, .27), 'metal')
    box(arm * 0.9, 6.0, 0.0, 1.8, .08, .08, (.22, .24, .27), 'metal')
    sphere(arm * 1.7, 5.9, 0.0, .22, (1.0, .80, .45), 14, 10)


def draw_street_lamp_lights(points):
    """Add visible warm light cones and pools under roadside lamps at night."""
    if not night_mode or not points:
        return
    shader_uniform("uLighting", 0)
    shader_uniform("uUseTexture", 0)
    glDisable(GL_TEXTURE_2D)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE)
    glDepthMask(GL_FALSE)

    for x, z in points:
        # Warm bulb: this is an emissive-looking source, not a dark shaded sphere.
        glColor3f(1.0, 0.82, 0.48)
        sphere(x, 5.88, z, 0.19, (1.0, 0.82, 0.48), 14, 10)

        # Soft cone from the lamp head to the street/sidewalk below.
        glBegin(GL_TRIANGLE_FAN)
        glColor4f(1.0, 0.76, 0.38, 0.060)
        glVertex3f(x, 5.78, z)
        for i in range(33):
            a = 2.0 * math.pi * i / 32.0
            glColor4f(1.0, 0.70, 0.30, 0.0)
            glVertex3f(x + math.cos(a) * 4.2, 0.145, z + math.sin(a) * 5.8)
        glEnd()

        # A shallow radial pool makes the asphalt visibly catch the lamp light.
        glBegin(GL_TRIANGLE_FAN)
        glColor4f(1.0, 0.73, 0.37, 0.115)
        glVertex3f(x, 0.061, z)
        for i in range(33):
            a = 2.0 * math.pi * i / 32.0
            glColor4f(1.0, 0.70, 0.34, 0.0)
            glVertex3f(x + math.cos(a) * 5.0, 0.061, z + math.sin(a) * 7.5)
        glEnd()

    glDepthMask(GL_TRUE)
    glDisable(GL_BLEND)
    shader_uniform("uLighting", 1)


def _draw_station_yard_barriers(off):
    """Solid visual barriers screen road traffic from station turnout corridors."""
    yard_zones = _station_yard_zones_local(off)
    if not yard_zones:
        return

    # Keep clear of the outermost siding ballast while leaving a small gap before roads.
    left_x = min(LINE_X) - TRACK_TILE_WIDTH * 0.5 - 0.85
    right_x = max(LINE_X) + TRACK_TILE_WIDTH * 0.5 + 0.45
    river_cuts = _river_cuts_local(off)
    tunnel_cuts = []
    for B in BRIDGES:
        if B.get("kind") == "tunnel" and _bridge_visible_to_scene(B):
            zc = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT - off
            tunnel_cuts.append((zc - TUNNEL_PORTAL_Z, zc + TUNNEL_PORTAL_Z))

    for yard_lo, yard_hi in yard_zones:
        lo, hi = max(TRACK_Z_MIN, yard_lo), min(TRACK_Z_MAX, yard_hi)
        if hi - lo < 1.0:
            continue
        custom_track_samples = [
            _builder_track_points(item, 72) for item in _builder_track_items()
        ]
        for wall_x in (left_x, right_x):
            # The old opaque yard wall looked like a black, untextured railway
            # strip when a user-built track was placed along the yard boundary.
            # Keep the barrier where it screens traffic, but remove only the
            # overlapping portions to give custom rails an unobstructed corridor.
            rail_cuts = []
            for sampled_track in custom_track_samples:
                run_z = []
                for tx, chainage in sampled_track:
                    zc = (progress_m - chainage) / SCENE_METERS_PER_UNIT - off
                    near_wall = abs(tx - wall_x) <= 5.0 and lo - 8.0 <= zc <= hi + 8.0
                    if near_wall:
                        run_z.append(zc)
                    elif run_z:
                        rail_cuts.append((min(run_z) - 7.0, max(run_z) + 7.0))
                        run_z = []
                if run_z:
                    rail_cuts.append((min(run_z) - 7.0, max(run_z) + 7.0))
            # Endpoint cuts ensure the wall does not cap a track junction.
            for track_item in _builder_track_items():
                for ex, em in (track_item['p0'], track_item['p1']):
                    if abs(float(ex) - wall_x) <= 5.0:
                        ez = (progress_m - float(em)) / SCENE_METERS_PER_UNIT - off
                        rail_cuts.append((ez - 7.0, ez + 7.0))
            spans = _free_segments(lo, hi, river_cuts + tunnel_cuts + rail_cuts)
            for za, zb in spans:
                if zb - za < 0.8:
                    continue
                mid_z = (za + zb) * 0.5
                length = zb - za
                # Continuous opaque lower/upper infill screens the road and moving cars.
                box(wall_x, 1.42, mid_z, 0.38, 2.84, length,
                    (0.62, 0.61, 0.57), 'concrete')
                box(wall_x, 2.91, mid_z, 0.52, 0.14, length,
                    (0.29, 0.33, 0.36), 'metal')
                # Buttresses every ~40 scene metres prevent the long wall looking like a flat slab.
                for post_z in np.arange(za + 0.2, zb, 8.0):
                    box(wall_x, 1.55, float(post_z), 0.60, 3.10, 0.46,
                        (0.48, 0.49, 0.48), 'concrete')
                for end_z in (za, zb):
                    box(wall_x, 1.55, end_z, 0.66, 3.10, 0.66,
                        (0.44, 0.46, 0.47), 'concrete')


def landscape():
    off = current_scenery_offset()
    cuts, skips = _scenery_zones(off)
    urban_spans = [((progress_m - hi) / SCENE_METERS_PER_UNIT - off,
                    (progress_m - lo) / SCENE_METERS_PER_UNIT - off)
                   for lo, hi in URBAN_SECTIONS]

    begin_textured()
    glColor3f(1.0, 1.0, 1.0)
    base_ground_texture = "grass" if "grass" in TEXTURES else "ground"
    glBindTexture(GL_TEXTURE_2D, _tex_id(base_ground_texture))
    glBegin(GL_QUADS)
    centre_x = line_offset_at(progress_m)
    _hquad(centre_x - 420, centre_x + 420, TRACK_Z_MIN, TRACK_Z_MAX, -0.02,
           TRACK_Z_MIN / 8.0, TRACK_Z_MAX / 8.0, (centre_x - 420) / 8, (centre_x + 420) / 8, "z")
    glEnd()

    segments = [span for lo, hi in urban_spans for span in
                _free_segments(max(lo, TRACK_Z_MIN), min(hi, TRACK_Z_MAX), cuts)
                if span[0] < span[1]]
    if segments:
        glBindTexture(GL_TEXTURE_2D, _tex_id("asphalt"))
        for xa, xb in (STREET_R, STREET_L):
            for za, zb in segments:
                glBegin(GL_QUADS)
                _hquad(xa, xb, za, zb, ROAD_GROUND_Y, za / 8.0, zb / 8.0,
                       xa / 8.0, xb / 8.0, "z")
                glEnd()
                m0 = progress_m - (zb + off) * SCENE_METERS_PER_UNIT
                m1 = progress_m - (za + off) * SCENE_METERS_PER_UNIT
                _draw_crossing_pavement(xa, xb, m0, m1, off, ROAD_GROUND_Y)
        glBindTexture(GL_TEXTURE_2D, _tex_id("sidewalk"))
        # Sidewalks are also clipped around custom railway corridors. A rail
        # must not be buried below a pavement strip just because it was drawn later.
        for xa, xb in (SIDEWALK_R, SIDEWALK_L):
            for za, zb in segments:
                cursor_z = za
                while cursor_z < zb:
                    next_z = min(zb, cursor_z + 10.0)
                    m0 = progress_m - (next_z + off) * SCENE_METERS_PER_UNIT
                    m1 = progress_m - (cursor_z + off) * SCENE_METERS_PER_UNIT
                    blocked = sorted((a, b) for a, b in _custom_track_corridors(m0, m1, 2.7)
                                     if a < xb and b > xa)
                    strips = []; sx = xa
                    for ba, bb in blocked:
                        if ba > sx: strips.append((sx, min(ba, xb)))
                        sx = max(sx, bb)
                    if sx < xb: strips.append((sx, xb))
                    for sx0, sx1 in strips:
                        if sx1 - sx0 > 0.35:
                            glBegin(GL_QUADS)
                            _hquad(sx0, sx1, cursor_z, next_z, 0.12,
                                   cursor_z / 4.0, next_z / 4.0, sx0 / 4.0, sx1 / 4.0, "z")
                            glEnd()
                    cursor_z = next_z
        glBindTexture(GL_TEXTURE_2D, _tex_id(None))
        glColor3f(0.62, 0.60, 0.56)
        glBegin(GL_QUADS)
        for xe, nx in ((SIDEWALK_R[0], -1.0), (SIDEWALK_L[1], 1.0)):
            for lo, hi in segments:
                for za, zb in _road_edge_segments(xe, lo, hi, off):
                    glNormal3f(nx, 0.0, 0.0)
                    glVertex3f(xe, 0.05, za); glVertex3f(xe, 0.05, zb)
                    glVertex3f(xe, 0.12, zb); glVertex3f(xe, 0.12, za)
        glEnd()

        # Continuous low kerbs and safety rails define the valid road corridor.
        # They remain outside the traffic lanes and are cut at river/bridge spans.
        color((0.48, 0.46, 0.41))
        for edge_x in (STREET_R[0], STREET_R[1], STREET_L[0], STREET_L[1]):
            for lo, hi in segments:
                for za, zb in _road_edge_segments(edge_x, lo, hi, off):
                    box(edge_x, 0.22, (za + zb) * 0.5, 0.22, 0.34, zb - za,
                        (0.48, 0.46, 0.41), 'concrete')
        color((0.28, 0.31, 0.34))
        for edge_x in (STREET_R[1] - 0.08, STREET_L[0] + 0.08):
            for lo, hi in segments:
                for za, zb in _road_edge_segments(edge_x, lo, hi, off):
                    _beam((edge_x, 0.52, za), (edge_x, 0.52, zb), 0.12, (0.28, 0.31, 0.34))

    # Close each river gap with a dedicated open-sided vehicle deck; the
    # ground-level road remains cut so traffic cannot be rendered in the water.
    _draw_road_bridge_spans(off)
    _draw_station_yard_barriers(off)

    if segments:
      for tile in (-1, 0, 1):
        z_base = -tile * SCENERY_LOOP_LENGTH
        for side, x_face in ((1, FACE_R), (-1, FACE_L)):
            for i in range(30):
                z = z_base + 4.8 - i * 4.8
                if (not (VISIBLE_Z_MIN <= z + off <= VISIBLE_Z_MAX)
                        or _in_zones(z, skips, 2.4) or not _in_zones(z, urban_spans)):
                    continue
                h = _hash(i, side)
                chainage_here = progress_m - (z + off) * SCENE_METERS_PER_UNIT
                style = h % 4
                left, right = sorted((x_face, x_face + side * BUILDING_STYLES[style]["width"]))
                half_depth_m = (BUILDING_DEPTH + 0.30) * 0.5 * SCENE_METERS_PER_UNIT
                if _city_building_clear(left - .15, right + .15, chainage_here - half_depth_m,
                                        chainage_here + half_depth_m):
                    draw_building(side, style, 3 + (h >> 4) % 7, x_face, z)

    if segments:
        for arm in (-1.0, 1.0):
            if arm not in LAMP_LISTS:
                LAMP_LISTS[arm] = compile_static(_lamp_geometry, arm)
        lamp_light_points = []
        for tile in (-1, 0, 1):
            z_base = -tile * SCENERY_LOOP_LENGTH
            for z_lamp in (-12, -36, -60, -84, -108, -132):
                zz = z_base + z_lamp
                if (not (VISIBLE_Z_MIN <= zz + off <= VISIBLE_Z_MAX)
                        or _in_zones(zz, skips, 1.0) or not _in_zones(zz, urban_spans)):
                    continue
                for x_lamp, arm in ((LAMP_X_R, -1.0), (LAMP_X_L, 1.0)):
                    if _custom_track_near_object(x_lamp, zz, off, 3.0):
                        continue
                    glPushMatrix()
                    glTranslatef(x_lamp, 0.0, zz)
                    glCallList(LAMP_LISTS[arm])
                    glPopMatrix()
                    lamp_light_points.append((x_lamp + arm * 1.7, zz))
        end_textured()
        draw_street_lamp_lights(lamp_light_points)

        palms = []
        for tile in (-1, 0, 1):
            z_base = -tile * SCENERY_LOOP_LENGTH
            for k in range(12):
                z = z_base + 3.0 - k * 12.0
                if (not (VISIBLE_Z_MIN <= z + off <= VISIBLE_Z_MAX)
                        or _in_zones(z, skips, 1.0) or not _in_zones(z, urban_spans)):
                    continue
                for x, tree_z, variant in ((PALM_X_R, z, k+1), (PALM_X_L, z+4.0, k+2)):
                    if not _custom_track_near_object(x, tree_z, off, 3.0):
                        palms.append((x, tree_z, variant % 3))
        draw_palms(palms)
    else:
        end_textured()
    draw_ambient_cars(off, cuts)


def _station_static(side_sign, length):
    if side_sign == 1:
        plat_x, edge_x, wall_x, canopy_x = 4.25, 2.63, 22.5, 4.7
    else:
        plat_x, edge_x = MAIN_DOWN_X - 4.25, MAIN_DOWN_X - 2.63
        wall_x, canopy_x = -22.5, MAIN_DOWN_X - 4.7
    platform_at(0.0, length, x_center=plat_x, edge_x=edge_x)
    box(wall_x, 2.0, -1.5, 7.2, 3.8, 18, (.82, .75, .62), 'concrete')
    box(wall_x, 4.05, -1.5, 7.8, .42, 18.5, (.85, .85, .85), 'roof')
    box(canopy_x, 3.6, -2.0, 4.6, .2, length - 1, (.9, .9, .9), 'roof')


def _station_side_geometry(z, station_key, length, side_sign):
    if side_sign == 1:
        sign_x, door_wall_x, people_x_base = 3.6, 18.9, 3.8
    else:
        sign_x, door_wall_x, people_x_base = MAIN_DOWN_X - 3.6, -18.9, MAIN_DOWN_X - 3.8
    key = (side_sign, length)
    if key not in STATION_LISTS:
        STATION_LISTS[key] = compile_static(_station_static, side_sign, length)
    glPushMatrix()
    glTranslatef(0.0, 0.0, z)
    call_static(STATION_LISTS[key])
    glPopMatrix()
    draw_station_signboard(sign_x, 5.0, z + 5.0, station_key, width=4.6, height=1.35)
    draw_station_doors(door_wall_x, z, (-6.0, 0.0, 6.0), y_base=0.44)
    for idx, dz in enumerate((-7.5, -3.5, 1.5, 5.5)):
        px = people_x_base + (0.45 if idx % 2 == 0 else -0.35) * side_sign
        draw_person_sprite(px, 0.44, z + dz, variant_idx=idx)


def update_bridges(dt):
    """Protect each road crossing from the player and every active scheduled train."""
    player_warn_m = max(1200.0, (speed / 3.6) * SPEED_DISTANCE_SCALE * 12.0)
    for B in BRIDGES:
        player_relevant = abs(progress_m - B["dist"]) <= CROSSING_ACTIVE_M + TRAIN_LENGTH_M
        ai_relevant_trains = [train for train in AI_FLEET
                              if train.get("active") and
                              abs(train["progress_m"] - B["dist"]) <= CROSSING_ACTIVE_M + TRAIN_LENGTH_M]
        if not (player_relevant or ai_relevant_trains):
            continue

        player_near = train_blocks_bridge(player_warn_m, 2.0, BRIDGE_ROAD_Z_OFFSET,
                                          CROSSING_HALF, B["dist"])
        ai_near_trains = []
        for train in ai_relevant_trains:
            warn = max(1200.0,
                       (train["speed_kmh"] / 3.6) * SPEED_DISTANCE_SCALE * 12.0)
            if _service_train_blocks_bridge(train, B["dist"], warn):
                ai_near_trains.append(train)
        protecting = "PLAYER" if player_near else (
            ai_near_trains[0]["service_id"] if ai_near_trains else "NONE")
        B["protecting_train"] = protecting
        B["gate_in_x"], B["gate_out_x"] = _bridge_gate_positions(B["dist"])
        update_crossing(B, dt, player_near or bool(ai_near_trains))
        update_bridge_traffic(B, dt, B["light"] != "green" or
                              min(B["gate_in"], B["gate_out"]) < GATE_UP_DEG)
    _update_placed_bridge_crossings(dt, player_warn_m)


def _station_cuts(off):
    cuts = []
    for dist in STATION_POSITIONS_M:
        if abs(progress_m - dist) <= 1000:
            zc = (progress_m - dist) / SCENE_METERS_PER_UNIT - off
            cuts.append((zc - 24.0, zc + 24.0))
    return cuts


def _draw_tunnel_portals():
    for xa, xb in (STREET_R, STREET_L):
        xc, w = (xa + xb) / 2.0, xb - xa
        for pz in (-TUNNEL_PORTAL_Z, TUNNEL_PORTAL_Z):
            tex_box(xa - 0.35, 2.3, pz, 0.7, 4.6, 1.2, (0.78, 0.76, 0.72), "concrete", 4.0)
            tex_box(xb + 0.35, 2.3, pz, 0.7, 4.6, 1.2, (0.78, 0.76, 0.72), "concrete", 4.0)
            tex_box(xc, 4.95, pz, w + 1.4, 0.7, 1.2, (0.78, 0.76, 0.72), "concrete", 4.0)
            tex_box(xc, 2.0, pz, w, 4.0, 0.2, (0.03, 0.03, 0.04), None)


def _tunnel_cuts(off):
    cuts = []
    for B in BRIDGES:
        if B.get("kind") == "tunnel" and abs(progress_m - B["dist"]) <= RIVER_VISIBLE_M:
            rz = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT - off
            cuts.append((rz - TUNNEL_PORTAL_Z, rz + TUNNEL_PORTAL_Z))
    return cuts


def _deck_cuts(off):
    cuts = []
    for B in BRIDGES:
        if B.get("kind", "bridge") == "bridge" and abs(progress_m - B["dist"]) <= RIVER_VISIBLE_M:
            rz = (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT - off
            cuts.append((rz - TUNNEL_PORTAL_Z, rz + TUNNEL_PORTAL_Z))
    return cuts


def _custom_track_near_object(x, z, off, clearance):
    m = progress_m - (z + off) * SCENE_METERS_PER_UNIT
    for item in _builder_track_items():
        lo, hi = sorted((item["p0"][1], item["p1"][1]))
        if lo <= m <= hi and abs(x - _builder_curve_x_at_chainage(item, m)) < clearance:
            return True
    return False


def _ambient_road_height(road, chainage):
    left, right = road[:2]
    if (left, right) in AMBIENT_LANES:
        left, right = STREET_R if left > 0 else STREET_L
        base = ROAD_GROUND_Y
    else:
        padding = (right - left) / 2
        left, right = left - padding, right + padding
        base = 0.055
    return _crossing_road_height(chainage, _ambient_crossings(left, right), base)


def draw_ambient_cars(off, cuts):
    _vehicles_state(True)
    for c in ambient_cars:
        z = (progress_m - c["m"]) / SCENE_METERS_PER_UNIT - off
        if not (TRACK_Z_MIN <= z <= TRACK_Z_MAX):
            continue
        y = _road_bridge_height(z, off)
        if y is None:
            y = _ambient_road_height(c["road"], c["m"])
        draw_obj_vehicle(c["name"], c["x"], y, z,
                         yaw=90 if c["dir"] > 0 else -90, state=False)
    _vehicles_state(False)
    flash = int(glfw.get_time() * 2.0) % 2
    for (road, lo, hi), gate in AMBIENT_CROSSING_GATES.items():
        left, right, start, end = road
        length = 2.0 * (right - left) + 0.3
        for side, x in ((1, left), (-1, right)):
            m = (lo if side > 0 else hi) - side * AMBIENT_GATE_OFFSET_M
            z = (progress_m - m) / SCENE_METERS_PER_UNIT - off
            if start < m < end and TRACK_Z_MIN <= z <= TRACK_Z_MAX:
                post_x = x - side * length * 0.25
                glPushMatrix()
                glTranslatef(0, _ambient_road_height(road, m), 0)
                light = "red" if gate["red"] else "green"
                _crossing_post(post_x, z + side * 0.6, 0 if side > 0 else 180, light, flash)
                _gate_arm(post_x, z, side, gate["angle"], gate["red"] and flash == (side < 0),
                          length=length, yaw=90)
                glPopMatrix()


def update_view_lighting_uniforms(headlight=None):
    """Transform the headlight and moonlight into view space for the GLSL shader."""
    raw = np.asarray(glGetFloatv(GL_MODELVIEW_MATRIX), dtype=np.float64)
    view = raw.reshape((4, 4)).T
    rotation = view[:3, :3]
    moon_dir = rotation @ np.array((-0.35, 0.82, 0.44))
    shader_uniform("uLightDirection", tuple(moon_dir / np.linalg.norm(moon_dir)))
    if headlight is not None:
        origin, direction = headlight
        light_pos = view @ np.array((*origin, 1.0))
        head_dir = rotation @ np.array(direction)
        shader_uniform("uLocoPos", tuple(light_pos[:3]))
        shader_uniform("uHeadlightDir", tuple(head_dir / np.linalg.norm(head_dir)))


