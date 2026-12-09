"""Shared train movement, physics, timetable dispatch, and traffic-adjacent train state.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _curve_limit(target_kmh, room_m, decel_kmh_s=None):
    """Conservative speed limit at a distance from a target speed/location."""
    decel_kmh_s = ATP_DESIGN_KMH_PER_SEC if decel_kmh_s is None else max(0.5, float(decel_kmh_s))
    decel = (decel_kmh_s / 3.6) * SPEED_DISTANCE_SCALE
    v_t = target_kmh / 3.6 * SPEED_DISTANCE_SCALE
    v = math.sqrt(v_t * v_t + 2.0 * decel * max(0.0, room_m))
    return v / SPEED_DISTANCE_SCALE * 3.6


def depart_from_station():
    global stopped_at, next_stop_index, CUSTOM_STATION_STOP
    if CUSTOM_STATION_STOP is not None and dwell_left <= 0.0:
        CUSTOM_STATION_STOP = None
    if stopped_at == 1 and dwell_left <= 0.0:
        stopped_at = None
        next_stop_index = 2


def _builder_station_key(item):
    return item["chainage_m"], item.get("track_x", item["x"] - item.get("side", 1.0) * 4.1)


def _player_route_stations(branch_end):
    """Return (stop position, name, built-in index, custom station) along the selected rail."""
    end = _branch_stop_position(branch_end, 1)
    stops = []
    for index, name, m in ((1, "Bashtil", BASHTIL_DIST_M), (2, "Giza", GIZA_DIST_M)):
        target = m + STOP_OFFSET_M
        if end is not None and target > end:
            continue
        platform_x, stop_x = line_offset_at(m), line_offset_at(target)
        alignments = ((_base_line_offset_at(m), _base_line_offset_at(target)),
                      (MAIN_UP_X, MAIN_UP_X), (MAIN_DOWN_X, MAIN_DOWN_X))
        if any(abs(platform_x - a) < 1.25 and abs(stop_x - b) < 2.2 for a, b in alignments):
            stops.append((target, name, index, None))
    for item in BUILDER_ITEMS:
        if item.get("type") != "station":
            continue
        m, x = _builder_station_key(item)
        if branch_end is not None and m > branch_end:
            continue
        target = min(m + STOP_OFFSET_M, end - 1.0) if end is not None else m + STOP_OFFSET_M
        platform_x, stop_x = line_offset_at(m), line_offset_at(target)
        if abs(platform_x - x) >= 1.25 and any(
                pid.startswith("Y") and enabled for pid, enabled in BUILDER_POINTS_ROUTE_SELECTION.items()):
            yard = _yard_for_station(item)
            if yard:
                x = next((rail["p1"][0] for _, rail in yard["sidings"]
                          if abs(rail["p1"][0] - platform_x) < 1.25), x)
        if abs(platform_x - x) < 1.25 and abs(stop_x - x) < 2.2:
            stops.append((target, item["name"], None, item))
    return sorted(stops, key=lambda stop: stop[0])


def _player_station_served(stop):
    _, _, index, station = stop
    if station is None:
        return stopped_at == index or (next_stop_index is not None and index < next_stop_index)
    m, x = _builder_station_key(station)
    return any(abs(m - served_m) < 2 and abs(x - served_x) < 1.25
               for served_m, served_x in CUSTOM_STATIONS_SERVED)


def _next_player_station(stops):
    return next((stop for stop in stops
                 if stop[0] >= progress_m - 0.6 and not _player_station_served(stop)), None)


def next_player_station():
    if stopped_at == 2:
        return None
    return _next_player_station(_player_route_stations(branch_end_at()))


def next_builder_station():
    """Compatibility helper for callers that only need a custom stop."""
    stop = next_player_station() if CUSTOM_STATION_STOP is None else None
    return (stop[0], stop[3]) if stop and stop[3] is not None else None


def _new_service_train(config, run_number):
    stops = tuple(config["stops"])
    first = stops[0]
    service_id = config["service_id"]
    direction = 1 if int(config.get("direction", -1)) >= 0 else -1
    track_id = config.get("track_id", "DOWN_MAIN" if direction < 0 else "UP_MAIN")
    track_meta = TRACK_CATALOG.get(track_id, TRACK_CATALOG["DOWN_MAIN" if direction < 0 else "UP_MAIN"])
    route_points_ids = _train_route_points(config)
    return {
        "train_id": f"{service_id}-{run_number:03d}",
        "service_id": service_id,
        "run_number": run_number,
        "direction": direction,
        "track_group": config.get("track_group", track_meta["signal_group"]),
        "track_id": track_id,
        "route_id": config.get("route_id") or (route_points_ids or (None,))[0],
        "route_points_ids": route_points_ids,
        "line_speed_kmh": float(config.get("line_speed_kmh", track_meta["speed_kmh"])),
        "yard_speed_kmh": float(config.get("yard_speed_kmh", AI_SERVICE_YARD_SPEED_KMH)),
        "accel_kmh_s": float(config.get("accel_kmh_s", AI_SERVICE_ACCEL_KMH_S)),
        "brake_kmh_s": float(config.get("brake_kmh_s", AI_SERVICE_BRAKE_KMH_S)),
        "stops": stops,
        "progress_m": float(first[1]),
        "speed_kmh": 0.0,
        "active": True,
        "state": "dwell",
        "current_stop_index": 0,
        "next_stop_index": 1 if len(stops) > 1 else None,
        "dwell_left_s": float(first[2]),
        "dwell_total_s": float(first[2]),
        "dwell_elapsed_s": 0.0,
        "door_fraction": 0.0,
        "alighting": int(first[3]),
        "boarding": int(first[4]),
        "horn_latched": False,
        "last_signal": None,
        "signal_wait_s": 0.0,
    }


def _dispatch_is_clear(config):
    origin_m = float(config["stops"][0][1])
    group = config.get("track_group", "DOWN" if config.get("direction", -1) < 0 else "UP")
    required_gap = max(260.0, TRAIN_LENGTH_M * 1.5)
    for train in AI_FLEET:
        if train.get("active") and train.get("track_group") == group:
            if abs(train["progress_m"] - origin_m) < required_gap:
                return False
    if group == "UP" and abs(progress_m - origin_m) < required_gap:
        return False
    return True


def _dispatch_due_services():
    """Create scheduled train instances from TRAIN_SERVICE_TIMETABLE rows."""
    global SERVICE_DISPATCH
    for slot in SERVICE_DISPATCH:
        config = slot["config"]
        if not config.get("enabled", True):
            continue
        headway = max(1.0, float(config.get("headway_s", 420.0)))
        while SERVICE_CLOCK_S + 1e-6 >= slot["next_departure_s"]:
            if not _dispatch_is_clear(config):
                break  # Keep the train in the timetable queue until the origin block is clear.
            slot["run_number"] += 1
            AI_FLEET.append(_new_service_train(config, slot["run_number"]))
            slot["next_departure_s"] += headway


def _sync_primary_ai_legacy():
    """Mirror the nearest active service into legacy HUD fields; never drives it."""
    global oncoming_train_progress, oncoming_train_speed_kmh, oncoming_train_current_speed_kmh
    global oncoming_train_active, oncoming_train_state, oncoming_train_current_stop_index
    global oncoming_train_next_stop_index, oncoming_train_dwell_left_s
    global oncoming_train_dwell_total_s, oncoming_train_dwell_elapsed_s
    global oncoming_train_door_fraction, oncoming_train_alighting, oncoming_train_boarding
    global oncoming_horn_latched, oncoming_next_departure_s, oncoming_service_clock

    oncoming_service_clock = SERVICE_CLOCK_S
    active = [t for t in AI_FLEET if t.get("active")]
    oncoming_train_active = bool(active)
    if active:
        train = min(active, key=lambda t: abs(t["progress_m"] - progress_m))
        oncoming_train_progress = train["progress_m"]
        oncoming_train_speed_kmh = train["line_speed_kmh"]
        oncoming_train_current_speed_kmh = train["speed_kmh"]
        oncoming_train_state = train["state"]
        oncoming_train_current_stop_index = train["current_stop_index"]
        oncoming_train_next_stop_index = train["next_stop_index"]
        oncoming_train_dwell_left_s = train["dwell_left_s"]
        oncoming_train_dwell_total_s = train["dwell_total_s"]
        oncoming_train_dwell_elapsed_s = train["dwell_elapsed_s"]
        oncoming_train_door_fraction = train["door_fraction"]
        oncoming_train_alighting = train["alighting"]
        oncoming_train_boarding = train["boarding"]
        oncoming_horn_latched = train["horn_latched"]
    else:
        oncoming_train_state = "layover"
        oncoming_train_current_speed_kmh = 0.0
        if SERVICE_DISPATCH:
            oncoming_next_departure_s = min(slot["next_departure_s"] for slot in SERVICE_DISPATCH)
        else:
            oncoming_next_departure_s = SERVICE_CLOCK_S + AI_SERVICE_HEADWAY_S


def reset_oncoming_service():
    """Reset the service fleet and dispatch each enabled first departure."""
    global SERVICE_CLOCK_S, SERVICE_DISPATCH
    AI_FLEET.clear()
    SERVICE_CLOCK_S = 0.0
    SERVICE_DISPATCH = [
        {
            "config": config,
            "next_departure_s": max(0.0, float(config.get("first_departure_s", 0.0))),
            "run_number": 0,
        }
        for config in TRAIN_SERVICE_TIMETABLE if config.get("enabled", True)
    ]
    _dispatch_due_services()
    _sync_primary_ai_legacy()


def _start_next_oncoming_service():
    """Compatibility wrapper; the scheduler now dispatches every timetable row."""
    _dispatch_due_services()
    _sync_primary_ai_legacy()


def oncoming_service_hud_info():
    """Show the nearest active service and the total number of scheduled train runs."""
    active = [t for t in AI_FLEET if t.get("active")]
    if not active:
        if SERVICE_DISPATCH:
            slot = min(SERVICE_DISPATCH, key=lambda item: item["next_departure_s"])
            wait_s = max(0.0, slot["next_departure_s"] - SERVICE_CLOCK_S)
            return (f"FLEET  •  {slot['config']['service_id']} NEXT",
                    f"NEXT DEPARTURE IN {int(math.ceil(wait_s))} s")
        return ("FLEET  •  NO SERVICES", "ADD A ROW TO TRAIN_SERVICE_TIMETABLE")

    train = min(active, key=lambda t: abs(t["progress_m"] - progress_m))
    if train["state"] == "dwell":
        name = train["stops"][train["current_stop_index"]][0]
        door_state = "DOORS OPENING" if train["door_fraction"] < 0.95 else "DOORS OPEN"
        return (f"{train['service_id']}  •  AT {name}",
                f"{door_state}  •  ALIGHT {train['alighting']} / BOARD {train['boarding']}  •  {int(math.ceil(train['dwell_left_s']))} s  •  ACTIVE {len(active)}")
    if train["next_stop_index"] is not None:
        name, target = train["stops"][train["next_stop_index"]][0:2]
        distance = abs(train["progress_m"] - target) / 1000.0
        return (f"{train['service_id']}  •  RUNNING",
                f"NEXT {name}  •  {distance:.1f} km  •  {train['speed_kmh']:.0f} km/h  •  ACTIVE {len(active)}")
    return (f"{train['service_id']}  •  COMPLETE", f"ACTIVE {len(active)}")


def reset_train_state():
    global CUSTOM_STATION_STOP
    global speed, progress_m, throttle, brake_level, eb_level, eb_latched, atp_active
    global oncoming_train_progress, oncoming_train_current_speed_kmh, oncoming_horn_latched
    global stopped_at, next_stop_index, dwell_left, wheel_rotation, train_accel, engine_rpm
    global vib_y, vib_vy, vib_r, vib_vr, vib_lat, vib_vlat
    speed = throttle = brake_level = eb_level = train_accel = 0.0
    engine_rpm = 450.0
    progress_m = START_PROGRESS_M
    reset_oncoming_service()
    eb_latched = atp_active = False
    stopped_at, next_stop_index, dwell_left, wheel_rotation = None, 1, 0.0, 0.0
    vib_y = vib_vy = vib_r = vib_vr = vib_lat = vib_vlat = 0.0
    reset_consist_dynamics()
    CUSTOM_STATION_STOP = None
    CUSTOM_STATIONS_SERVED.clear()


def update_vibration(h):
    """Localized train-only vibration from speed, rail joints, and diesel engine RPM."""
    global vib_y, vib_vy, vib_r, vib_vr, vib_lat, vib_vlat, vib_joint, engine_rpm
    target_rpm = 450.0 + throttle * 1350.0 + (speed / MAX_SPEED_KMH) * 550.0
    engine_rpm += (target_rpm - engine_rpm) * min(1.0, h * 4.5)

    ratio = speed / MAX_SPEED_KMH
    on_bridge = any(train_blocks_bridge(0.0, 0.0, 0.0, None, B["dist"]) for B in BRIDGES)
    boost = 1.9 if on_bridge else 1.0
    joint = int(progress_m / 25.0)
    if joint != vib_joint:
        vib_joint = joint
        k = (0.35 + 2.1 * ratio) * boost
        vib_vy += random.uniform(-1.0, 1.0) * 0.045 * k
        vib_vr += random.uniform(-1.0, 1.0) * 0.7 * k
        vib_vlat += random.uniform(-1.0, 1.0) * 0.025 * k

    rpm_pulse = math.sin(glfw.get_time() * (engine_rpm / 60.0) * 2.0 * math.pi * 0.25) * (0.0012 + 0.0020 * throttle)
    noise = (0.25 + ratio) * boost * math.sqrt(h * 60.0)
    vib_vy += random.gauss(0.0, 1.0) * 0.008 * noise
    vib_vr += random.gauss(0.0, 1.0) * 0.24 * noise
    vib_vlat += random.gauss(0.0, 1.0) * 0.005 * noise

    vib_vy += (-165.0 * vib_y - 7.5 * vib_vy) * h
    vib_y += vib_vy * h + rpm_pulse * h * 15.0
    vib_vr += (-115.0 * vib_r - 6.5 * vib_vr) * h
    vib_r += vib_vr * h
    vib_vlat += (-140.0 * vib_lat - 8.0 * vib_vlat) * h
    vib_lat += vib_vlat * h


def integrate_train_motion(state, dt, *, direction=1, throttle_command=None,
                            service_brake=0.0, emergency_brake=0.0,
                            target_speed_kmh=None, accel_kmh_s=None, brake_kmh_s=None,
                            force_model=None):
    """Shared longitudinal integrator used by the player and every scheduled train.

    `state` is a mutable train-state mapping with progress_m/speed_kmh.  The player
    uses the force/jerk model; timetable trains use the same integrator in target-speed
    mode with train-specific acceleration/braking parameters.
    """
    if dt <= 0.0:
        return state
    direction = 1 if int(direction) >= 0 else -1
    old_speed = max(0.0, float(state.get("speed_kmh", 0.0)))

    if target_speed_kmh is not None:
        target = _clamp(float(target_speed_kmh), 0.0, float(force_model.get("max_speed_kmh", MAX_SPEED_KMH) if force_model else MAX_SPEED_KMH))
        accel_rate = max(0.05, float(accel_kmh_s if accel_kmh_s is not None else AI_SERVICE_ACCEL_KMH_S))
        brake_rate = max(0.05, float(brake_kmh_s if brake_kmh_s is not None else AI_SERVICE_BRAKE_KMH_S))
        rate = accel_rate if target >= old_speed else brake_rate
        new_speed = old_speed + _clamp(target - old_speed, -rate * dt, rate * dt)
        state["train_accel_kmh_s"] = (new_speed - old_speed) / dt
    else:
        cfg = force_model or {}
        throttle_value = _clamp(float(throttle_command if throttle_command is not None else state.get("throttle", 0.0)), 0.0, 1.0)
        brake_value = _clamp(float(service_brake), 0.0, 1.0)
        emergency_value = _clamp(float(emergency_brake), 0.0, 1.0)
        max_speed = float(cfg.get("max_speed_kmh", MAX_SPEED_KMH))
        traction_rate = float(cfg.get("traction_kmh_s", TRACTION_KMH_PER_SEC))
        fade_speed = float(cfg.get("traction_fade_kmh", TRACTION_FADE_KMH))
        rolling = float(cfg.get("rolling_resist", ROLLING_RESIST))
        aero = float(cfg.get("aero_resist", AERO_RESIST))
        service_rate = float(cfg.get("service_brake_kmh_s", SERVICE_BRAKE_KMH_PER_SEC))
        emergency_rate = float(cfg.get("emergency_brake_kmh_s", EMERGENCY_BRAKE_KMH_PER_SEC))
        jerk = float(cfg.get("jerk_kmh_s2", TRAIN_JERK_KMH_PER_S2))
        traction = traction_rate * throttle_value * max(0.05, 1.0 - old_speed / max(1.0, fade_speed))

        # Total-train Davis resistance keeps the locomotive's longitudinal model
        # consistent with the individual coach resistance used by the couplers.
        davis = cfg.get("davis_resistance")
        if davis:
            v_track_m_s = old_speed / 3.6 * SPEED_DISTANCE_SCALE
            resistance_n = (float(davis["a_n"])
                            + float(davis["b_ns_m"]) * v_track_m_s
                            + float(davis["c_ns2_m2"]) * v_track_m_s * v_track_m_s)
            drag = (resistance_n / max(1.0, float(davis["mass_kg"]))) * 3.6 / max(1e-9, SPEED_DISTANCE_SCALE)
        else:
            drag = (rolling + aero * (old_speed / max(1.0, max_speed)) ** 2) if old_speed > 0.05 else 0.0

        braking = max(service_rate * brake_value, emergency_rate * emergency_value)
        target_accel = traction - drag
        max_net_accel = cfg.get("max_net_accel_kmh_s")
        if max_net_accel is not None:
            target_accel = min(target_accel, max(0.0, float(max_net_accel)))
        target_accel -= braking
        if old_speed <= 0.05 and target_accel < 0.0:
            target_accel = 0.0
        previous_accel = float(state.get("train_accel_kmh_s", 0.0))
        new_accel = previous_accel + _clamp(target_accel - previous_accel, -jerk * dt, jerk * dt)
        # The drawgear load limit is a hard physical ceiling, not a soft target.
        if max_net_accel is not None and new_accel > float(max_net_accel):
            new_accel = max(0.0, float(max_net_accel))
        new_speed = max(0.0, min(max_speed, old_speed + new_accel * dt))
        state["train_accel_kmh_s"] = new_accel

    # speed_kmh represents speed along the actual rail path. progress_m is the
    # route's longitudinal chainage, so divide by the local geometric metric on
    # curved/branch track to preserve the commanded physical speed.
    distance_m = (new_speed / 3.6) * SPEED_DISTANCE_SCALE * dt
    route_metric = max(1.0, float((force_model or {}).get("route_metric", 1.0)))
    chainage_delta_m = distance_m / route_metric
    state["speed_kmh"] = max(0.0, new_speed)
    state["progress_m"] = float(state.get("progress_m", 0.0)) + direction * chainage_delta_m
    circumference = float((force_model or {}).get("wheel_circumference", WHEEL_CIRCUMFERENCE))
    if circumference > 1e-6:
        # Wheel circumference is specified in metres, as is distance_m.
        state["wheel_rotation_deg"] = (float(state.get("wheel_rotation_deg", 0.0)) +
            (distance_m / circumference) * 360.0) % 360.0
    state["distance_delta_m"] = distance_m
    state["chainage_delta_m"] = chainage_delta_m
    return state


def sim_step(h, w_pressed, s_pressed):
    global CUSTOM_STATION_STOP
    global speed, progress_m, throttle, brake_level, eb_level, eb_latched, atp_active, train_accel
    global stopped_at, next_stop_index, dwell_left, wheel_rotation, limit_kmh, limit_label

    if stopped_at == 1 or CUSTOM_STATION_STOP is not None:
        dwell_left = max(0.0, dwell_left - h)
        if w_pressed:
            depart_from_station()

    consist_limits = player_consist_force_model(speed)
    limit, label = atp_limit_kmh()
    limit_kmh, limit_label = limit, label
    restricted = limit < MAX_SPEED_KMH - 0.5
    over = speed - limit
    atp_demand = min(1.0, (over + 2.0) / 4.0) if over > -2.0 else 0.0
    atp_active = restricted and atp_demand > 0.05
    if restricted and over > ATP_EMERGENCY_OVERSPEED:
        eb_latched = True

    parked = stopped_at is not None or CUSTOM_STATION_STOP is not None
    next_station = next_player_station() if not parked else None
    must_hold_red = red_stop_signal_idx is not None and red_stop_elapsed_s < RED_MANDATORY_STOP_S
    brake_target = 1.0 if (s_pressed or parked or must_hold_red) else 0.0
    brake_target = max(brake_target, atp_demand if restricted else 0.0)

    power = (w_pressed and not parked and not must_hold_red
             and brake_level < 0.05 and eb_level < 0.05
             and not eb_latched and speed < limit - 0.5)
    throttle += max(-THROTTLE_DOWN * h, min(THROTTLE_UP * h, (1.0 if power else 0.0) - throttle))
    brake_level += max(-BRAKE_RELEASE * h, min(BRAKE_APPLY * h, brake_target - brake_level))
    eb_level += max(-EB_RELEASE * h, min(EB_APPLY * h, (1.0 if eb_latched else 0.0) - eb_level))

    player_motion = {
        "progress_m": progress_m, "speed_kmh": speed,
        "train_accel_kmh_s": train_accel, "wheel_rotation_deg": wheel_rotation,
    }
    integrate_train_motion(
        player_motion, h, direction=1, throttle_command=throttle,
        service_brake=brake_level, emergency_brake=eb_level,
        force_model={
            "max_speed_kmh": MAX_SPEED_KMH,
            "traction_kmh_s": TRACTION_KMH_PER_SEC,
            "traction_fade_kmh": TRACTION_FADE_KMH,
            "rolling_resist": ROLLING_RESIST, "aero_resist": AERO_RESIST,
            "service_brake_kmh_s": consist_limits["service_brake_kmh_s"],
            "emergency_brake_kmh_s": consist_limits["emergency_brake_kmh_s"],
            "max_net_accel_kmh_s": consist_limits["max_net_accel_kmh_s"],
            "davis_resistance": consist_limits["davis_resistance"],
            "jerk_kmh_s2": TRAIN_JERK_KMH_PER_S2,
            "route_metric": route_metric_from_offset(progress_m, line_offset_at),
            "wheel_circumference": WHEEL_CIRCUMFERENCE,
        },
    )
    progress_m = player_motion["progress_m"]
    speed = player_motion["speed_kmh"]
    train_accel = player_motion["train_accel_kmh_s"]
    wheel_rotation = player_motion["wheel_rotation_deg"]
    branch_stop = _branch_stop_position(branch_end_at(), 1)
    if branch_stop is not None and progress_m >= branch_stop:
        progress_m = branch_stop
        speed = train_accel = throttle = 0.0
        brake_level = 1.0
    if eb_latched and speed <= 0.3:
        eb_latched = False

    if next_station is not None:
        target, _, index, station = next_station
        room = target - progress_m
        if (room <= 0.6 and speed <= 8.0) or (station is None and room <= 0.0 and speed <= 25.0):
            progress_m, speed = target, 0.0
            throttle, brake_level, train_accel = 0.0, 1.0, 0.0
            dwell_left = 0.0 if index == 2 else BASHTIL_DWELL_S
            if station is not None:
                CUSTOM_STATION_STOP = station
                CUSTOM_STATIONS_SERVED.add(_builder_station_key(station))
            else:
                stopped_at = next_stop_index = index

    update_vibration(h)


def _update_one_service_train(train, dt):
    if not train.get("active") or dt <= 0.0:
        return

    if train["state"] == "dwell":
        train["dwell_left_s"] = max(0.0, train["dwell_left_s"] - dt)
        train["dwell_elapsed_s"] = train["dwell_total_s"] - train["dwell_left_s"]
        opening = min(1.0, train["dwell_elapsed_s"] / 2.0)
        closing = min(1.0, train["dwell_left_s"] / 2.0)
        train["door_fraction"] = min(opening, closing)
        if train["dwell_left_s"] <= 0.0:
            train["door_fraction"] = 0.0
            if train["next_stop_index"] is None:
                train["active"] = False
                train["state"] = "complete"
                train["speed_kmh"] = 0.0
            else:
                train["state"] = "running"
        return

    if train["state"] != "running" or train["next_stop_index"] is None:
        return

    direction = train["direction"]
    stop_idx = train["next_stop_index"]
    stop_name, stop_progress, dwell_s, alight_n, board_n = train["stops"][stop_idx]
    remaining_m = max(0.0, direction * (stop_progress - train["progress_m"]))
    route_fn = lambda chainage: track_offset_for_train(train, chainage)
    route_metric = route_metric_from_offset(train["progress_m"], route_fn)
    route_points = _train_route_points(train)
    branch_stop = _branch_stop_position(branch_end_at(direction, route_points), direction)
    branch_limit = _branch_stop_speed(train["progress_m"], train["speed_kmh"],
                                     branch_stop, direction, train["brake_kmh_s"])

    in_yard = in_any_station_yard_zone(train["progress_m"])
    line_limit = train["yard_speed_kmh"] if in_yard else train["line_speed_kmh"]
    # Begin braking to the 40 km/h station/points limit before entering the yard,
    # rather than changing the permitted speed abruptly at the yard boundary.
    yard_curve_decel = max(0.5, train["brake_kmh_s"] * 0.80)
    for station_m in STATION_POSITIONS_M:
        yard_entry_m = station_m - direction * STATION_YARD_RADIUS_M
        gap_to_yard = direction * (yard_entry_m - train["progress_m"])
        if gap_to_yard >= -TRAIN_LENGTH_M:
            yard_cap = (train["yard_speed_kmh"] if gap_to_yard <= 0.0 else
                        _curve_limit(train["yard_speed_kmh"], gap_to_yard * route_metric, yard_curve_decel))
            line_limit = min(line_limit, yard_cap)
    if route_points:
        signal_limit, _ = custom_route_signal_supervision_for_train(train)
    else:
        signal_limit, _ = _signal_supervision_limit(
            train["progress_m"], train["speed_kmh"], direction,
            train["track_group"], train["train_id"], train["brake_kmh_s"],
            distance_metric=route_metric)

    brake_mps2 = (train["brake_kmh_s"] / 3.6) * SPEED_DISTANCE_SCALE
    braking_limit_mps = math.sqrt(max(0.0, 2.0 * brake_mps2 * remaining_m * route_metric))
    braking_limit = braking_limit_mps / max(SPEED_DISTANCE_SCALE, 1e-9) * 3.6
    target_speed = min(line_limit, signal_limit, braking_limit, branch_limit)

    integrate_train_motion(
        train, dt, direction=direction, target_speed_kmh=target_speed,
        accel_kmh_s=train["accel_kmh_s"], brake_kmh_s=train["brake_kmh_s"],
        force_model={"max_speed_kmh": train["line_speed_kmh"],
                     "route_metric": route_metric},
    )
    distance_m = train.pop("distance_delta_m", 0.0)
    travel_chainage_m = float(train.pop("chainage_delta_m", distance_m))
    station_reachable = branch_stop is None or direction * (stop_progress - branch_stop) <= 0.0
    if branch_stop is not None and direction * (train["progress_m"] - branch_stop) >= 0.0:
        train["progress_m"] = branch_stop
        train["speed_kmh"] = train["train_accel_kmh_s"] = 0.0

    if station_reachable and (travel_chainage_m >= remaining_m or remaining_m <= 0.35):
        train["progress_m"] = float(stop_progress)
        train["speed_kmh"] = 0.0
        train["current_stop_index"] = stop_idx
        train["next_stop_index"] = stop_idx + 1 if stop_idx + 1 < len(train["stops"]) else None
        train["state"] = "dwell"
        train["dwell_total_s"] = float(dwell_s)
        train["dwell_left_s"] = float(dwell_s)
        train["dwell_elapsed_s"] = 0.0
        train["door_fraction"] = 0.0
        train["alighting"], train["boarding"] = int(alight_n), int(board_n)
    # Otherwise progress_m was already advanced by integrate_train_motion().

    # The AI horn is audible only within a local distance of the player.
    # Use the physical clearance between complete consists, not just locomotive chainage.
    gap_m = _player_service_train_clearance_m(train)
    if 25.0 <= gap_m <= AI_TRAIN_HORN_AUDIBLE_RANGE_M and not train["horn_latched"]:
        if AUDIO_OK and horn is not None and not paused:
            try:
                horn_channel = horn.play()
                if horn_channel is not None:
                    proximity = 1.0 - gap_m / AI_TRAIN_HORN_AUDIBLE_RANGE_M
                    horn_channel.set_volume(_clamp(0.10 + 0.72 * proximity, 0.10, 0.82))
            except Exception:
                pass
        train["horn_latched"] = True
    elif gap_m > AI_TRAIN_HORN_AUDIBLE_RANGE_M + 60.0:
        train["horn_latched"] = False


def update_oncoming_train(dt):
    """Advance every scheduled AI service under the same signal/ATP supervisor."""
    global SERVICE_CLOCK_S
    if dt <= 0.0:
        return
    SERVICE_CLOCK_S += dt
    _dispatch_due_services()
    for train in tuple(AI_FLEET):
        _update_one_service_train(train, dt)
    # Completed runs are removed; timetable rows remain and dispatch future runs.
    AI_FLEET[:] = [train for train in AI_FLEET if train.get("active", False)]
    _sync_primary_ai_legacy()


def _player_service_train_clearance_m(train):
    """Shortest physical gap between the player consist and one scheduled AI consist."""
    ai_lo, ai_hi = _train_chainage_interval(train["progress_m"], train["direction"])
    player_lo, player_hi = _train_chainage_interval(progress_m, 1)
    if ai_hi < player_lo:
        return player_lo - ai_hi
    if player_hi < ai_lo:
        return ai_lo - player_hi
    return 0.0


def _bridge_audio_volume(player_bridge_active, nearest_ai_gap_m):
    """Return bridge-noise volume: full for the player, distance-faded for AI trains."""
    if player_bridge_active:
        return 0.85
    if nearest_ai_gap_m is None or nearest_ai_gap_m >= AI_BRIDGE_AUDIO_AUDIBLE_RANGE_M:
        return 0.0
    proximity = 1.0 - max(0.0, nearest_ai_gap_m) / AI_BRIDGE_AUDIO_AUDIBLE_RANGE_M
    return 0.85 * (proximity ** 1.45)


def _service_train_blocks_bridge(train, dist_m, warn_m=BRIDGE_SOUND_RANGE_M):
    if not train.get("active", False):
        return False
    lo, hi = _train_chainage_interval(train["progress_m"], train["direction"])
    half_m = BRIDGE_DECK_LENGTH * SCENE_METERS_PER_UNIT * 0.5
    protected_lo = dist_m - half_m - max(0.0, warn_m)
    protected_hi = dist_m + half_m + max(0.0, warn_m)
    return lo <= protected_hi and hi >= protected_lo


def oncoming_train_blocks_bridge(dist_m, warn_m=BRIDGE_SOUND_RANGE_M):
    """True if any scheduled service approaches, occupies or clears this bridge."""
    return any(_service_train_blocks_bridge(train, dist_m, warn_m) for train in AI_FLEET)


def reset_ambient_traffic():
    ambient_cars.clear()
    AMBIENT_CROSSING_GATES.clear()
    update_ambient_traffic(0.0)
