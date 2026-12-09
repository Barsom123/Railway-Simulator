"""Arc-length consist dynamics for the original V9 rolling-stock meshes.

The locomotive remains driven by V9's existing traction/ATP controller. The trailing
vehicles have independent longitudinal states, wheel rotation, roll and pitch; their
positions are coupled through slack-aware spring/damper drawgear. All car, bogie and
wheelset poses are sampled from the same route alignment used by V9.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *


def _bisect_right(values, value):
    lo, hi = 0, len(values)
    while lo < hi:
        mid = (lo + hi) // 2
        if value < values[mid]:
            hi = mid
        else:
            lo = mid + 1
    return lo


def _clamp_physics(value, low, high):
    return max(low, min(high, value))


def _rolling_stock_profile():
    global CONSIST_PHYSICS_PROFILE
    if CONSIST_PHYSICS_PROFILE is None:
        path = Path(__file__).resolve().parent / "data" / "rolling_stock_v9.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != 1:
            raise ValueError("Unsupported V9 rolling-stock profile schema")
        CONSIST_PHYSICS_PROFILE = payload
    return CONSIST_PHYSICS_PROFILE


def _consist_specs():
    payload = _rolling_stock_profile()
    couplers = payload["couplers"]
    vehicles = payload["vehicles"]
    ids = payload["consists"]["V9_DIESEL_7_COACH"]
    specs = []
    for vehicle_id in ids:
        raw = dict(vehicles[vehicle_id])
        coupler_id = raw.pop("coupler")
        raw["vehicle_id"] = vehicle_id
        raw["coupler"] = dict(couplers[coupler_id])
        specs.append(raw)
    return specs


def player_consist_force_model(speed_kmh):
    """Return mass-aware traction and brake limits for the complete V9 consist.

    The leading drawgear must transmit the resistance and acceleration of every
    trailing vehicle. This prevents the locomotive from accelerating away from
    the coaches faster than the couplers can physically pull them.
    All speed rates are expressed in the simulator's km/h-per-second convention.
    """
    specs = _consist_specs()
    speed_track_m_s = max(0.0, float(speed_kmh)) / 3.6 * SPEED_DISTANCE_SCALE

    total_mass = sum(float(v["mass_kg"]) for v in specs)
    total_a = sum(float(v["davis_a_n"]) for v in specs)
    total_b = sum(float(v["davis_b_ns_m"]) for v in specs)
    total_c = sum(float(v["davis_c_ns2_m2"]) for v in specs)
    # Reserve half the drawgear force capacity for transient loads.
    drawgear_margin = 0.50
    max_net_accel_m_s2 = float("inf")
    for link_index in range(len(specs) - 1):
        leading = specs[link_index]
        trailing = specs[link_index + 1:]
        trailing_mass = sum(float(v["mass_kg"]) for v in trailing)
        trailing_resistance = sum(
            float(v["davis_a_n"])
            + float(v["davis_b_ns_m"]) * speed_track_m_s
            + float(v["davis_c_ns2_m2"]) * speed_track_m_s ** 2
            for v in trailing
        )
        coupler_capacity = float(leading["coupler"]["max_force_n"]) * drawgear_margin
        link_accel = max(0.0, (coupler_capacity - trailing_resistance) / max(1.0, trailing_mass))
        max_net_accel_m_s2 = min(max_net_accel_m_s2, link_accel)

    if not math.isfinite(max_net_accel_m_s2):
        max_net_accel_m_s2 = 0.0

    service_decel = min(float(v["service_brake_decel_m_s2"]) for v in specs)
    emergency_decel = min(float(v["emergency_brake_decel_m_s2"]) for v in specs)
    speed_rate_scale = 3.6 / max(1e-9, SPEED_DISTANCE_SCALE)

    return {
        "max_net_accel_kmh_s": max_net_accel_m_s2 * speed_rate_scale,
        "service_brake_kmh_s": service_decel * speed_rate_scale,
        "emergency_brake_kmh_s": emergency_decel * speed_rate_scale,
        "davis_resistance": {
            "mass_kg": total_mass,
            "a_n": total_a,
            "b_ns_m": total_b,
            "c_ns2_m2": total_c,
        },
        "drawgear_margin": drawgear_margin,
    }



def route_metric_from_offset(chainage_m, offset_fn, epsilon_m=1.0):
    """Convert route chainage increments to true track distance.

    Both lateral X and chainage are metres.
    ds_track/ds_chainage = sqrt(1 + (dx/ds_chainage)^2).
    """
    p = float(chainage_m)
    eps = max(0.05, float(epsilon_m))
    x0 = float(offset_fn(p - eps))
    x1 = float(offset_fn(p + eps))
    # Lateral offsets are physical metres; only the longitudinal render Z axis
    # uses SCENE_METERS_PER_UNIT.
    dx_per_m = (x1 - x0) / (2.0 * eps)
    metric = math.sqrt(1.0 + dx_per_m * dx_per_m)
    return metric if math.isfinite(metric) else 1.0

def _route_signature(direction, train=None):
    route_ids = ()
    if train is not None:
        route_ids = tuple(train.get("route_points_ids") or ())
        if not route_ids and train.get("route_id"):
            route_ids = (str(train["route_id"]),)
    if train is None:
        selected = tuple(sorted((str(k), bool(v)) for k, v in BUILDER_POINTS_ROUTE_SELECTION.items()))
        relevant_ids = {pid for pid, enabled in selected if enabled}
    else:
        selected = ()  # AI services never inherit the player's current Points selection.
        relevant_ids = set(route_ids)
    geometry = tuple(
        (str(item.get("type", "")), str(item.get("points_id", "")),
         tuple(float(v) for v in item.get("p0", ())),
         tuple(float(v) for v in item.get("p1", ())),
         str(item.get("style", "")))
        for item in BUILDER_ITEMS
        if item.get("type") in ("track", "points") and
        (train is None or item.get("type") == "track" or
         str(item.get("points_id", "")) in relevant_ids)
    )
    # UP services share the selected built-in throat geometry. DOWN is fixed.
    built_in_routes = tuple(XO_ROUTES) if direction >= 0 else ()
    generated = _station_siding_route_geometry(relevant_ids) if any(pid.startswith("Y") for pid in relevant_ids) else ()
    return (1 if direction >= 0 else -1, built_in_routes, route_ids, selected, geometry + generated)


def _build_arc_map(train_id, direction, offset_fn, signature):
    start_m = -500.0
    end_m = GIZA_DIST_M + 500.0
    step_m = 1.0
    count = int(math.ceil((end_m - start_m) / step_m))
    chainages = [start_m + i * step_m for i in range(count + 1)]
    if chainages[-1] < end_m:
        chainages.append(end_m)
    # The world uses metres on lateral X and 5 m per longitudinal Z scene unit.
    # Therefore offsets already are metres and must NOT be multiplied by the Z scale.
    offsets = [float(offset_fn(p)) for p in chainages]
    arcs = [0.0]
    for i in range(1, len(chainages)):
        ds = chainages[i] - chainages[i - 1]
        dx_m = offsets[i] - offsets[i - 1]
        arcs.append(arcs[-1] + math.hypot(ds, dx_m))
    curvatures = [0.0] * len(chainages)
    for i in range(1, len(chainages) - 1):
        ds0 = chainages[i] - chainages[i - 1]
        ds1 = chainages[i + 1] - chainages[i]
        dx0 = (offsets[i] - offsets[i - 1]) / ds0
        dx1 = (offsets[i + 1] - offsets[i]) / ds1
        d2x = 2.0 * (dx1 - dx0) / max(1e-9, ds0 + ds1)
        slope = (dx0 + dx1) * 0.5
        curvatures[i] = d2x / max(1e-9, (1.0 + slope * slope) ** 1.5)
    return {
        "train_id": train_id,
        "direction": 1 if direction >= 0 else -1,
        "signature": signature,
        "chainages": chainages,
        "offsets": offsets,
        "arcs": arcs,
        "curvatures": curvatures,
        "offset_fn": offset_fn,
    }


def _route_map(train_id, direction, offset_fn, train=None):
    signature = _route_signature(direction, train)
    cached = CONSIST_ROUTE_MAPS.get(train_id)
    if cached is None or cached["signature"] != signature:
        cached = _build_arc_map(train_id, direction, offset_fn, signature)
        CONSIST_ROUTE_MAPS[train_id] = cached
    else:
        cached["offset_fn"] = offset_fn
    return cached


def _interp_table(xs, ys, value):
    if value <= xs[0]:
        return ys[0]
    if value >= xs[-1]:
        return ys[-1]
    idx = max(0, min(len(xs) - 2, _bisect_right(xs, value) - 1))
    span = xs[idx + 1] - xs[idx]
    t = 0.0 if span <= 1e-12 else (value - xs[idx]) / span
    return ys[idx] + (ys[idx + 1] - ys[idx]) * t


def _arc_at(route_map, chainage_m):
    return _interp_table(route_map["chainages"], route_map["arcs"], float(chainage_m))


def _chainage_at(route_map, arc_m):
    return _interp_table(route_map["arcs"], route_map["chainages"], float(arc_m))


def _offset_at(route_map, chainage_m):
    return _interp_table(route_map["chainages"], route_map["offsets"], float(chainage_m))


def _curvature_at(route_map, chainage_m):
    return _interp_table(route_map["chainages"], route_map["curvatures"], float(chainage_m))


def _travel_s_to_chainage(route_map, travel_s_m, direction):
    return _chainage_at(route_map, direction * travel_s_m)


def _route_world_pose(route_map, travel_s_m, direction, reference_progress_m):
    chainage = _travel_s_to_chainage(route_map, travel_s_m, direction)
    x = _offset_at(route_map, chainage)
    z = (float(reference_progress_m) - chainage) / SCENE_METERS_PER_UNIT
    eps = 0.75
    c0 = _travel_s_to_chainage(route_map, travel_s_m - eps, direction)
    c1 = _travel_s_to_chainage(route_map, travel_s_m + eps, direction)
    x0, x1 = _offset_at(route_map, c0), _offset_at(route_map, c1)
    z0 = (float(reference_progress_m) - c0) / SCENE_METERS_PER_UNIT
    z1 = (float(reference_progress_m) - c1) / SCENE_METERS_PER_UNIT
    yaw = math.degrees(math.atan2(x1 - x0, z1 - z0))
    curvature = _curvature_at(route_map, chainage)
    return {"chainage_m": chainage, "x": x, "z": z, "yaw_deg": yaw,
            "curvature_inv_m": curvature}


def _initial_consist_state(train_id, progress_m, direction, speed_kmh, route_map):
    specs = _consist_specs()
    direction = 1 if direction >= 0 else -1
    loco_s = direction * _arc_at(route_map, progress_m)
    speed_mps = max(0.0, float(speed_kmh) / 3.6 * SPEED_DISTANCE_SCALE)
    vehicles = []
    cursor_s = loco_s
    for index, spec in enumerate(specs):
        if index:
            previous = specs[index - 1]
            gap = previous["coupler"]["rest_gap_m"]
            cursor_s -= 0.5 * previous["length_m"] + gap + 0.5 * spec["length_m"]
        vehicles.append({
            "s_m": cursor_s,
            "speed_m_s": speed_mps,
            "acceleration_m_s2": 0.0,
            "wheel_angle_rad": 0.0,
            "roll_rad": 0.0,
            "roll_rate_rad_s": 0.0,
            "pitch_rad": 0.0,
            "pitch_rate_rad_s": 0.0,
        })
    return {
        "train_id": train_id,
        "direction": direction,
        "signature": route_map["signature"],
        "specs": specs,
        "vehicles": vehicles,
        "coupler_forces_n": [0.0] * max(0, len(vehicles) - 1),
        "last_loco_speed_m_s": speed_mps,
        "last_loco_s_m": loco_s,
        "last_progress_m": float(progress_m),
    }


def _deadband(value, half_width):
    if value > half_width:
        return value - half_width
    if value < -half_width:
        return value + half_width
    return 0.0


def _coupler_forces(state):
    """Calculate slack-aware longitudinal forces for each physical drawgear."""
    specs = state["specs"]
    vehicles = state["vehicles"]
    forces = []
    gaps = []
    for i in range(len(vehicles) - 1):
        front_spec, rear_spec = specs[i], specs[i + 1]
        front, rear = vehicles[i], vehicles[i + 1]
        actual_gap = (front["s_m"] - 0.5 * front_spec["length_m"]
                      - rear["s_m"] - 0.5 * rear_spec["length_m"])
        coupler = front_spec["coupler"]
        extension = actual_gap - coupler["rest_gap_m"]
        elastic = _deadband(extension, coupler["slack_m"])
        relative_speed = front["speed_m_s"] - rear["speed_m_s"]
        force = (coupler["stiffness_n_m"] * elastic
                 + coupler["damping_n_s_m"] * relative_speed)
        force = _clamp_physics(force, -coupler["max_force_n"], coupler["max_force_n"])
        forces.append(force)
        gaps.append(actual_gap)
    return forces, gaps


def _solve_consist_spacing_limits(state):
    """Keep the renderable consist physically connected at drawgear travel limits.

    This is a simple constraint projection on the longitudinal train coordinate.
    If one link reaches its extension/compression stop, the entire trailing group
    is shifted together, preserving all downstream coupler spacings.  Velocity is
    adjusted only when it would continue to drive the link farther into the stop.
    """
    specs = state["specs"]
    vehicles = state["vehicles"]
    for i in range(len(vehicles) - 1):
        front_spec = specs[i]
        rear_spec = specs[i + 1]
        front = vehicles[i]
        rear = vehicles[i + 1]
        coupler = front_spec["coupler"]
        rest = float(coupler["rest_gap_m"])
        min_gap = rest - float(coupler.get("max_compression_m", 0.04))
        max_gap = rest + float(coupler.get("max_extension_m", 0.06))
        actual = (front["s_m"] - 0.5 * front_spec["length_m"]
                  - rear["s_m"] - 0.5 * rear_spec["length_m"])
        target = _clamp_physics(actual, min_gap, max_gap)
        correction = actual - target
        if abs(correction) <= 1e-9:
            continue
        # Move the full trailing group so the following links retain their gaps.
        shift = correction
        for trailing in vehicles[i + 1:]:
            trailing["s_m"] += shift
        relative = front["speed_m_s"] - rear["speed_m_s"]
        if (actual > max_gap and relative > 0.0) or (actual < min_gap and relative < 0.0):
            for trailing in vehicles[i + 1:]:
                trailing["speed_m_s"] = front["speed_m_s"]


def _integrate_vehicle_attitude(vehicle, spec, speed_m_s, acceleration_m_s2, curvature, dt_s):
    lateral_accel = speed_m_s * speed_m_s * curvature
    roll_target = _clamp_physics(math.atan2(lateral_accel, 9.80665), -0.12, 0.12)
    roll_omega = 2.0 * math.pi * spec["roll_natural_frequency_hz"]
    roll_zeta = spec["roll_damping_ratio"]
    roll_accel = (roll_omega * roll_omega * (roll_target - vehicle["roll_rad"])
                  - 2.0 * roll_zeta * roll_omega * vehicle["roll_rate_rad_s"])
    vehicle["roll_rate_rad_s"] += roll_accel * dt_s
    vehicle["roll_rad"] += vehicle["roll_rate_rad_s"] * dt_s

    pitch_target = _clamp_physics(math.atan2(-acceleration_m_s2, 9.80665), -0.045, 0.045)
    pitch_omega = 2.0 * math.pi * spec["pitch_natural_frequency_hz"]
    pitch_zeta = spec["pitch_damping_ratio"]
    pitch_accel = (pitch_omega * pitch_omega * (pitch_target - vehicle["pitch_rad"])
                   - 2.0 * pitch_zeta * pitch_omega * vehicle["pitch_rate_rad_s"])
    vehicle["pitch_rate_rad_s"] += pitch_accel * dt_s
    vehicle["pitch_rad"] += vehicle["pitch_rate_rad_s"] * dt_s


def _advance_consist(state, route_map, progress_m, speed_kmh, accel_kmh_s,
                     brake_fraction, emergency_fraction, dt_s):
    if dt_s <= 0.0:
        return
    direction = state["direction"]
    target_loco_s = direction * _arc_at(route_map, progress_m)
    start_loco_s = state["vehicles"][0]["s_m"]
    displacement = target_loco_s - start_loco_s
    if displacement < -0.75:
        # A route reset/teleport or a direction reversal is safer as a re-seed than
        # integrating physically impossible coupler impulses across the discontinuity.
        new_state = _initial_consist_state(state["train_id"], progress_m, direction,
                                           speed_kmh, route_map)
        state.clear()
        state.update(new_state)
        return

    n_steps = max(1, int(math.ceil(dt_s / 0.01)))
    h = dt_s / n_steps
    old_loco_speed = state["last_loco_speed_m_s"]
    new_loco_speed = max(0.0, float(speed_kmh) / 3.6 * SPEED_DISTANCE_SCALE)
    accel_hint = float(accel_kmh_s) / 3.6 * SPEED_DISTANCE_SCALE
    specs = state["specs"]
    vehicles = state["vehicles"]
    brake_fraction = _clamp_physics(brake_fraction, 0.0, 1.0)
    emergency_fraction = _clamp_physics(emergency_fraction, 0.0, 1.0)

    for step in range(n_steps):
        # Evaluate drawgear forces from the state at the START of this sub-step.
        # Advancing the locomotive to the end of the step before measuring forces
        # made the couplers see a fictitious one-step jump, producing large coach
        # speed spikes and visible separation/compression on curves.
        t0 = step / n_steps
        t1 = (step + 1) / n_steps
        loco_s0 = start_loco_s + displacement * t0
        loco_s1 = start_loco_s + displacement * t1
        loco_speed0 = old_loco_speed + (new_loco_speed - old_loco_speed) * t0
        loco_speed1 = old_loco_speed + (new_loco_speed - old_loco_speed) * t1
        if abs(displacement) > 1e-9:
            measured_accel = (new_loco_speed - old_loco_speed) / dt_s
        else:
            measured_accel = accel_hint
        loco = vehicles[0]
        loco["s_m"] = loco_s0
        loco["speed_m_s"] = loco_speed0
        loco["acceleration_m_s2"] = measured_accel

        forces, _gaps = _coupler_forces(state)
        for i in range(1, len(vehicles)):
            spec = specs[i]
            vehicle = vehicles[i]
            v = max(0.0, vehicle["speed_m_s"])
            resistance = (spec["davis_a_n"] + spec["davis_b_ns_m"] * v
                          + spec["davis_c_ns2_m2"] * v * v)
            service_decel = spec["service_brake_decel_m_s2"] * brake_fraction
            emergency_decel = spec["emergency_brake_decel_m_s2"] * emergency_fraction
            braking = spec["mass_kg"] * max(service_decel, emergency_decel)
            front_force = forces[i - 1]
            rear_force = forces[i] if i < len(forces) else 0.0
            net_force = front_force - rear_force - resistance - braking
            acceleration = net_force / spec["mass_kg"]
            new_speed_i = max(0.0, v + acceleration * h)
            delta_s = 0.5 * (v + new_speed_i) * h
            vehicle["s_m"] += delta_s
            vehicle["speed_m_s"] = new_speed_i
            vehicle["acceleration_m_s2"] = (new_speed_i - v) / h
            vehicle["wheel_angle_rad"] += direction * delta_s / spec["wheel_radius_m"]

        # Advance the locomotive to the same sub-step end as the trailing vehicles.
        loco["s_m"] = loco_s1
        loco["speed_m_s"] = loco_speed1
        loco["wheel_angle_rad"] += direction * max(0.0, 0.5 * (loco_speed0 + loco_speed1)) * h / specs[0]["wheel_radius_m"]

        # Prevent drawgear travel from producing visually separated coaches.
        _solve_consist_spacing_limits(state)

        # All sprung bodies respond to curvature at their OWN location. Reversing
        # travel direction reverses the signed lateral acceleration.
        for i, (vehicle, spec) in enumerate(zip(vehicles, specs)):
            chainage = _travel_s_to_chainage(route_map, vehicle["s_m"], direction)
            curvature = _curvature_at(route_map, chainage) * direction
            _integrate_vehicle_attitude(
                vehicle, spec, vehicle["speed_m_s"],
                vehicle["acceleration_m_s2"], curvature, h)

    final_forces, _final_gaps = _coupler_forces(state)
    state["coupler_forces_n"] = final_forces
    state["last_loco_speed_m_s"] = new_loco_speed
    state["last_loco_s_m"] = target_loco_s
    state["last_progress_m"] = float(progress_m)


def reset_consist_dynamics():
    CONSIST_DYNAMICS_STATES.clear()
    CONSIST_ROUTE_MAPS.clear()


def _update_one_consist(train_id, progress_m, direction, speed_kmh, accel_kmh_s,
                        brake_fraction, emergency_fraction, dt_s, route_offset_fn,
                        train=None):
    route_map = _route_map(train_id, direction, route_offset_fn, train)
    state = CONSIST_DYNAMICS_STATES.get(train_id)
    signature = route_map["signature"]
    if state is None or state["signature"] != signature or state["direction"] != (1 if direction >= 0 else -1):
        state = _initial_consist_state(train_id, progress_m, direction, speed_kmh, route_map)
        CONSIST_DYNAMICS_STATES[train_id] = state
    else:
        _advance_consist(state, route_map, progress_m, speed_kmh, accel_kmh_s,
                         brake_fraction, emergency_fraction, dt_s)
    return state, route_map


def update_all_consist_dynamics(dt_s):
    """Update independent coach/coupler/suspension states for player and AI trains."""
    if dt_s < 0.0:
        return
    _update_one_consist(
        "PLAYER", progress_m, 1, speed, train_accel,
        max(brake_level, 0.95 if stopped_at is not None else 0.0), eb_level,
        dt_s, line_offset_at, None)
    active_ids = {"PLAYER"}
    for train in tuple(AI_FLEET):
        if not train.get("active", False):
            continue
        train_id = str(train.get("train_id", train.get("service_id", "AI")))
        active_ids.add(train_id)
        direction = 1 if int(train.get("direction", 1)) >= 0 else -1
        accel = float(train.get("train_accel_kmh_s", 0.0))
        brake_fraction = _clamp_physics(max(0.0, -accel) / max(1.0, AI_SERVICE_BRAKE_KMH_S), 0.0, 1.0)
        if train.get("state") == "dwell":
            brake_fraction = 1.0
        route_fn = lambda chainage, _train=train: track_offset_for_train(_train, chainage)
        _update_one_consist(train_id, float(train["progress_m"]), direction,
                            float(train.get("speed_kmh", 0.0)), accel,
                            brake_fraction, 0.0, dt_s, route_fn, train)
    for train_id in tuple(CONSIST_DYNAMICS_STATES):
        if train_id != "PLAYER" and train_id not in active_ids:
            CONSIST_DYNAMICS_STATES.pop(train_id, None)
            CONSIST_ROUTE_MAPS.pop(train_id, None)


def _ensure_consist_state(train_id, progress_m, direction, speed_kmh, route_offset_fn, train=None):
    route_map = _route_map(train_id, direction, route_offset_fn, train)
    state = CONSIST_DYNAMICS_STATES.get(train_id)
    if state is None or state["signature"] != route_map["signature"]:
        state = _initial_consist_state(train_id, progress_m, direction, speed_kmh, route_map)
        CONSIST_DYNAMICS_STATES[train_id] = state
    return state, route_map


def get_consist_render_data(train_id, progress_m, direction, route_offset_fn,
                            reference_progress_m, train=None):
    """Build render poses for bodies, bogies, wheelsets and physical gangways."""
    state, route_map = _ensure_consist_state(train_id, progress_m, direction,
                                             speed_kmh=0.0, route_offset_fn=route_offset_fn,
                                             train=train)
    direction = state["direction"]
    specs = state["specs"]
    vehicles = state["vehicles"]
    result = []
    for i, (spec, vehicle) in enumerate(zip(specs, vehicles)):
        center_q = vehicle["s_m"]
        center = _route_world_pose(route_map, center_q, direction, reference_progress_m)
        half_bogie = 0.5 * spec["bogie_spacing_m"]
        axle_half = 0.5 * spec["axle_spacing_m"]
        bogies = []
        for bogie_q in (center_q + half_bogie, center_q - half_bogie):
            bogie_pose = _route_world_pose(route_map, bogie_q, direction, reference_progress_m)
            wheelsets = []
            for wheel_q in (bogie_q + axle_half, bogie_q - axle_half):
                wheel_pose = _route_world_pose(route_map, wheel_q, direction, reference_progress_m)
                wheelsets.append({
                    "x": wheel_pose["x"], "z": wheel_pose["z"],
                    "yaw_deg": wheel_pose["yaw_deg"],
                    "wheel_angle_deg": math.degrees(vehicle["wheel_angle_rad"]),
                })
            bogies.append({"x": bogie_pose["x"], "z": bogie_pose["z"],
                           "yaw_deg": bogie_pose["yaw_deg"], "wheelsets": wheelsets})

        # A body follows the chord through its two bogie centres.  The coach mesh
        # faces the opposite local-Z direction to the locomotive mesh, as in V9.
        front_bogie, rear_bogie = bogies[0], bogies[1]
        dx = front_bogie["x"] - rear_bogie["x"]
        dz = front_bogie["z"] - rear_bogie["z"]
        yaw_dir = math.degrees(math.atan2(dx, dz))
        body_heading = yaw_dir if spec["kind"] == "locomotive" else yaw_dir + 180.0
        item = {
            "kind": spec["kind"], "x": center["x"], "z": center["z"],
            "body_x": (front_bogie["x"] + rear_bogie["x"]) / 2,
            "body_z": (front_bogie["z"] + rear_bogie["z"]) / 2,
            "body_heading_deg": body_heading,
            "track_heading_deg": yaw_dir,
            "roll_rad": vehicle["roll_rad"],
            "pitch_rad": vehicle["pitch_rad"],
            "wheel_radius_m": spec["wheel_radius_m"],
            "axle_spacing_m": spec["axle_spacing_m"],
            "wheel_center_y": RAIL_TOP_Y + spec["wheel_radius_m"],
            "wheel_angle_deg": math.degrees(vehicle["wheel_angle_rad"]),
            "bogies": bogies,
            "speed_m_s": vehicle["speed_m_s"],
            "mass_kg": spec["mass_kg"],
            "length_m": spec["length_m"],
            # Match the original V9 body mesh envelope to the physical coupler spacing.
            "body_scale_z": float(spec["length_m"]) / (4.65 * SCENE_METERS_PER_UNIT),
            "render_scale_z": (spec["length_m"] / 4.65
                               * math.hypot(dx, dz) / spec["bogie_spacing_m"]),
        }
        result.append(item)

    gangways = []
    coupler_gaps = []
    for i in range(len(vehicles) - 1):
        front_spec, rear_spec = specs[i], specs[i + 1]
        front_q, rear_q = vehicles[i]["s_m"], vehicles[i + 1]["s_m"]
        front_end = front_q - 0.5 * front_spec["length_m"]
        rear_end = rear_q + 0.5 * rear_spec["length_m"]
        gap_m = front_end - rear_end
        mid_q = 0.5 * (front_end + rear_end)
        mid = _route_world_pose(route_map, mid_q, direction, reference_progress_m)
        # Bound the visible bellows length so a bad/stale physics state can never
        # stretch a gangway into a coach-length black block. A small overlap hides
        # the joint between the original V9 body meshes and the flexible bellows.
        visible_gap_m = _clamp_physics(gap_m + 0.18, 0.42, 0.60)
        gangways.append({"x": mid["x"], "z": mid["z"], "yaw_deg": mid["yaw_deg"],
                         "gap_m": gap_m,
                         "gap_scene": visible_gap_m / SCENE_METERS_PER_UNIT})
        coupler_gaps.append(gap_m)
    return {"vehicles": result, "gangways": gangways,
            "coupler_gaps_m": coupler_gaps,
            "coupler_forces_n": list(state["coupler_forces_n"]),
            "max_coupler_force_n": max((abs(v) for v in state["coupler_forces_n"]), default=0.0)}


def consist_physics_diagnostics(train_id="PLAYER"):
    state = CONSIST_DYNAMICS_STATES.get(train_id)
    if state is None:
        return None
    forces, gaps = _coupler_forces(state)
    return {
        "train_id": train_id,
        "vehicle_count": len(state["vehicles"]),
        "coupler_gaps_m": tuple(gaps),
        "coupler_forces_n": tuple(forces),
        "vehicle_speeds_m_s": tuple(v["speed_m_s"] for v in state["vehicles"]),
        "max_coupler_force_n": max((abs(v) for v in forces), default=0.0),
    }
