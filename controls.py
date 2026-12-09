"""Keyboard controls and custom Points list/route control.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def reset_all():
    reset_train_state()
    reset_bridge_traffic()
    reset_signals()


def key_callback(window, key, scancode, action, mods):
    global camera_mode, paused, map_visible, eb_latched, bridge_cam_enabled, camera_yaw, camera_pitch, night_mode
    global BUILDER_MODE, BUILDER_PENDING_START, BUILDER_AUTOSAVE_MESSAGE
    global BUILDER_CENTER_CHAINAGE_M, BUILDER_ACTIVE_POINTS_ID, BUILDER_POINTS_LIST_FOCUS
    global BUILDER_STATION_DRAFT
    global BUILDER_3D_ENABLED, BUILDER_ORBIT_ACTIVE
    if action not in (glfw.PRESS, glfw.REPEAT):
        return
    if BUILDER_MODE and BUILDER_STATION_DRAFT is not None:
        if key == glfw.KEY_ENTER and action == glfw.PRESS:
            finish_builder_station()
        elif key == glfw.KEY_BACKSPACE:
            BUILDER_STATION_DRAFT["name"] = BUILDER_STATION_DRAFT["name"][:-1]
        elif key == glfw.KEY_ESCAPE:
            BUILDER_STATION_DRAFT = None
            BUILDER_AUTOSAVE_MESSAGE = "Station placement cancelled"
        return
    if key == glfw.KEY_F6 and action == glfw.PRESS:
        toggle_builder_mode(window)
        return
    if BUILDER_MODE:
        if _handle_bridge_edit_key(key, action, mods):
            return
        if key == glfw.KEY_ESCAPE and action == glfw.PRESS:
            toggle_builder_mode(window)
        elif key == glfw.KEY_TAB and action == glfw.PRESS:
            BUILDER_3D_ENABLED = not BUILDER_3D_ENABLED
            BUILDER_ORBIT_ACTIVE = False
            BUILDER_AUTOSAVE_MESSAGE = "3D view" if BUILDER_3D_ENABLED else "Plan view"
        elif key == glfw.KEY_1 and action == glfw.PRESS:
            builder_set_tool("track")
        elif key == glfw.KEY_2 and action == glfw.PRESS:
            builder_set_tool("curve")
        elif key == glfw.KEY_3 and action == glfw.PRESS:
            builder_set_tool("signal")
        elif key == glfw.KEY_4 and action == glfw.PRESS:
            builder_set_tool("station")
        elif key == glfw.KEY_5 and action == glfw.PRESS:
            builder_set_tool("erase")
        elif key == glfw.KEY_6 and action == glfw.PRESS:
            builder_set_tool("points")
        elif key == glfw.KEY_7 and action == glfw.PRESS:
            builder_set_tool("road")
        elif key == glfw.KEY_8 and action == glfw.PRESS:
            builder_set_tool("city" if mods & glfw.MOD_SHIFT else "city_rail")
        elif key in (glfw.KEY_0, glfw.KEY_KP_0) and action == glfw.PRESS:
            builder_set_tool("bridge")
        elif key == glfw.KEY_9 and action == glfw.PRESS:
            builder_set_tool("grass")
        elif key == glfw.KEY_S and (mods & glfw.MOD_CONTROL) and action == glfw.PRESS:
            save_builder_layout()
        elif key == glfw.KEY_O and (mods & glfw.MOD_CONTROL) and action == glfw.PRESS:
            load_builder_layout()
        elif key == glfw.KEY_Z and (mods & glfw.MOD_CONTROL) and action == glfw.PRESS:
            _undo_builder_edit()
        elif key == glfw.KEY_F and action == glfw.PRESS:
            fbw, fbh = glfw.get_framebuffer_size(window)
            _builder_fit_route(max(1, fbw), max(1, fbh))
            BUILDER_AUTOSAVE_MESSAGE = "Full-route overview"
        elif key == glfw.KEY_H and action == glfw.PRESS:
            _builder_focus(progress_m)
            BUILDER_AUTOSAVE_MESSAGE = "Focused on player train"
        elif key == glfw.KEY_G and action == glfw.PRESS:
            _builder_focus(BASHTIL_DIST_M)
            BUILDER_AUTOSAVE_MESSAGE = "Focused on Bashtil"
        return
    if key == glfw.KEY_ESCAPE:
        glfw.set_window_should_close(window, True)
    elif key == glfw.KEY_SPACE:
        paused = not paused
    elif key == glfw.KEY_B:
        eb_latched = True
    elif key == glfw.KEY_N:
        night_mode = not night_mode
    elif key == glfw.KEY_R:
        reset_all()
        paused = False
    elif key == glfw.KEY_C:
        camera_mode = (camera_mode + 1) % CAMERA_MODES
        camera_yaw = camera_pitch = 0.0
    elif key == glfw.KEY_J:
        cycle_custom_points(-1)
    elif key == glfw.KEY_K:
        cycle_custom_points(1)
    elif key == glfw.KEY_L:
        toggle_points()
    elif key == glfw.KEY_V:
        camera_mode = 0 if camera_mode == 4 else 4
        camera_yaw = camera_pitch = 0.0
    elif key == glfw.KEY_T:
        bridge_cam_enabled = not bridge_cam_enabled
    elif key == glfw.KEY_H and horn is not None:
        horn.play()
    elif key == glfw.KEY_M:
        map_visible = not map_visible
    elif key == glfw.KEY_ENTER and (stopped_at is not None or CUSTOM_STATION_STOP is not None):
        if stopped_at == 2:
            reset_all()
        else:
            depart_from_station()
            paused = False


def update_audio():
    global engine_channel, bridge_channel, bridge_was_active, wheel_channel, wheel_sound_band
    if not AUDIO_OK:
        return
    audio_speed = 0.0 if paused else speed
    if engine is not None:
        try:
            if audio_speed > 1 and (engine_channel is None or not engine_channel.get_busy()):
                engine_channel = engine.play(loops=-1)
            elif audio_speed <= 1 and engine_channel is not None and engine_channel.get_busy():
                engine_channel.stop()
        except Exception:
            pass
    if wheel_sound_bank:
        try:
            if audio_speed > 2.0:
                band = min((40, 80, 120, 160, 200, 220), key=lambda b: abs(b - audio_speed))
                if wheel_channel is None or not wheel_channel.get_busy() or wheel_sound_band != band:
                    if wheel_channel is not None:
                        wheel_channel.stop()
                    wheel_channel = wheel_sound_bank[band].play(loops=-1)
                    wheel_sound_band = band
                wheel_channel.set_volume(min(0.72, 0.12 + audio_speed / MAX_SPEED_KMH))
            elif wheel_channel is not None and wheel_channel.get_busy():
                wheel_channel.stop()
                wheel_channel = None
                wheel_sound_band = None
        except Exception:
            pass
    if bridge_sound is not None:
        try:
            if paused:
                player_bridge_active = False
                nearest_ai_bridge_gap = None
            else:
                custom_bridges = _placed_bridge_crossings()
                player_bridge_active = any(
                    train_blocks_bridge(BRIDGE_SOUND_RANGE_M, 2.0, 0.0, None, B["dist"])
                    for B in BRIDGES) or any(_placed_bridge_train_near(bridge, BRIDGE_SOUND_RANGE_M)
                                              for bridge in custom_bridges)
                ai_gaps = []
                for train in AI_FLEET:
                    if not train.get("active", False):
                        continue
                    gap_m = _player_service_train_clearance_m(train)
                    if gap_m >= AI_BRIDGE_AUDIO_AUDIBLE_RANGE_M:
                        continue
                    if (any(_service_train_blocks_bridge(train, B["dist"], BRIDGE_SOUND_RANGE_M)
                            for B in BRIDGES) or any(_placed_bridge_train_near(
                            bridge, BRIDGE_SOUND_RANGE_M, train=train) for bridge in custom_bridges)):
                        ai_gaps.append(gap_m)
                nearest_ai_bridge_gap = min(ai_gaps) if ai_gaps else None

            bridge_volume = _bridge_audio_volume(player_bridge_active, nearest_ai_bridge_gap)
            bridge_active = bridge_volume > 0.001 and not paused
            if bridge_active:
                if bridge_channel is None or not bridge_channel.get_busy():
                    bridge_channel = bridge_sound.play(loops=-1)
                if bridge_channel is not None:
                    bridge_channel.set_volume(bridge_volume)
            elif bridge_channel is not None:
                bridge_channel.stop()
                bridge_channel = None
            bridge_was_active = bridge_active and bridge_channel is not None
        except Exception as exc:
            print("Bridge audio error:", exc)


def _opposing_transitions():
    global _OPPOSING_TRANSITIONS_CACHE
    if _OPPOSING_TRANSITIONS_CACHE is None:
        transitions = []
        for k, _station_m in enumerate((BASHTIL_DIST_M, GIZA_DIST_M)):
            low = XO_STARTS_M[k]
            high = XO_EXIT_STARTS_M[k + 1]
            transitions.append((low, low + XO_LENGTH_M, MAIN_DOWN_X, LINE_X[4]))
            transitions.append((high, high + XO_LENGTH_M, LINE_X[4], MAIN_DOWN_X))
        _OPPOSING_TRANSITIONS_CACHE = tuple(sorted(transitions, key=lambda item: item[0]))
    return _OPPOSING_TRANSITIONS_CACHE


def opposing_line_offset_at(p):
    """DOWN route wrapper over the same directional route evaluator as the UP line."""
    return route_offset_at(p, -1)


def _track_heading_deg_at(p, offset_fn):
    """Small yaw correction from the local track tangent; positive route runs toward -Z."""
    eps = 2.0
    dx_dp = (offset_fn(p + eps) - offset_fn(p - eps)) / (2.0 * eps)
    slope_per_scene_m = dx_dp * SCENE_METERS_PER_UNIT
    return -math.degrees(math.atan(slope_per_scene_m))


def next_points_index():
    for k, xs in enumerate(XO_STARTS_M):
        if progress_m < xs + XO_BLOCK_END_M:
            return k
    return None


def next_points_route():
    k = next_points_index()
    return _effective_routes()[k] if k is not None else 0


def _point_station_lock_zones(k):
    entry = XO_STARTS_M[k]
    exit_start = XO_EXIT_STARTS_M[k + 1]
    reach = XO_LOCK_M + XO_LENGTH_M + TRAIN_LENGTH_M
    return ((entry - XO_LOCK_M, entry + reach),
            (exit_start - XO_LOCK_M, exit_start + reach))


def _point_station_locked(k, track_group="UP"):
    """Approach/route locking: points cannot be changed while a train owns either throat."""
    zones = _point_station_lock_zones(k)
    if track_group == "UP":
        p_lo, p_hi = _train_chainage_interval(progress_m, 1)
        if any(p_lo <= hi and p_hi >= lo for lo, hi in zones):
            return True
    for train in AI_FLEET:
        if not train.get("active") or train.get("track_group") != track_group:
            continue
        t_lo, t_hi = _train_chainage_interval(train["progress_m"], train["direction"])
        if any(t_lo <= hi and t_hi >= lo for lo, hi in zones):
            return True
    return False


def _builder_custom_points_ahead():
    candidates = []
    for item in (*BUILDER_ITEMS, *_station_siding_items()):
        if item.get("type") != "points":
            continue
        p0, p1 = item["p0"], item["p1"]
        if p1[1] <= progress_m + 5.0:
            continue
        start_x, start_m = p0 if p0[1] <= p1[1] else p1
        end_x, end_m = p1 if p0[1] <= p1[1] else p0
        base_x = line_offset_at(max(0.0, start_m - 10.0))
        yard_match = in_any_station_yard_zone(start_m) and min(abs(start_x - tx) for tx in LINE_X) < 1.8
        if abs(start_x - base_x) <= 2.8 or yard_match:
            candidates.append((start_m, item))
    return [item for _m, item in sorted(candidates, key=lambda pair: pair[0])]


def _builder_point_list_items():
    """Return custom turnouts relevant to the player's currently connected route."""
    items = _builder_custom_points_ahead()
    return sorted(items, key=lambda item: min(item["p0"][1], item["p1"][1]))


def cycle_custom_points(step):
    """Move the Driver HUD focus through the custom Points list (J/K)."""
    global BUILDER_POINTS_LIST_FOCUS, points_message
    items = _builder_point_list_items()
    if not items:
        BUILDER_POINTS_LIST_FOCUS = None
        points_message = "NO CUSTOM POINTS AHEAD"
        return
    ids = [item.get("points_id", "P?") for item in items]
    if BUILDER_POINTS_LIST_FOCUS in ids:
        index = ids.index(BUILDER_POINTS_LIST_FOCUS)
        index = (index + int(step)) % len(ids)
    else:
        index = 0 if step >= 0 else len(ids) - 1
    BUILDER_POINTS_LIST_FOCUS = ids[index]
    points_message = f"FOCUS {BUILDER_POINTS_LIST_FOCUS} - PRESS L TO SET ROUTE"


def toggle_points():
    global points_message, BUILDER_ACTIVE_POINTS_ID, BUILDER_POINTS_LIST_FOCUS
    custom_ahead = _builder_point_list_items()
    if custom_ahead:
        item = next((candidate for candidate in custom_ahead
                     if candidate.get("points_id") == BUILDER_POINTS_LIST_FOCUS), custom_ahead[0])
        pid = item.get("points_id", "P?")
        BUILDER_POINTS_LIST_FOCUS = pid
        geometry = point_geometry_report(item)
        if not geometry["valid"]:
            radius = geometry["min_radius_m"]
            points_message = (f"{pid} INVALID - Rmin {radius:.1f} m; "
                              f"{geometry['reason']}")
            return
        lo = min(item["p0"][1], item["p1"][1])
        hi = max(item["p0"][1], item["p1"][1])
        # Route locking: never change points while any part of the player train
        # occupies the switch lead or the turnout itself.
        train_lo, train_hi = _train_chainage_interval(progress_m, 1)
        lock_lo, lock_hi = lo - XO_LOCK_M, hi + TRAIN_LENGTH_M
        if train_lo <= lock_hi and train_hi >= lock_lo:
            points_message = f"{pid} LOCKED - TRAIN OWNS THE POINTS"
            return
        for train in AI_FLEET:
            if train.get("active"):
                ai_lo, ai_hi = _train_chainage_interval(train["progress_m"], train["direction"])
                if ai_lo <= lock_hi and ai_hi >= lock_lo:
                    points_message = f"{pid} LOCKED - OPPOSING SERVICE OCCUPIES ROUTE"
                    return
        current = bool(BUILDER_POINTS_ROUTE_SELECTION.get(pid, False))
        BUILDER_POINTS_ROUTE_SELECTION[pid] = not current
        item["route_selected"] = not current
        BUILDER_ACTIVE_POINTS_ID = pid if not current else None
        points_message = (f"CUSTOM ROUTE {pid} SELECTED" if not current
                          else f"CUSTOM ROUTE {pid} RELEASED - MAIN ROUTE")
        save_builder_layout()
        return

    k = next_points_index()
    if k is None:
        points_message = "No built-in or custom points ahead"
        return
    if progress_m > XO_STARTS_M[k] - XO_LOCK_M or _point_station_locked(k, "UP"):
        points_message = "POINTS LOCKED - APPROACH / ROUTE OCCUPIED"
        return
    reach = [t for t in range(len(LINE_X)) if _steps(0, t) is not None]
    i = reach.index(XO_ROUTES[k]) if XO_ROUTES[k] in reach else -1
    XO_ROUTES[k] = reach[(i + 1) % len(reach)]
    points_message = "ROUTE SET TO " + LINE_NAMES[XO_ROUTES[k]]


