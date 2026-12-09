"""Signal aspects, block occupancy, branch signal logic, and ATP supervision.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def reset_signals():
    global signal_event_timer, atp_active
    global yellow_zone_active, yellow_zone_end_m
    global red_stop_signal_idx, red_stop_elapsed_s
    signal_holds.clear()
    signal_event_timer = 20.0
    atp_active = False
    yellow_zone_active = False
    yellow_zone_end_m = None
    red_stop_signal_idx = None
    red_stop_elapsed_s = 0.0
    red_stop_satisfied_signals.clear()


def _front_gap_m(i):
    return SIGNAL_POSITIONS_M[i] - progress_m + TRAIN_FRONT_Z * SCENE_METERS_PER_UNIT


def _front_position_m(position_m, direction):
    """Chainage of the leading end for a train moving in either direction."""
    return position_m - direction * TRAIN_FRONT_Z * SCENE_METERS_PER_UNIT


def _signal_block_bounds(i, direction):
    """Return the protected block immediately beyond signal i in its travel direction."""
    pos = SIGNAL_POSITIONS_M[i]
    if direction > 0:
        lo = pos
        hi = SIGNAL_POSITIONS_M[i + 1] if i + 1 < len(SIGNAL_POSITIONS_M) else GIZA_DIST_M + 500.0
    else:
        hi = pos
        lo = SIGNAL_POSITIONS_M[i - 1] if i > 0 else max(0.0, RAMSES_DIST_M - 500.0)
    return min(lo, hi), max(lo, hi)


def _train_chainage_interval(position_m, direction):
    """Occupied chainage interval of a train, including its full consist length."""
    front = _front_position_m(position_m, direction)
    rear = position_m - direction * TRAIN_REAR_Z * SCENE_METERS_PER_UNIT
    return min(front, rear), max(front, rear)


def _section_occupied(track_group, lo_m, hi_m, exclude_train_id=None):
    """Track-circuit/axle-counter style occupancy test for one directional track group."""
    lo_m, hi_m = min(lo_m, hi_m), max(lo_m, hi_m)
    for train in AI_FLEET:
        if (not train.get("active", False)
                or train.get("track_group") != track_group
                or train.get("train_id") == exclude_train_id):
            continue
        t_lo, t_hi = _train_chainage_interval(train["progress_m"], train["direction"])
        if t_lo <= hi_m and t_hi >= lo_m:
            return True

    # The player is another independently supervised train on the UP track.
    if track_group == "UP" and exclude_train_id != "PLAYER":
        p_lo, p_hi = _train_chainage_interval(progress_m, 1)
        if p_lo <= hi_m and p_hi >= lo_m:
            return True
    return False


def _points_route_ready(track_group):
    """Prove that the selected station route has a valid, continuous point path."""
    if track_group == "UP":
        return all(_steps(0, target) is not None for target in _effective_routes())
    if track_group == "DOWN":
        # The opposing line has its own fixed west-side station ladder.
        return True
    return False


def _crossing_route_locked(lo_m, hi_m):
    """A signal route over a road crossing is proved only after both gates are down."""
    for bridge in BRIDGES:
        if bridge.get("kind", "bridge") == "tunnel":
            continue
        if lo_m <= bridge["dist"] <= hi_m:
            gates_down = (bridge.get("gate_in", GATE_UP_DEG) <= 4.0 and
                          bridge.get("gate_out", GATE_UP_DEG) <= 4.0)
            if bridge.get("light") != "red" or not gates_down:
                return False
    return True


def _signal_aspect_for(i, direction, track_group, exclude_train_id=None):
    """Three-aspect signal from block occupancy, points proof and crossing interlocking."""
    hold_key = (track_group, i)
    if hold_key in signal_holds or not _points_route_ready(track_group):
        return "red"

    lo, hi = _signal_block_bounds(i, direction)
    if (_section_occupied(track_group, lo, hi, exclude_train_id)
            or not _crossing_route_locked(lo, hi)):
        return "red"

    next_i = i + direction
    if 0 <= next_i < len(SIGNAL_POSITIONS_M):
        if (track_group, next_i) in signal_holds:
            return "yellow"
        nlo, nhi = _signal_block_bounds(next_i, direction)
        if (_section_occupied(track_group, nlo, nhi, exclude_train_id)
                or not _crossing_route_locked(nlo, nhi)):
            return "yellow"
    return "green"


def signal_aspect(i):
    """Aspect for the player's UP direction; the DOWN direction has its own aspects."""
    return _signal_aspect_for(i, 1, "UP", "PLAYER")


def _signal_supervision_limit(position_m, current_speed_kmh, direction,
                              track_group, train_id=None, brake_kmh_s=None,
                              distance_metric=1.0):
    """ATP permitted speed from the next signal and any following red target."""
    front_m = _front_position_m(position_m, direction)
    upcoming = []
    for i, sig_m in enumerate(SIGNAL_POSITIONS_M):
        gap = direction * (sig_m - front_m)
        if gap >= -2.0:
            upcoming.append((gap, i))
    if not upcoming:
        return MAX_SPEED_KMH, "LINE"
    upcoming.sort()
    gap, idx = upcoming[0]
    gap_track_m = gap * max(1.0, float(distance_metric))
    aspect = _signal_aspect_for(idx, direction, track_group, train_id)
    result, label = MAX_SPEED_KMH, "LINE"
    reaction_m = (current_speed_kmh / 3.6) * SPEED_DISTANCE_SCALE * BRAKE_REACTION_S
    # Use only 80% of the train's declared service-brake rate for ATP prediction,
    # leaving margin for brake build-up and changing adhesion.
    curve_decel = (ATP_DESIGN_KMH_PER_SEC if brake_kmh_s is None else
                   min(ATP_DESIGN_KMH_PER_SEC, max(0.5, float(brake_kmh_s) * 0.80)))

    if aspect == "yellow":
        result, label = YELLOW_LIMIT_KMH, "YELLOW 120"
        next_i = idx + direction
        if 0 <= next_i < len(SIGNAL_POSITIONS_M):
            next_aspect = _signal_aspect_for(next_i, direction, track_group, train_id)
            if next_aspect == "red":
                red_gap = direction * (SIGNAL_POSITIONS_M[next_i] - front_m)
                room = red_gap * max(1.0, float(distance_metric)) - SIGNAL_STOP_MARGIN_M - reaction_m
                result = min(result, _curve_limit(0.0, room, curve_decel))
                label = "YELLOW / BRAKE FOR RED"

    elif aspect == "red":
        room = gap_track_m - SIGNAL_STOP_MARGIN_M - reaction_m
        result = min(result, _curve_limit(0.0, room, curve_decel))
        label = "RED SIGNAL"
        # After passing a yellow signal, retain the 120 km/h ceiling until the
        # red target is passed or legitimately clears.
        previous_i = idx - direction
        if 0 <= previous_i < len(SIGNAL_POSITIONS_M):
            previous_gap = direction * (SIGNAL_POSITIONS_M[previous_i] - front_m)
            if previous_gap < 0.0 and _signal_aspect_for(
                    previous_i, direction, track_group, train_id) == "yellow":
                result = min(result, YELLOW_LIMIT_KMH)
                label = "YELLOW 120 / RED TARGET"

    return max(0.0, result), label


def update_signals(dt):
    """Update persistent signal incidents and stop acknowledgement; no timed green reset."""
    global signal_event_timer, yellow_zone_active, yellow_zone_end_m
    global red_stop_signal_idx, red_stop_elapsed_s

    # Random operating incidents are latched until the player has stopped at the
    # red signal and completed the 10-second acknowledgement. They never expire
    # while the train is still approaching, preventing red-to-green surprises.
    player_branch = _player_custom_route_context()
    if player_branch is None:
        signal_event_timer -= dt
        if signal_event_timer <= 0.0:
            signal_event_timer = random.uniform(55.0, 95.0)
            candidates = [i for i in range(len(SIGNAL_POSITIONS_M))
                          if _front_gap_m(i) >= SIGNAL_MIN_WARNING_M
                          and ("UP", i) not in signal_holds]
            candidates.sort(key=_front_gap_m)
            if candidates:
                chosen = random.choice(candidates[:min(3, len(candidates))])
                signal_holds[("UP", chosen)] = {
                    "reason": random.choice(SIGNAL_REASONS),
                    "stop_elapsed": 0.0,
                }

    active_hold = None
    if player_branch is None:
        for i in range(len(SIGNAL_POSITIONS_M)):
            if ("UP", i) not in signal_holds:
                continue
            gap = _front_gap_m(i)
            if -2.0 <= gap <= SIGNAL_STOP_MARGIN_M + 100.0:
                active_hold = i
                break

    if active_hold is not None and speed < 0.25:
        if red_stop_signal_idx != active_hold:
            red_stop_signal_idx = active_hold
            red_stop_elapsed_s = 0.0
        red_stop_elapsed_s += dt
        hold = signal_holds.get(("UP", active_hold))
        if hold is not None:
            hold["stop_elapsed"] = red_stop_elapsed_s
        if red_stop_elapsed_s >= RED_MANDATORY_STOP_S:
            signal_holds.pop(("UP", active_hold), None)
            red_stop_satisfied_signals.add(active_hold)
            red_stop_signal_idx = None
            red_stop_elapsed_s = 0.0
    else:
        red_stop_signal_idx = None
        red_stop_elapsed_s = 0.0

    # This state is used only for HUD feedback. ATP supervision itself is
    # recomputed continuously from the next signal and target red signal.
    yellow_zone_active = False
    yellow_zone_end_m = None
    if player_branch is not None:
        branch_records = _player_route_signal_records(player_branch)
        branch_front = _front_position_m(progress_m, 1)
        upcoming_branch = [(r["pos_m"] - branch_front, idx)
                           for idx, r in enumerate(branch_records) if r["pos_m"] - branch_front >= -1.0]
        if upcoming_branch:
            _, branch_idx = min(upcoming_branch)
            branch_aspect = _custom_route_signal_aspect(player_branch, branch_records, branch_idx)
            yellow_zone_active = branch_aspect == "yellow"
            yellow_zone_end_m = (branch_records[branch_idx + 1]["pos_m"]
                                 if branch_idx + 1 < len(branch_records) else GIZA_DIST_M)
    else:
        nxt = next((i for i in range(len(SIGNAL_POSITIONS_M)) if _front_gap_m(i) >= -1.0), None)
        if nxt is not None:
            asp = signal_aspect(nxt)
            if asp == "yellow":
                yellow_zone_active = True
                yellow_zone_end_m = SIGNAL_POSITIONS_M[nxt + 1] if nxt + 1 < len(SIGNAL_POSITIONS_M) else GIZA_DIST_M
            elif asp == "red" and nxt > 0 and _front_gap_m(nxt - 1) < 0.0:
                yellow_zone_active = signal_aspect(nxt - 1) == "yellow"
                yellow_zone_end_m = SIGNAL_POSITIONS_M[nxt]


def signal_hud_info():
    route_id = _player_custom_route_context()
    if route_id is not None:
        branch_info = _custom_route_signal_hud_info(route_id)
        if branch_info is not None:
            return branch_info

    nxt = next((i for i in range(len(SIGNAL_POSITIONS_M)) if _front_gap_m(i) >= -1.0), None)
    ahead = sorted(((i, h) for (group, i), h in signal_holds.items()
                    if group == "UP" and _front_gap_m(i) >= -1.0), key=lambda item: _front_gap_m(item[0]))
    hold_i = ahead[0][0] if ahead else None
    if nxt is None:
        name, aspect, dist = "-", "green", 0.0
        title = "NO MORE SIGNALS  -  GIZA HOME CLEAR"
    else:
        name, aspect, dist = f"S{nxt + 1:02d}", signal_aspect(nxt), max(0.0, _front_gap_m(nxt))
        title = {
            "green": "GREEN  -  PROCEED",
            "yellow": "YELLOW  -  MAX 120 KM/H / PREPARE TO STOP",
            "red": "RED  -  STOP BEFORE SIGNAL",
        }[aspect]

    if red_stop_signal_idx is not None:
        rem = max(0.0, RED_MANDATORY_STOP_S - red_stop_elapsed_s)
        detail = f"RED STOP at S{red_stop_signal_idx + 1:02d}: hold {rem:.1f} s / {RED_MANDATORY_STOP_S:.0f} s"
    elif hold_i is not None:
        hold_reason = signal_holds[("UP", hold_i)]["reason"]
        detail = f"RED at S{hold_i + 1:02d} ({_front_gap_m(hold_i) / 1000.0:.2f} km): {hold_reason}"
    elif aspect == "yellow":
        next_name = f"S{nxt + 2:02d}" if nxt is not None and nxt + 1 < len(SIGNAL_POSITIONS_M) else "END OF LINE"
        detail = f"YELLOW LIMIT 120 km/h  •  NEXT TARGET {next_name}"
    elif aspect == "red":
        detail = f"RED TARGET  •  STOPPING DISTANCE {max(0.0, dist - SIGNAL_STOP_MARGIN_M):.0f} m"
    elif atp_active:
        detail = "ATP SPEED SUPERVISION"
    else:
        detail = "LINE CLEAR  •  ROUTE / BLOCKS PROVED"

    return {
        "name": name,
        "aspect": aspect,
        "dist_m": dist,
        "title": title,
        "detail": detail,
        "sig": (name, aspect, int(dist // 25), detail,
                int(yellow_zone_active), int(round(red_stop_elapsed_s * 10))),
    }


def draw_signals():
    for i, pos in enumerate(SIGNAL_POSITIONS_M):
        if abs(progress_m - pos) > 650.0:
            continue
        z = (progress_m - pos) / SCENE_METERS_PER_UNIT
        offset = _mainline_offset(pos)
        up_x, down_x = SIGNAL_X + offset, SIGNAL_DOWN_X + offset
        # UP direction signal (player train).
        box(up_x, 2.5, z, 0.18, 5.0, 0.18, (0.20, 0.22, 0.25), "metal")
        box(up_x, 0.14, z, 0.6, 0.28, 0.6, (0.55, 0.55, 0.52), "concrete")
        _signal_head(up_x, 4.15, z + 0.05, 0.0, signal_aspect(i), 0.23)
        box(up_x, 2.7, z + 0.11, 0.55, 0.28, 0.04, (0.93, 0.93, 0.90))
        # DOWN direction signal, independently controlled by DOWN block occupancy.
        box(down_x, 2.5, z, 0.18, 5.0, 0.18, (0.20, 0.22, 0.25), "metal")
        box(down_x, 0.14, z, 0.6, 0.28, 0.6, (0.55, 0.55, 0.52), "concrete")
        _signal_head(down_x, 4.15, z + 0.05, 180.0,
                     _signal_aspect_for(i, -1, "DOWN", None), 0.23)
        box(down_x, 2.7, z + 0.11, 0.55, 0.28, 0.04, (0.93, 0.93, 0.90))
    _draw_custom_route_signals()


def _branch_stop_position(end_m, direction):
    return (None if end_m is None else
            end_m + direction * (TRAIN_FRONT_Z * SCENE_METERS_PER_UNIT - BRANCH_END_CLEARANCE_M))


def _branch_stop_speed(position_m, speed_kmh, stop_m, direction, brake_kmh_s):
    if stop_m is None:
        return MAX_SPEED_KMH
    reaction_m = speed_kmh / 3.6 * SPEED_DISTANCE_SCALE * BRAKE_REACTION_S
    # Chainage is a lower bound on distance along the drawn rail. Using it
    # avoids overestimating the room left when a curve flattens near the end.
    room = direction * (stop_m - position_m) - reaction_m
    decel = min(ATP_DESIGN_KMH_PER_SEC, max(0.5, brake_kmh_s * 0.80))
    return _curve_limit(0.0, room, decel)


def atp_limit_kmh():
    """Player ATP follows the current route and the full-consist service-brake capability."""
    limit, label = MAX_SPEED_KMH, "LINE"
    player_brake_rate = player_consist_force_model(speed)["service_brake_kmh_s"]
    curve_decel = min(ATP_DESIGN_KMH_PER_SEC, max(0.5, player_brake_rate * 0.80))
    route_metric = route_metric_from_offset(progress_m, line_offset_at)
    branch_id = _player_custom_route_context()
    if branch_id is not None:
        signal_limit, signal_label = _custom_route_signal_supervision_limit(
            progress_m, speed, branch_id, brake_kmh_s=player_brake_rate,
            route_fn=line_offset_at, distance_metric=route_metric)
    else:
        signal_limit, signal_label = _signal_supervision_limit(
            progress_m, speed, 1, "UP", "PLAYER", player_brake_rate,
            distance_metric=route_metric)
    if signal_limit < limit:
        limit, label = signal_limit, signal_label
    branch_stop = _branch_stop_position(branch_end_at(), 1)
    branch_limit = _branch_stop_speed(progress_m, speed, branch_stop, 1, player_brake_rate)
    if branch_limit <= limit and branch_stop is not None:
        limit, label = branch_limit, "END OF BRANCH"

    nose = progress_m - TRAIN_FRONT_Z * SCENE_METERS_PER_UNIT
    tail = progress_m - TRAIN_REAR_Z * SCENE_METERS_PER_UNIT

    # Fixed speed restrictions, including the 40 km/h turnout envelopes. The
    # braking curve starts before the restriction; 40 km/h is not a stop command.
    reaction_m = (speed / 3.6) * SPEED_DISTANCE_SCALE * BRAKE_REACTION_S
    zones = list(SPEED_ZONES) + [(a, b, XO_SPEED_KMH, "POINTS")
                                 for a, b, _, _ in _transitions()]
    zones.extend((min(item["p0"][1], item["p1"][1]),
                  max(item["p0"][1], item["p1"][1]), XO_SPEED_KMH, "CUSTOM POINTS")
                 for item in (*BUILDER_ITEMS, *_station_siding_items()) if item.get("type") == "points" and
                 BUILDER_POINTS_ROUTE_SELECTION.get(item.get("points_id"), False) and
                 point_geometry_report(item)["valid"])
    for a, b, lim, name in zones:
        if tail > b:
            continue
        room = (a - nose) * route_metric - reaction_m
        v = lim if nose >= a else _curve_limit(lim, room, curve_decel)
        if v < limit:
            limit, label = v, name

    if CUSTOM_STATION_STOP is not None:
        return 0.0, "STATION STOP"
    station = next_player_station() if stopped_at is None else None
    if station is not None:
        room = station[0] - progress_m
        if room > 0.5:
            v = max(_curve_limit(0.0, room * route_metric - reaction_m, curve_decel),
                    STATION_CREEP_KMH)
        else:
            v = 0.0
        if v < limit:
            limit, label = v, "STOP"

    # A mandatory stop timer can hold the brakes only after the train is already
    # stationary at a red signal. Yellow by itself can never force a zero limit.
    if red_stop_signal_idx is not None and speed < 0.3:
        return 0.0, "RED 10s STOP"
    return max(0.0, limit), label


def _player_custom_route_context(position_m=None):
    """Return the active user-built turnout ID when the player is actually on it/its branch."""
    p = progress_m if position_m is None else float(position_m)
    _, route_id = _builder_route_context(p)
    return route_id


def _player_route_signal_records(route_id, position_m=None, direction=1, offset_fn=None,
                                 branch=None):
    """Build branch-local signal records for either travel direction.

    Manual signals attached to this branch take precedence. Missing signals are
    projected along the branch at fixed intervals; adjacent-track signals are
    never borrowed as movement authority.
    """
    direction = 1 if int(direction) >= 0 else -1
    p = progress_m if position_m is None else float(position_m)
    if branch is None:
        branch, _ = _builder_route_context(p, direction)
    if branch is None:
        return []
    start_q, end_q, terminal, _ = branch
    route_fn = offset_fn or line_offset_at
    base_fn = _base_line_offset_at if direction > 0 else _base_opposing_line_offset_at
    front = _front_position_m(p, direction)
    records, used_positions = [], []

    user_signals = []
    for index, item in enumerate(BUILDER_ITEMS):
        if item.get("type") != "signal":
            continue
        m = float(item.get("chainage_m", -1.0))
        if not start_q <= direction * m < end_q or direction * (m - front) < -2.0:
            continue
        route_x = route_fn(m)
        track_x = item.get("track_x")
        if track_x is None:
            if abs(abs(float(item.get("x", route_x)) - route_x) - 3.35) > 1.8:
                continue
            track_x = route_x
        if abs(float(track_x) - route_x) > 2.6:
            continue
        user_signals.append((m, index, item, route_x))

    user_signals.sort(key=lambda row: direction * row[0])
    for seq, (m, index, item, route_x) in enumerate(user_signals, 1):
        signal_id = item.get("signal_id") or f"{route_id}-S{seq:02d}"
        side = float(item.get("side", 1.0))
        signal_x = float(item.get("x", route_x + side * 3.35))
        records.append({
            "name": str(signal_id), "key": str(signal_id), "pos_m": m,
            "track_x": route_x, "signal_x": signal_x, "side": side,
            "route_id": route_id, "custom": True,
        })
        used_positions.append(m)

    for sig_index, sig_m in enumerate(SIGNAL_POSITIONS_M):
        if not start_q <= direction * sig_m < end_q or direction * (sig_m - front) < -2.0:
            continue
        route_x = route_fn(sig_m)
        if abs(route_x - base_fn(sig_m)) < 0.80:
            continue
        if any(abs(sig_m - used_m) < 180.0 for used_m in used_positions):
            continue
        records.append({
            "name": f"{route_id}-S{sig_index + 1:02d}",
            "key": f"AUTO-MAIN-{sig_index:02d}",
            "pos_m": float(sig_m), "track_x": route_x,
            "signal_x": route_x + 3.35, "side": 1.0,
            "route_id": route_id, "custom": False,
        })
        used_positions.append(float(sig_m))

    sig_q = start_q + 650.0
    auto_n = 1
    while sig_q < end_q:
        sig_m = direction * sig_q
        if sig_q >= direction * front - 2.0:
            route_x = route_fn(sig_m)
            if (abs(route_x - base_fn(sig_m)) >= 0.80 and
                    not any(abs(sig_m - used_m) < 180.0 for used_m in used_positions)):
                records.append({
                    "name": f"{route_id}-A{auto_n:02d}",
                    "key": f"AUTO-BRANCH-{auto_n:02d}",
                    "pos_m": sig_m, "track_x": route_x,
                    "signal_x": route_x + 3.35, "side": 1.0,
                    "route_id": route_id, "custom": False,
                })
        sig_q += 900.0
        auto_n += 1

    if terminal:
        end_m = direction * end_q
        records.append({
            "name": f"{route_id}-END", "key": "BRANCH-END",
            "pos_m": float(end_m), "track_x": route_fn(end_m),
            "signal_x": route_fn(end_m) + 3.35, "side": 1.0,
            "route_id": route_id, "custom": False, "end_target": True,
        })
    records.sort(key=lambda record: direction * record["pos_m"])
    if records:
        records[-1]["block_end_m"] = direction * end_q
    return records


def _custom_route_section_occupied(route_id, lo_m, hi_m, route_fn=None, exclude_train_id=None):
    """Branch-aware block occupancy; adjacent parallel tracks do not occupy this route."""
    lo_m, hi_m = min(float(lo_m), float(hi_m)), max(float(lo_m), float(hi_m))
    target_fn = route_fn or (lambda chainage: route_offset_at(chainage, 1, (route_id,)))
    for train in AI_FLEET:
        if not train.get("active", False) or train.get("train_id") == exclude_train_id:
            continue
        t_lo, t_hi = _train_chainage_interval(train["progress_m"], train["direction"])
        if t_lo > hi_m or t_hi < lo_m:
            continue
        probe_m = _clamp(train["progress_m"], lo_m, hi_m)
        other_x = track_offset_for_train(train, probe_m)
        if abs(target_fn(probe_m) - other_x) <= 2.35:
            return True

    if exclude_train_id != "PLAYER":
        p_lo, p_hi = _train_chainage_interval(progress_m, 1)
        if p_lo <= hi_m and p_hi >= lo_m:
            probe_m = _clamp(progress_m, lo_m, hi_m)
            if abs(target_fn(probe_m) - line_offset_at(probe_m)) <= 2.35:
                return True
    return False


def _custom_route_signal_aspect(route_id, records, index, direction=1,
                                train_id="PLAYER", route_fn=None):
    if not records or index < 0 or index >= len(records):
        return "red"
    record = records[index]
    if record.get("end_target"):
        return "red"
    hold_key = (f"BRANCH:{route_id}", record["key"])
    if hold_key in signal_holds:
        return "red"
    if index + 1 < len(records):
        next_m = records[index + 1]["pos_m"]
    else:
        next_m = record["block_end_m"]
    lo, hi = sorted((record["pos_m"], next_m))
    if (_custom_route_section_occupied(route_id, lo, hi, route_fn, train_id)
            or not _crossing_route_locked(lo, hi)):
        return "red"
    if index + 1 < len(records):
        next_record = records[index + 1]
        next_hold = (f"BRANCH:{route_id}", next_record["key"])
        if index + 2 < len(records):
            next2_m = records[index + 2]["pos_m"]
        else:
            next2_m = next_record["block_end_m"]
        nlo, nhi = sorted((next_record["pos_m"], next2_m))
        if (next_record.get("end_target") or next_hold in signal_holds
                or _custom_route_section_occupied(route_id, nlo, nhi, route_fn, train_id)
                or not _crossing_route_locked(nlo, nhi)):
            return "yellow"
    return "green"


def _custom_route_signal_supervision_limit(position_m, current_speed_kmh, route_id,
                                           direction=1, train_id="PLAYER", route_fn=None,
                                           brake_kmh_s=None, distance_metric=None, branch=None,
                                           track_group="UP"):
    direction = 1 if int(direction) >= 0 else -1
    fn = route_fn or (lambda chainage: route_offset_at(chainage, direction, (route_id,)))
    if distance_metric is None:
        distance_metric = route_metric_from_offset(position_m, fn)
    distance_metric = max(1.0, float(distance_metric))
    records = _player_route_signal_records(route_id, position_m, direction, fn, branch)
    if not records:
        return _signal_supervision_limit(position_m, current_speed_kmh, direction,
                                        track_group, train_id, brake_kmh_s, distance_metric)
    front_m = _front_position_m(position_m, direction)
    upcoming = [(direction * (record["pos_m"] - front_m), i)
                for i, record in enumerate(records)
                if direction * (record["pos_m"] - front_m) >= -2.0]
    if not upcoming:
        return 0.0, "END OF CUSTOM SIGNAL ROUTE"
    gap, index = min(upcoming)
    if records[index].get("end_target"):
        # Continuous branch-end ATP applies separately, even before entry.
        return MAX_SPEED_KMH, "CUSTOM LINE"
    aspect = _custom_route_signal_aspect(route_id, records, index, direction, train_id, fn)
    reaction_m = (current_speed_kmh / 3.6) * SPEED_DISTANCE_SCALE * BRAKE_REACTION_S
    result, label = MAX_SPEED_KMH, "CUSTOM LINE"
    curve_decel = (ATP_DESIGN_KMH_PER_SEC if brake_kmh_s is None else
                   min(ATP_DESIGN_KMH_PER_SEC, max(0.5, float(brake_kmh_s) * 0.80)))
    if aspect == "yellow":
        result, label = YELLOW_LIMIT_KMH, "BRANCH YELLOW 120"
        if index + 1 < len(records):
            next_aspect = _custom_route_signal_aspect(route_id, records, index + 1,
                                                      direction, train_id, fn)
            if next_aspect == "red" and not records[index + 1].get("end_target"):
                red_gap = direction * (records[index + 1]["pos_m"] - front_m)
                room = red_gap * distance_metric - SIGNAL_STOP_MARGIN_M - reaction_m
                result = min(result, _curve_limit(0.0, room, curve_decel))
                label = "BRANCH YELLOW / BRAKE FOR RED"
    elif aspect == "red":
        room = gap * distance_metric - SIGNAL_STOP_MARGIN_M - reaction_m
        result = min(result, _curve_limit(0.0, room, curve_decel))
        label = "BRANCH RED SIGNAL"
    return max(0.0, result), label


def custom_route_signal_supervision_for_train(train):
    """Shared branch ATP entry point used by any service configured for a custom route."""
    direction = train["direction"]
    route_fn = lambda chainage: track_offset_for_train(train, chainage)
    branch, route_id = _builder_route_context(train["progress_m"], direction,
                                              _train_route_points(train))
    distance_metric = route_metric_from_offset(train["progress_m"], route_fn)
    if not route_id:
        return _signal_supervision_limit(
            train["progress_m"], train["speed_kmh"], direction,
            train["track_group"], train["train_id"], train.get("brake_kmh_s"),
            distance_metric=distance_metric)
    return _custom_route_signal_supervision_limit(
        train["progress_m"], train["speed_kmh"], route_id,
        direction=direction, train_id=train["train_id"], route_fn=route_fn,
        brake_kmh_s=train.get("brake_kmh_s"), branch=branch,
        track_group=train["track_group"], distance_metric=distance_metric)


def _custom_route_signal_hud_info(route_id):
    records = _player_route_signal_records(route_id, direction=1, offset_fn=line_offset_at)
    if not records:
        return None
    front_m = _front_position_m(progress_m, 1)
    upcoming = [(record["pos_m"] - front_m, i) for i, record in enumerate(records)
                if record["pos_m"] - front_m >= -1.0]
    if not upcoming:
        # Never show the adjacent mainline's signal when the locomotive is on a branch.
        return {
            "name": f"{route_id}-END", "aspect": "red", "dist_m": 0.0,
            "title": "RED - END OF CUSTOM BRANCH", 
            "detail": "Branch end reached - do not proceed without extending the track",
            "sig": (f"{route_id}-END", "red", 0, "BRANCH END", 0, 0),
            "branch": True, "route_id": route_id,
        }
    gap, index = min(upcoming)
    record = records[index]
    aspect = _custom_route_signal_aspect(route_id, records, index, 1, "PLAYER", line_offset_at)
    title = {
        "green": "GREEN - PROCEED ON YOUR BRANCH",
        "yellow": "YELLOW - MAX 120 KM/H / PREPARE TO STOP",
        "red": "RED - STOP BEFORE BRANCH SIGNAL",
    }[aspect]
    if record.get("end_target"):
        title = "RED - END OF CUSTOM BRANCH"
        detail = "Stop before the end of the drawn track"
    elif aspect == "yellow" and index + 1 < len(records):
        detail = f"{route_id} route: next target {records[index + 1]['name']}"
    elif aspect == "red":
        detail = f"{record['name']} protects your branch block / crossing"
    else:
        detail = f"{route_id} branch route / block proved"
    return {
        "name": record["name"], "aspect": aspect,
        "dist_m": max(0.0, gap), "title": title, "detail": detail,
        "sig": (record["name"], aspect, int(max(0.0, gap) // 25), detail,
                int(yellow_zone_active), int(round(red_stop_elapsed_s * 10))),
        "branch": True, "route_id": route_id,
    }


