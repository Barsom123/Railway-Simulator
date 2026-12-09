"""Railway editor tools, snapping, environment zones, and layout persistence.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def toggle_builder_mode(window=None):
    """Enter or leave the editor without resetting the simulator."""
    global BUILDER_MODE, BUILDER_PREVIOUS_PAUSED, paused
    global BUILDER_CENTER_CHAINAGE_M, BUILDER_PENDING_START, BUILDER_AUTOSAVE_MESSAGE
    global BUILDER_PAN_ACTIVE, BUILDER_ORBIT_ACTIVE, BUILDER_CURSOR, camera_dragging
    global BUILDER_BRIDGE_DRAFT, BUILDER_CITY_SNAPPED
    BUILDER_BRIDGE_DRAFT = None
    BUILDER_CITY_SNAPPED = False
    if not BUILDER_MODE:
        BUILDER_PREVIOUS_PAUSED = paused
        paused = True
        if window is not None:
            if camera_dragging:
                camera_dragging = False
                glfw.set_input_mode(window, glfw.CURSOR, glfw.CURSOR_NORMAL)
            fbw, fbh = glfw.get_framebuffer_size(window)
        else:
            fbw, fbh = W, H
        if BUILDER_3D_ENABLED:
            _builder_focus(progress_m)
        else:
            _builder_fit_route(max(1, fbw), max(1, fbh))
        BUILDER_CURSOR = (max(1, fbw) * 0.5, max(1, fbh) * 0.5)
        BUILDER_PENDING_START = None
        BUILDER_AUTOSAVE_MESSAGE = "Simulation paused"
        BUILDER_MODE = True
    else:
        BUILDER_MODE = False
        BUILDER_PENDING_START = None
        BUILDER_PAN_ACTIVE = False
        BUILDER_ORBIT_ACTIVE = False
        paused = BUILDER_PREVIOUS_PAUSED
        BUILDER_AUTOSAVE_MESSAGE = "Returned to Driver Mode"


def builder_set_tool(tool):
    global BUILDER_TOOL, BUILDER_PENDING_START, BUILDER_AUTOSAVE_MESSAGE
    global BUILDER_CITY_SNAPPED, BUILDER_BRIDGE_DRAFT
    rail_tools = ("track", "curve", "points")
    last = BUILDER_ITEMS[-1] if BUILDER_ITEMS else {}
    endpoints = (tuple(last.get("p0", ())), tuple(last.get("p1", ())))
    if tool not in rail_tools or BUILDER_TOOL not in rail_tools or BUILDER_PENDING_START not in endpoints:
        BUILDER_PENDING_START = None
    BUILDER_TOOL = tool
    BUILDER_CITY_SNAPPED = False
    BUILDER_BRIDGE_DRAFT = None
    if tool == "city_rail":
        BUILDER_AUTOSAVE_MESSAGE = "City: click a rail for a trackside city or open ground for a rectangle"
    elif tool == "bridge":
        BUILDER_AUTOSAVE_MESSAGE = "Bridge: click an existing span to edit, or draw two corners"
    else:
        BUILDER_AUTOSAVE_MESSAGE = f"Tool: {tool.upper()}"


def load_builder_layout():
    """Load user-created builder objects. Missing files simply mean an empty editor."""
    global BUILDER_ITEMS, BUILDER_AUTOSAVE_MESSAGE, BUILDER_ACTIVE_POINTS_ID, BUILDER_POINTS_LIST_FOCUS
    global BUILDER_BRIDGE_DRAFT, BUILDER_CITY_SNAPPED, BUILDER_PENDING_START
    if not BUILDER_LAYOUT_PATH.exists():
        BUILDER_AUTOSAVE_MESSAGE = "No saved layout found"
        return
    try:
        raw = json.loads(BUILDER_LAYOUT_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
            raise ValueError("layout must contain an items list")
        items = raw["items"]
        valid = []
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = item.get("type")
            if kind in ("track", "points"):
                style = item.get("style", "straight" if kind == "track" else "curve")
                if kind == "points" and style == "points":
                    style = "curve"
                p0, p1 = item.get("p0"), item.get("p1")
                if style not in ("straight", "curve") or (kind == "points" and style != "curve") or not (isinstance(p0, list) and isinstance(p1, list)):
                    continue
                if len(p0) != 2 or len(p1) != 2:
                    continue
                try:
                    vals = [float(v) for v in (*p0, *p1)]
                except (TypeError, ValueError):
                    continue
                if not all(math.isfinite(v) for v in vals):
                    continue
                if abs(vals[3] - vals[1]) < 2.0 and abs(vals[2] - vals[0]) < 0.4:
                    continue
                if kind == "points" and vals[3] < vals[1]:
                    vals = [vals[2], vals[3], vals[0], vals[1]]
                point_entry = {"type": kind, "style": style,
                               "p0": [vals[0], vals[1]], "p1": [vals[2], vals[3]]}
                if kind == "points":
                    point_entry["points_id"] = str(item.get("points_id", f"P{len(valid)+1:02d}"))
                    point_entry["route_selected"] = bool(item.get("route_selected", False))
                valid.append(point_entry)
            elif kind in ("signal", "station"):
                try:
                    x, m = float(item.get("x", 0.0)), float(item.get("chainage_m", 0.0))
                except (TypeError, ValueError):
                    continue
                if math.isfinite(x) and math.isfinite(m):
                    entry = {"type": kind, "x": x,
                             "chainage_m": max(0.0, min(GIZA_DIST_M, m))}
                    track_x = item.get("track_x")
                    side = item.get("side")
                    try:
                        if track_x is not None and math.isfinite(float(track_x)):
                            entry["track_x"] = float(track_x)
                    except (TypeError, ValueError):
                        pass
                    try:
                        if side is not None and math.isfinite(float(side)):
                            entry["side"] = float(side)
                    except (TypeError, ValueError):
                        pass
                    if item.get("signal_id"):
                        entry["signal_id"] = str(item["signal_id"])
                    if kind == "station":
                        entry["name"] = str(item.get("name") or f"Station {m:.0f}")[:32]
                    valid.append(entry)
            elif kind == "environment":
                zone = item.get("zone")
                p0, p1 = item.get("p0"), item.get("p1")
                if zone in ("road", "city", "grass", "bridge") and isinstance(p0, list) and isinstance(p1, list) and len(p0) == 2 and len(p1) == 2:
                    try:
                        vals = [float(v) for v in (*p0, *p1)]
                    except (TypeError, ValueError):
                        continue
                    if all(math.isfinite(v) for v in vals):
                        entry = {"type": "environment", "zone": zone,
                                 "p0": [min(vals[0], vals[2]), max(0.0, min(GIZA_DIST_M, min(vals[1], vals[3])))],
                                 "p1": [max(vals[0], vals[2]), max(0.0, min(GIZA_DIST_M, max(vals[1], vals[3])))]}
                        if zone == "city" and "alignment" in item:
                            try:
                                alignment = tuple((float(x), float(m)) for x, m in item["alignment"])
                            except (TypeError, ValueError):
                                continue
                            if (len(alignment) < 2 or any(not math.isfinite(x) or not 0 <= m <= GIZA_DIST_M
                                                         for x, m in alignment)
                                    or any(a[1] >= b[1] for a, b in zip(alignment, alignment[1:]))):
                                continue
                            entry["alignment"] = alignment
                            half = _trackside_city_half_width(alignment)
                            entry["half_width"] = half
                            xs, ms = zip(*alignment)
                            entry["p0"] = [min(xs) - half, ms[0]]
                            entry["p1"] = [max(xs) + half, ms[-1]]
                        if zone == "bridge":
                            try:
                                angle = float(item.get("angle_deg", 0.0))
                            except (TypeError, ValueError):
                                angle = 0.0
                            if math.isfinite(angle) and angle:
                                entry["angle_deg"] = (angle + 180.0) % 360.0 - 180.0
                            if entry["p1"][1] <= entry["p0"][1]:
                                continue
                        if item.get("zone_id"):
                            entry["zone_id"] = str(item["zone_id"])
                        valid.append(entry)
        BUILDER_ITEMS = valid
        BUILDER_POINTS_ROUTE_SELECTION.clear()
        yard_routes = raw.get("yard_routes") if isinstance(raw, dict) else None
        if isinstance(yard_routes, list) and yard_routes:
            selected_yards = {pid for pid in yard_routes if isinstance(pid, str)}
            for turnout in _station_siding_items():
                if turnout.get("points_id") in selected_yards:
                    BUILDER_POINTS_ROUTE_SELECTION[turnout["points_id"]] = True
        for entry in valid:
            if entry.get("type") == "points" and entry.get("route_selected"):
                BUILDER_POINTS_ROUTE_SELECTION[entry.get("points_id", "P?")] = True
        BUILDER_ACTIVE_POINTS_ID = next(iter(BUILDER_POINTS_ROUTE_SELECTION), None)
        BUILDER_POINTS_LIST_FOCUS = None
        BUILDER_BRIDGE_DRAFT = None
        BUILDER_PENDING_START = None
        BUILDER_CITY_SNAPPED = False
        BUILDER_UNDO_STACK.clear()
        BUILDER_AUTOSAVE_MESSAGE = f"Loaded {len(valid)} builder objects"
    except Exception as exc:
        BUILDER_AUTOSAVE_MESSAGE = f"Layout load failed: {exc}"
        print("Builder layout load warning:", exc)


def save_builder_layout(success_message=None):
    global BUILDER_AUTOSAVE_MESSAGE
    from tempfile import NamedTemporaryFile

    temp = None
    try:
        data = {"version": 3, "route": "RAMSES-BASHTIL-GIZA", "items": BUILDER_ITEMS}
        yards = [item["points_id"] for item in _station_siding_items()
                 if item.get("points_id") and BUILDER_POINTS_ROUTE_SELECTION.get(item["points_id"])]
        if yards:
            data["yard_routes"] = yards
        with NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".tmp",
                                dir=BUILDER_LAYOUT_PATH.parent, delete=False) as file:
            temp = BUILDER_LAYOUT_PATH.with_name(Path(file.name).name)
            json.dump(data, file, indent=2)
        temp.replace(BUILDER_LAYOUT_PATH)
        BUILDER_AUTOSAVE_MESSAGE = success_message or f"Saved {len(BUILDER_ITEMS)} objects"
    except Exception as exc:
        BUILDER_AUTOSAVE_MESSAGE = f"Save failed: {exc}"
        print("Builder layout save warning:", exc)
        if temp is not None:
            temp.unlink(missing_ok=True)


def _remember_builder_edit():
    from copy import deepcopy

    BUILDER_UNDO_STACK.append((deepcopy(BUILDER_ITEMS), BUILDER_POINTS_ROUTE_SELECTION.copy()))
    del BUILDER_UNDO_STACK[:-30]


def _undo_builder_edit():
    global BUILDER_AUTOSAVE_MESSAGE, BUILDER_BRIDGE_DRAFT, BUILDER_PENDING_START, BUILDER_CITY_SNAPPED
    global BUILDER_ACTIVE_POINTS_ID, BUILDER_POINTS_LIST_FOCUS
    if BUILDER_BRIDGE_DRAFT is not None:
        BUILDER_BRIDGE_DRAFT = None
        BUILDER_AUTOSAVE_MESSAGE = "Bridge edit cancelled"
        return
    if not BUILDER_UNDO_STACK:
        BUILDER_AUTOSAVE_MESSAGE = "Nothing to undo"
        return
    items, selection = BUILDER_UNDO_STACK.pop()
    BUILDER_ITEMS[:] = items
    BUILDER_POINTS_ROUTE_SELECTION.clear()
    BUILDER_POINTS_ROUTE_SELECTION.update(selection)
    BUILDER_ACTIVE_POINTS_ID = next((pid for pid, enabled in selection.items() if enabled), None)
    BUILDER_POINTS_LIST_FOCUS = None
    BUILDER_PENDING_START = None
    BUILDER_CITY_SNAPPED = False
    save_builder_layout("Undid last layout edit")


def _builder_view_scale(width, height):
    return max(1e-6, height / max(1.0, BUILDER_VIEW_HEIGHT_UNITS))


def _builder_x_pixels_per_unit(width, height):
    """Use the same world scale on both axes so editor geometry matches 3D track geometry."""
    return _builder_view_scale(width, height)


def _builder_camera_basis():
    if not BUILDER_3D_ENABLED:
        return 1.0, 0.0, 1.0
    yaw = math.radians(BUILDER_YAW)
    return math.cos(yaw), math.sin(yaw), math.sin(math.radians(BUILDER_PITCH))


def _builder_ground_delta(dx, dy, width, height):
    """Convert a framebuffer displacement into lateral units and metres."""
    ppu = _builder_view_scale(width, height)
    c, s, pitch_sin = _builder_camera_basis()
    right, back = dx / ppu, dy / (ppu * pitch_sin)
    return c * right + s * back, (s * right - c * back) * SCENE_METERS_PER_UNIT


def builder_screen_to_world(x, y, width, height):
    dx, dm = _builder_ground_delta(x - width * 0.5, y - height * 0.5, width, height)
    return BUILDER_CENTER_X + dx, max(0.0, min(GIZA_DIST_M, BUILDER_CENTER_CHAINAGE_M + dm))


def _builder_world_to_screen(x, chainage_m, width, height):
    ppu = _builder_view_scale(width, height)
    c, s, pitch_sin = _builder_camera_basis()
    dx = x - BUILDER_CENTER_X
    dz = (BUILDER_CENTER_CHAINAGE_M - chainage_m) / SCENE_METERS_PER_UNIT
    sx = width * 0.5 + (c * dx - s * dz) * ppu
    sy = height * 0.5 + (s * dx + c * dz) * pitch_sin * ppu
    return sx, sy


def _builder_snap_point(x, chainage_m):
    # Fine drafting grid; snap to the existing track centreline when close.
    x = round(x * 4.0) / 4.0
    chainage_m = round(chainage_m / 5.0) * 5.0
    known_tracks = (MAIN_UP_X, MAIN_DOWN_X, *LINE_X[2:])
    nearest = min(known_tracks, key=lambda value: abs(value - x))
    if abs(nearest - x) <= 0.85:
        x = nearest
    return float(x), max(0.0, min(GIZA_DIST_M, float(chainage_m)))


def _builder_snap_world(x, chainage_m, width, height, radius_px=None):
    """Snap a drawing point to built-in tracks, custom track centerlines, or endpoints.

    The snapping calculation is performed in screen space so the tolerance stays
    consistent at every zoom level. The returned world coordinate is exact.
    """
    global BUILDER_SNAP_TARGET, BUILDER_SNAP_LABEL
    physical_ppu = _builder_view_scale(width, height)
    radius = (max(1.5, min(BUILDER_SNAP_RADIUS_PX, physical_ppu * 2.4))
              if radius_px is None else float(radius_px))
    raw_sx, raw_sy = _builder_world_to_screen(x, chainage_m, width, height)
    best_d = radius
    best_world = None
    best_label = ""

    # Existing railway centerlines. Station yard tracks are only available in yard zones.
    offset = _mainline_offset(chainage_m)
    candidates = [MAIN_UP_X + offset, MAIN_DOWN_X + offset]
    if in_any_station_yard_zone(chainage_m):
        candidates.extend(LINE_X[2:])
    for tx in candidates:
        sx, sy = _builder_world_to_screen(tx, chainage_m, width, height)
        d = math.hypot(raw_sx - sx, raw_sy - sy)
        if d < best_d:
            best_d = d
            best_world = (float(tx), float(chainage_m))
            best_label = "BUILT-IN TRACK"

    endpoint_hit = _builder_track_endpoints_near(x, chainage_m, width, height, radius)
    if endpoint_hit is not None:
        BUILDER_SNAP_TARGET = endpoint_hit
        BUILDER_SNAP_LABEL = "TRACK ENDPOINT"
        return *endpoint_hit, True, BUILDER_SNAP_LABEL

    # Snap to the middle of an existing custom centerline, allowing a branch to join it.
    for item in (*BUILDER_ITEMS, *_station_siding_items()):
        if item.get("type") not in ("track", "points"):
            continue
        pts = _builder_track_points(item, 36)
        for a, b in zip(pts, pts[1:]):
            ax, ay = _builder_world_to_screen(a[0], a[1], width, height)
            bx, by = _builder_world_to_screen(b[0], b[1], width, height)
            dx, dy = bx - ax, by - ay
            denom = dx * dx + dy * dy
            t = 0.0 if denom <= 1e-9 else max(0.0, min(1.0,
                ((raw_sx - ax) * dx + (raw_sy - ay) * dy) / denom))
            qx, qy = ax + t * dx, ay + t * dy
            d = math.hypot(raw_sx - qx, raw_sy - qy)
            if d < best_d:
                # Interpolate in world coordinates using the same projection parameter.
                best_d = d
                joined_m = a[1] + (b[1] - a[1]) * t
                best_world = (_builder_curve_x_at_chainage(item, joined_m), joined_m)
                best_label = "CUSTOM TRACK"

    # Built-in directional turnouts are also valid connection targets.
    turnout_groups = [(XO_EXIT_STARTS_M[0], EXIT_TURNOUT_GEOMETRY)]
    for k in range(2):
        turnout_groups.append((XO_STARTS_M[k], ENTRY_TURNOUT_GEOMETRY))
        turnout_groups.append((XO_EXIT_STARTS_M[k + 1], EXIT_TURNOUT_GEOMETRY))
    for group_start, connections in turnout_groups:
        for a, b, offset in connections:
            start_m = group_start + offset
            end_m = start_m + XO_LENGTH_M
            if chainage_m < start_m - 80.0 or chainage_m > end_m + 80.0:
                continue
            turnout_pts = _builder_curve_between(LINE_X[a], start_m, LINE_X[b], end_m, 28)
            for pa, pb in zip(turnout_pts, turnout_pts[1:]):
                ax, ay = _builder_world_to_screen(pa[0], pa[1], width, height)
                bx, by = _builder_world_to_screen(pb[0], pb[1], width, height)
                dx, dy = bx - ax, by - ay
                denom = dx * dx + dy * dy
                t = 0.0 if denom <= 1e-9 else max(0.0, min(1.0,
                    ((raw_sx - ax) * dx + (raw_sy - ay) * dy) / denom))
                qx, qy = ax + t * dx, ay + t * dy
                d = math.hypot(raw_sx - qx, raw_sy - qy)
                if d < best_d:
                    best_d = d
                    best_world = (pa[0] + (pb[0] - pa[0]) * t,
                                  pa[1] + (pb[1] - pa[1]) * t)
                    best_label = "BUILT-IN POINTS"

    if best_world is not None:
        BUILDER_SNAP_TARGET = best_world
        BUILDER_SNAP_LABEL = best_label
        return best_world[0], best_world[1], True, best_label

    # Free drawing still uses a light drafting grid, with meter precision along route.
    sx = round(float(x) * 4.0) / 4.0
    sm = round(float(chainage_m))
    BUILDER_SNAP_TARGET = None
    BUILDER_SNAP_LABEL = "GRID"
    return sx, max(0.0, min(GIZA_DIST_M, float(sm))), False, "GRID"


def _builder_track_items():
    return [item for item in BUILDER_ITEMS if item.get("type") in ("track", "points")]


def _builder_track_endpoints_near(x, chainage_m, width, height, radius_px=24.0):
    """Return the closest existing custom track endpoint when inside the join radius."""
    sx, sy = _builder_world_to_screen(x, chainage_m, width, height)
    best, best_d = None, radius_px
    for item in _builder_track_items():
        for key in ("p0", "p1"):
            p = item[key]
            px, py = _builder_world_to_screen(float(p[0]), float(p[1]), width, height)
            d = math.hypot(sx - px, sy - py)
            if d < best_d:
                best, best_d = (float(p[0]), float(p[1])), d
    return best


@lru_cache(maxsize=512)
def _builder_track_points_cached(x0, m0, x1, m1, style, samples):
    """Cache immutable custom-track samples; rendering and route queries reuse them."""
    if style not in ("curve", "points"):
        return tuple((x0 + (x1 - x0) * i / samples,
                      m0 + (m1 - m0) * i / samples) for i in range(samples + 1))
    # The editor geometry and live train path use the same quintic turnout law:
    # zero lateral slope and zero curvature at both ends (C2 smooth connection).
    points = []
    for i in range(samples + 1):
        t = i / samples
        blend = t * t * t * (10.0 + t * (-15.0 + 6.0 * t))
        x = x0 + (x1 - x0) * blend
        m = m0 + (m1 - m0) * t
        points.append((x, m))
    return tuple(points)


def _builder_track_points(item, samples=None):
    samples = int(samples or BUILDER_SEGMENT_SAMPLES)
    p0, p1 = item["p0"], item["p1"]
    return _builder_track_points_cached(float(p0[0]), float(p0[1]),
                                        float(p1[0]), float(p1[1]),
                                        item.get("style", "straight"), samples)


def _builder_distance_to_segment(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    t = 0.0 if denom <= 1e-9 else max(0.0, min(1.0, ((px-ax)*dx + (py-ay)*dy) / denom))
    qx, qy = ax + t * dx, ay + t * dy
    return math.hypot(px - qx, py - qy)


def _builder_nearest_item_index(x, y, width, height):
    best_idx, best_d = None, 18.0
    for idx, item in enumerate(BUILDER_ITEMS):
        if item["type"] in ("track", "points"):
            pts = _builder_track_points(item, 24)
            for a, b in zip(pts, pts[1:]):
                ax, ay = _builder_world_to_screen(a[0], a[1], width, height)
                bx, by = _builder_world_to_screen(b[0], b[1], width, height)
                d = _builder_distance_to_segment(x, y, ax, ay, bx, by)
                if d < best_d:
                    best_idx, best_d = idx, d
        elif item.get("type") == "environment":
            if item.get("zone") == "bridge":
                wx, wm = builder_screen_to_world(x, y, width, height)
                if _bridge_item_at(wx, wm, margin=1.5) == idx:
                    best_idx, best_d = idx, 0.0
                continue
            p0, p1 = item["p0"], item["p1"]
            if item.get("alignment"):
                wx, wm = builder_screen_to_world(x, y, width, height)
                if p0[1] <= wm <= p1[1] and abs(wx - _city_rail_x(item["alignment"], wm)) <= _trackside_item_half_width(item):
                    best_idx, best_d = idx, 0.0
                continue
            corners = [(p0[0], p0[1]), (p1[0], p0[1]), (p1[0], p1[1]), (p0[0], p1[1])]
            sc = [_builder_world_to_screen(wx, wm, width, height) for wx, wm in corners]
            rect_left, rect_right = min(q[0] for q in sc), max(q[0] for q in sc)
            rect_top, rect_bottom = min(q[1] for q in sc), max(q[1] for q in sc)
            if rect_left <= x <= rect_right and rect_top <= y <= rect_bottom:
                best_idx, best_d = idx, 0.0
            else:
                d = min(math.hypot(x - sx, y - sy) for sx, sy in sc)
                if d < best_d:
                    best_idx, best_d = idx, d
        else:
            sx, sy = _builder_world_to_screen(item["x"], item["chainage_m"], width, height)
            d = math.hypot(x - sx, y - sy)
            if d < best_d:
                best_idx, best_d = idx, d
    return best_idx


def _builder_add_click(window, xpos, ypos):
    global BUILDER_STATION_DRAFT
    global BUILDER_PENDING_START, BUILDER_CURSOR, BUILDER_AUTOSAVE_MESSAGE
    global BUILDER_SNAP_TARGET, BUILDER_SNAP_LABEL
    global BUILDER_ACTIVE_POINTS_ID, BUILDER_POINTS_LIST_FOCUS
    global BUILDER_CITY_SNAPPED
    if BUILDER_STATION_DRAFT is not None:
        return
    ww, wh = glfw.get_window_size(window)
    fbw, fbh = glfw.get_framebuffer_size(window)
    if ww <= 0 or wh <= 0 or fbw <= 0 or fbh <= 0:
        return
    px = xpos * fbw / ww
    py = ypos * fbh / wh
    BUILDER_CURSOR = (px, py)
    if BUILDER_TOOL == "erase":
        idx = _builder_nearest_item_index(px, py, fbw, fbh)
        if idx is None:
            BUILDER_AUTOSAVE_MESSAGE = "Nothing selected - click close to an added item"
        else:
            _remember_builder_edit()
            removed = BUILDER_ITEMS.pop(idx)
            if removed.get("type") == "points":
                pid = removed.get("points_id")
                BUILDER_POINTS_ROUTE_SELECTION.pop(pid, None)
                if BUILDER_ACTIVE_POINTS_ID == pid:
                    BUILDER_ACTIVE_POINTS_ID = None
                if BUILDER_POINTS_LIST_FOCUS == pid:
                    BUILDER_POINTS_LIST_FOCUS = None
            BUILDER_AUTOSAVE_MESSAGE = f"Deleted {removed['type']}"
            save_builder_layout()
        return

    raw_x, raw_m = builder_screen_to_world(px, py, fbw, fbh)
    if BUILDER_TOOL == "bridge":
        if BUILDER_BRIDGE_DRAFT is not None:
            _move_bridge_draft(raw_x, raw_m)
            return
        if BUILDER_PENDING_START is None:
            hit = _bridge_item_at(raw_x, raw_m, margin=1.0)
            if hit is not None:
                _begin_bridge_edit(hit)
                return
    if BUILDER_TOOL in ("track", "curve", "points", "city_rail", "city") and _builder_view_scale(fbw, fbh) < 0.85:
        BUILDER_AUTOSAVE_MESSAGE = "ZOOM IN FOR TRUE-SCALE TRACK PLACEMENT  •  Ctrl + wheel"
        return
    x, m, snapped, snap_label = _builder_snap_world(raw_x, raw_m, fbw, fbh)

    if BUILDER_TOOL == "city_rail" and BUILDER_PENDING_START is None:
        BUILDER_CITY_SNAPPED = snapped
    if BUILDER_TOOL == "city_rail" and BUILDER_CITY_SNAPPED:
        if not snapped:
            BUILDER_AUTOSAVE_MESSAGE = "CITY: click on a rail where the cursor snaps"
        elif BUILDER_PENDING_START is None:
            BUILDER_PENDING_START = (x, m)
            BUILDER_AUTOSAVE_MESSAGE = "CITY: choose a second point at least 48 m along the rail"
        else:
            alignment = _city_rail_alignment(BUILDER_PENDING_START, (x, m))
            if not alignment:
                BUILDER_AUTOSAVE_MESSAGE = "CITY: choose two points at least 48 m apart on a connected rail"
                return
            xs = [point[0] for point in alignment]
            half_width = _trackside_city_half_width(alignment)
            _remember_builder_edit()
            BUILDER_ITEMS.append({"type": "environment", "zone": "city", "alignment": alignment,
                                  "half_width": half_width,
                                  "p0": [min(xs) - half_width, alignment[0][1]],
                                  "p1": [max(xs) + half_width, alignment[-1][1]]})
            BUILDER_PENDING_START = None
            save_builder_layout("Trackside city saved")
        return

    if BUILDER_TOOL in ("road", "city", "city_rail", "grass", "bridge"):
        # Environment is painted as a rectangular zone; free grid placement is
        # intentional so users can define roads/city blocks away from rail snap targets.
        x = round(raw_x * 2.0) / 2.0
        m = round(raw_m / 5.0) * 5.0
        if BUILDER_PENDING_START is None:
            BUILDER_PENDING_START = (x, m)
            BUILDER_AUTOSAVE_MESSAGE = f"{'CITY' if BUILDER_TOOL == 'city_rail' else BUILDER_TOOL.upper()} zone: choose opposite corner"
        else:
            x0, m0 = BUILDER_PENDING_START
            minimum_width = 4.8 if BUILDER_TOOL == "bridge" else 2.0
            if abs(x - x0) < minimum_width or abs(m - m0) < 12.0:
                BUILDER_AUTOSAVE_MESSAGE = "Zone too small - choose a wider area"
                return
            zones = sum(1 for it in BUILDER_ITEMS if it.get("type") == "environment") + 1
            zone = {"type": "environment", "zone": "city" if BUILDER_TOOL == "city_rail" else BUILDER_TOOL,
                    "p0": [min(x0, x), min(m0, m)],
                    "p1": [max(x0, x), max(m0, m)],
                    "zone_id": f"Z{zones:02d}"}
            _remember_builder_edit()
            BUILDER_ITEMS.append(zone)
            BUILDER_PENDING_START = None
            BUILDER_AUTOSAVE_MESSAGE = f"Added {BUILDER_TOOL.upper()} zone; track corridors have priority"
            if BUILDER_TOOL == "bridge":
                save_builder_layout(f"Bridge placed: {abs(m-m0):.0f} m span, {abs(x-x0):.1f} m wide")
            else:
                save_builder_layout()
        return

    if BUILDER_TOOL in ("track", "curve", "points"):
        if BUILDER_TOOL == "points" and not snapped:
            BUILDER_AUTOSAVE_MESSAGE = "POINTS: click directly on an existing track or turnout (snap marker must be cyan)"
            return
        if BUILDER_PENDING_START is None:
            BUILDER_PENDING_START = (x, m)
            if BUILDER_TOOL == "points":
                BUILDER_AUTOSAVE_MESSAGE = f"POINTS: first stock rail selected ({snap_label}); choose branch rail"
            else:
                BUILDER_AUTOSAVE_MESSAGE = f"Start set ({snap_label}) - choose endpoint; auto-snap active"
        else:
            x0, m0 = BUILDER_PENDING_START
            physical_length = math.hypot((x - x0), (m - m0))
            clicked_endpoint = (x, m)
            if physical_length < (35.0 if BUILDER_TOOL == "points" else 8.0):
                BUILDER_AUTOSAVE_MESSAGE = "Segment too short - choose a farther endpoint"
                return
            if abs(m - m0) < 1e-6:
                BUILDER_AUTOSAVE_MESSAGE = "Track needs different start and end chainages"
                return
            if BUILDER_TOOL == "points":
                if not snapped:
                    BUILDER_AUTOSAVE_MESSAGE = "POINTS endpoint must snap to another existing rail"
                    return
                # A points/turnout connector must laterally move between two rail centerlines
                # and have enough longitudinal length for a smooth switch lead.
                if abs(x - x0) < 0.45:
                    BUILDER_AUTOSAVE_MESSAGE = "POINTS needs two different track centerlines"
                    return
                if abs(m - m0) < 35.0:
                    BUILDER_AUTOSAVE_MESSAGE = "POINTS needs at least 35 m of lead length"
                    return
                existing_ids = {str(item.get("points_id", "")) for item in BUILDER_ITEMS
                                if item.get("type") == "points"}
                points_count = 1
                while f"P{points_count:02d}" in existing_ids:
                    points_count += 1
                # Store turnout direction in increasing route chainage so the
                # player train can traverse it in the normal UP direction.
                if m < m0:
                    x0, m0, x, m = x, m, x0, m0
                new_item = {"type": "points", "style": "curve",
                            "p0": [x0, m0], "p1": [x, m],
                            "points_id": f"P{points_count:02d}"}
                report = point_geometry_report(new_item)
                if not report["valid"]:
                    BUILDER_AUTOSAVE_MESSAGE = (
                        f"POINTS REJECTED: Rmin {report['min_radius_m']:.1f} m; "
                        f"{report['reason']}")
                    return
                _remember_builder_edit()
                BUILDER_ITEMS.append(new_item)
                BUILDER_AUTOSAVE_MESSAGE = (f"Added {new_item['points_id']} turnout "
                                            f"(Rmin {report['min_radius_m']:.0f} m)")
            else:
                # Use a gradual curve when the endpoint changes track; a straight segment
                # is kept only when the user explicitly selected the straight tool.
                style = "curve" if BUILDER_TOOL == "curve" else "straight"
                if style == "straight" and abs(x - x0) > 0.35 and abs(m - m0) > 2.0:
                    style = "curve"
                    BUILDER_AUTOSAVE_MESSAGE = "Auto curve used to avoid a sharp kink"
                item = {"type": "track", "style": style,
                        "p0": [x0, m0], "p1": [x, m]}
                _remember_builder_edit()
                BUILDER_ITEMS.append(item)
                BUILDER_AUTOSAVE_MESSAGE = f"Added {style} track; endpoints snapped to existing rails where close"
            BUILDER_PENDING_START = clicked_endpoint
            save_builder_layout(BUILDER_AUTOSAVE_MESSAGE)
    elif BUILDER_TOOL in ("signal", "station"):
        rail_centres = _builder_track_centres_at(m)
        nearest_track = min(rail_centres, key=lambda value: abs(value - x)) if rail_centres else x
        if BUILDER_TOOL == "station" and not snapped:
            BUILDER_AUTOSAVE_MESSAGE = "Click an existing rail to place a station"
            return
        side = 1.0
        if abs(nearest_track - x) <= 1.8:
            # Put the post/platform marker on the side with more clearance from
            # neighboring track centres, so it belongs to this branch only.
            clearance = {}
            for candidate_side in (-1.0, 1.0):
                post_x = nearest_track + candidate_side * (3.35 if BUILDER_TOOL == "signal" else 4.1)
                other = [abs(post_x - c) for c in rail_centres if abs(c - nearest_track) > 0.5]
                clearance[candidate_side] = min(other) if other else 99.0
            side = max(clearance, key=clearance.get)
            x = nearest_track + side * (3.35 if BUILDER_TOOL == "signal" else 4.1)
        if BUILDER_TOOL == "signal":
            existing_signal_ids = {str(it.get("signal_id", "")) for it in BUILDER_ITEMS
                                   if it.get("type") == "signal"}
            sig_n = 1
            while f"SIG{sig_n:02d}" in existing_signal_ids:
                sig_n += 1
            marker = {"type": "signal", "x": x, "chainage_m": m,
                      "track_x": nearest_track, "side": side,
                      "signal_id": f"SIG{sig_n:02d}"}
        else:
            BUILDER_STATION_DRAFT = {"type": "station", "x": x, "chainage_m": m,
                                     "track_x": nearest_track, "side": side, "name": ""}
            return
        _remember_builder_edit()
        BUILDER_ITEMS.append(marker)
        BUILDER_AUTOSAVE_MESSAGE = f"Added {BUILDER_TOOL} marker on track X={nearest_track:.2f}"
        save_builder_layout()


def builder_station_char_callback(window, codepoint):
    if BUILDER_MODE and BUILDER_STATION_DRAFT is not None:
        char = chr(codepoint)
        name = BUILDER_STATION_DRAFT["name"]
        if char.isprintable() and len(name) < 32:
            BUILDER_STATION_DRAFT["name"] = name + char


def finish_builder_station():
    global BUILDER_STATION_DRAFT
    station = BUILDER_STATION_DRAFT
    station["name"] = station["name"].strip() or f"Station {station['chainage_m']:.0f}"
    _remember_builder_edit()
    for index, item in enumerate(BUILDER_ITEMS):
        if (item["type"] == "station" and item.get("side", 1) == station["side"]
                and abs(item["chainage_m"] - station["chainage_m"]) < 5.0
                and abs(item["x"] - station["x"]) < 2.0):
            BUILDER_ITEMS[index] = station
            break
    else:
        BUILDER_ITEMS.append(station)
    BUILDER_STATION_DRAFT = None
    save_builder_layout(f"Added station {station['name']}")


def _builder_focus(chainage):
    global BUILDER_VIEW_HEIGHT_UNITS, BUILDER_CENTER_CHAINAGE_M, BUILDER_CENTER_X
    BUILDER_CENTER_CHAINAGE_M = max(0.0, min(GIZA_DIST_M, chainage))
    BUILDER_CENTER_X = line_offset_at(BUILDER_CENTER_CHAINAGE_M)
    BUILDER_VIEW_HEIGHT_UNITS = 180.0


def _builder_fit_route(width, height):
    global BUILDER_VIEW_HEIGHT_UNITS, BUILDER_CENTER_CHAINAGE_M, BUILDER_CENTER_X
    global BUILDER_VIEW_X_MIN, BUILDER_VIEW_X_MAX
    global BUILDER_YAW, BUILDER_PITCH
    BUILDER_YAW, BUILDER_PITCH = 0.0, 56.0
    BUILDER_CENTER_CHAINAGE_M = GIZA_DIST_M * 0.5
    x_values = [float(v) for v in LINE_X]
    # Include user-added rails/objects in the fit, so old saved layouts cannot
    # leave a long branch stranded outside the viewport.
    for item in BUILDER_ITEMS:
        if item.get("type") in ("track", "points"):
            for point in (item.get("p0"), item.get("p1")):
                if isinstance(point, (list, tuple)) and len(point) == 2:
                    try:
                        x_values.append(float(point[0]))
                    except (TypeError, ValueError):
                        pass
        elif item.get("type") in ("signal", "station"):
            try:
                x_values.append(float(item.get("x", 0.0)))
            except (TypeError, ValueError):
                pass
        elif item.get("type") == "environment":
            try:
                x_values.extend((float(item["p0"][0]), float(item["p1"][0])))
            except (TypeError, ValueError, KeyError, IndexError):
                pass
    BUILDER_VIEW_X_MIN = min(x_values) - 2.0
    BUILDER_VIEW_X_MAX = max(x_values) + 2.0
    BUILDER_CENTER_X = (BUILDER_VIEW_X_MIN + BUILDER_VIEW_X_MAX) * 0.5
    # Fit all 13 km with comfortable header/footer clearance.
    longitudinal = GIZA_DIST_M / SCENE_METERS_PER_UNIT
    lateral = (BUILDER_VIEW_X_MAX - BUILDER_VIEW_X_MIN) * height / width
    BUILDER_VIEW_HEIGHT_UNITS = max(180.0, longitudinal * _builder_camera_basis()[2] * 1.40,
                                    lateral * 1.25)


def _builder_curve_between(x0, m0, x1, m1, samples=40):
    item = {"type": "track", "style": "curve", "p0": [x0, m0], "p1": [x1, m1]}
    return _builder_track_points(item, samples)


def _builder_draw_track(points, width, height, color=(0.64, 0.68, 0.72), ties=True):
    """Draw ballast, evenly spaced sleepers and twin rails in plan view."""
    if len(points) < 2:
        return
    screen = [_builder_world_to_screen(x, m, width, height) for x, m in points]
    normals = []
    for i in range(len(screen)):
        a = screen[max(0, i - 1)]
        b = screen[min(len(screen) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1.0
        normals.append((-dy / length, dx / length))

    xppu = _builder_x_pixels_per_unit(width, height)
    # At close zoom this is the actual standard gauge (0.7175 m per rail).
    # A tiny pixel floor keeps the track legible in the full-route overview.
    rail_half_gauge = max(0.70, WHEEL_TRACK_X * xppu)
    sleeper_half_length = max(1.20, 1.625 * xppu)
    sleeper_spacing_m = TRACK_DRAW_PROFILE["sleeper_spacing"] * SCENE_METERS_PER_UNIT
    sleeper_spacing_px = max(2.0, sleeper_spacing_m * xppu)

    if ties:
        glColor3f(0.31, 0.25, 0.19)
        glLineWidth(2.0)
        glBegin(GL_LINES)
        accumulated = 0.0
        next_sleeper = 0.0
        for i in range(len(screen) - 1):
            a, b = screen[i], screen[i + 1]
            segment_length = math.hypot(b[0] - a[0], b[1] - a[1])
            if segment_length <= 1e-6:
                continue
            while next_sleeper <= accumulated + segment_length:
                t = max(0.0, min(1.0, (next_sleeper - accumulated) / segment_length))
                sx = a[0] + (b[0] - a[0]) * t
                sy = a[1] + (b[1] - a[1]) * t
                nx = normals[i][0] + (normals[i + 1][0] - normals[i][0]) * t
                ny = normals[i][1] + (normals[i + 1][1] - normals[i][1]) * t
                nlen = math.hypot(nx, ny) or 1.0
                nx, ny = nx / nlen, ny / nlen
                glVertex2f(sx - nx * sleeper_half_length, sy - ny * sleeper_half_length)
                glVertex2f(sx + nx * sleeper_half_length, sy + ny * sleeper_half_length)
                next_sleeper += sleeper_spacing_px
            accumulated += segment_length
        glEnd()

    # Dark underlay gives the rail a crisp edge against the grid.
    for side in (-1.0, 1.0):
        glColor3f(0.10, 0.15, 0.19)
        glLineWidth(4.0)
        glBegin(GL_LINE_STRIP)
        for (sx, sy), (nx, ny) in zip(screen, normals):
            glVertex2f(sx + nx * (rail_half_gauge + 1.0) * side,
                       sy + ny * (rail_half_gauge + 1.0) * side)
        glEnd()
        glColor3f(*color)
        glLineWidth(2.0)
        glBegin(GL_LINE_STRIP)
        for (sx, sy), (nx, ny) in zip(screen, normals):
            glVertex2f(sx + nx * rail_half_gauge * side,
                       sy + ny * rail_half_gauge * side)
        glEnd()


def _builder_draw_signal(x, m, width, height, color=(0.16, 0.88, 0.42)):
    sx, sy = _builder_world_to_screen(x, m, width, height)
    ppu = _builder_view_scale(width, height)
    r = max(3.0, min(8.0, ppu * 1.15))
    glColor3f(0.12, 0.14, 0.16)
    glLineWidth(max(1.0, r * 0.45))
    glBegin(GL_LINES)
    glVertex2f(sx, sy + r * 2.5); glVertex2f(sx, sy - r * 2.5)
    glEnd()
    glColor3f(*color)
    glBegin(GL_TRIANGLE_FAN)
    glVertex2f(sx, sy)
    for i in range(17):
        a = 2.0 * math.pi * i / 16.0
        glVertex2f(sx + math.cos(a)*r, sy + math.sin(a)*r)
    glEnd()


def _builder_draw_station(x, m, width, height, tint=(0.82, 0.75, 0.57)):
    sx, sy = _builder_world_to_screen(x, m, width, height)
    ppu = _builder_view_scale(width, height)
    half_w, half_h = max(8.0, ppu*3.0), max(4.0, ppu*7.0)
    glColor3f(*tint)
    glBegin(GL_QUADS)
    glVertex2f(sx-half_w, sy-half_h); glVertex2f(sx+half_w, sy-half_h)
    glVertex2f(sx+half_w, sy+half_h); glVertex2f(sx-half_w, sy+half_h)
    glEnd()
    glColor3f(0.18, 0.20, 0.22)
    glLineWidth(1.5)
    glBegin(GL_LINE_LOOP)
    glVertex2f(sx-half_w, sy-half_h); glVertex2f(sx+half_w, sy-half_h)
    glVertex2f(sx+half_w, sy+half_h); glVertex2f(sx-half_w, sy+half_h)
    glEnd()


def _builder_straight_points(x0, m0, x1, m1, spacing_m=70.0):
    count = max(2, int(math.ceil(abs(m1 - m0) / max(1.0, spacing_m))))
    return [(x0 + (x1 - x0) * i / count,
             m0 + (m1 - m0) * i / count) for i in range(count + 1)]


def draw_builder_map(width, height):
    """Polished full-route schematic for the existing Ramses-Bashtil-Giza railway."""
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    glDisable(GL_TEXTURE_2D)
    glDisable(GL_BLEND)
    shader_uniform("uLighting", 0)
    shader_uniform("uFog", 0)
    shader_uniform("uUseTexture", 0)

    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    glOrtho(0, width, height, 0, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()

    # Deep navy gradient background.
    glBegin(GL_QUADS)
    glColor3f(0.035, 0.055, 0.075); glVertex2f(0, 0); glVertex2f(width, 0)
    glColor3f(0.055, 0.075, 0.095); glVertex2f(width, height); glVertex2f(0, height)
    glEnd()

    ppu = _builder_view_scale(width, height)
    half_m = BUILDER_VIEW_HEIGHT_UNITS * SCENE_METERS_PER_UNIT * 0.5
    m_lo = max(0.0, BUILDER_CENTER_CHAINAGE_M - half_m - 100.0)
    m_hi = min(GIZA_DIST_M, BUILDER_CENTER_CHAINAGE_M + half_m + 100.0)
    x_half = width / (2.0 * _builder_x_pixels_per_unit(width, height))
    x_lo, x_hi = BUILDER_CENTER_X - x_half, BUILDER_CENTER_X + x_half

    # Minor drafting grid and stronger 1 km chainage guides.
    minor_m = 250.0 if BUILDER_VIEW_HEIGHT_UNITS > 700.0 else 50.0
    glLineWidth(1.0)
    glColor3f(0.105, 0.135, 0.155)
    glBegin(GL_LINES)
    m = math.floor(m_lo / minor_m) * minor_m
    while m <= m_hi:
        _, sy = _builder_world_to_screen(0.0, m, width, height)
        glVertex2f(0, sy); glVertex2f(width, sy)
        m += minor_m
    # Keep grid density readable at both the 13 km overview and local 1:1 editing zoom.
    x_step = max(2.0, 4.0 / max(ppu, 0.10))
    x = math.floor(x_lo / x_step) * x_step
    while x <= x_hi:
        sx, _ = _builder_world_to_screen(x, BUILDER_CENTER_CHAINAGE_M, width, height)
        glVertex2f(sx, 0); glVertex2f(sx, height)
        x += x_step
    glEnd()
    glColor3f(0.16, 0.21, 0.23)
    glLineWidth(1.3)
    glBegin(GL_LINES)
    m = math.ceil(m_lo / 1000.0) * 1000.0
    while m <= m_hi:
        _, sy = _builder_world_to_screen(0.0, m, width, height)
        glVertex2f(0, sy); glVertex2f(width, sy)
        m += 1000.0
    glEnd()

    # Station yard bands and bridge reference strips.
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    xppu = _builder_x_pixels_per_unit(width, height)
    corridor_half = min(width * 0.44,
                        ((BUILDER_VIEW_X_MAX - BUILDER_VIEW_X_MIN) * 0.5 - 1.0) * xppu)
    for station_m in STATION_POSITIONS_M:
        lo = max(0.0, station_m - STATION_YARD_RADIUS_M)
        hi = min(GIZA_DIST_M, station_m + STATION_YARD_RADIUS_M)
        if hi < m_lo or lo > m_hi:
            continue
        _, y_top = _builder_world_to_screen(0.0, hi, width, height)
        _, y_bottom = _builder_world_to_screen(0.0, lo, width, height)
        glColor4f(0.10, 0.31, 0.33, 0.18)
        glBegin(GL_QUADS)
        glVertex2f(width * 0.5 - corridor_half, y_top)
        glVertex2f(width * 0.5 + corridor_half, y_top)
        glVertex2f(width * 0.5 + corridor_half, y_bottom)
        glVertex2f(width * 0.5 - corridor_half, y_bottom)
        glEnd()
    for bridge_m in BRIDGE_POSITIONS_M:
        if m_lo <= bridge_m <= m_hi:
            _, sy = _builder_world_to_screen(0.0, bridge_m, width, height)
            bh = max(2.0, min(6.0, ppu * 2.0))
            glColor4f(0.20, 0.39, 0.48, 0.50)
            glBegin(GL_QUADS)
            glVertex2f(width * 0.5 - corridor_half, sy - bh)
            glVertex2f(width * 0.5 + corridor_half, sy - bh)
            glVertex2f(width * 0.5 + corridor_half, sy + bh)
            glVertex2f(width * 0.5 - corridor_half, sy + bh)
            glEnd()
    glDisable(GL_BLEND)

    # User-painted environment zones; translucent fills stay below rails and turnouts.
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    zone_colors = {"road": (0.33, 0.37, 0.41, 0.42),
                   "city": (0.66, 0.56, 0.42, 0.30),
                   "grass": (0.25, 0.56, 0.31, 0.32)}
    for item in BUILDER_ITEMS:
        if item.get("type") != "environment":
            continue
        p0, p1 = item["p0"], item["p1"]
        if p1[1] < m_lo or p0[1] > m_hi:
            continue
        if item.get("alignment"):
            _draw_city_plan_strip(item["alignment"], width, height, zone_colors["city"])
            continue
        if item.get("zone") == "bridge":
            glColor4f(.48, .72, .84, .45)
            glBegin(GL_QUADS)
            for wx, wm in _bridge_footprint(item):
                glVertex2f(*_builder_world_to_screen(wx, wm, width, height))
            glEnd()
            continue
        x0, y0 = _builder_world_to_screen(p0[0], p1[1], width, height)
        x1, y1 = _builder_world_to_screen(p1[0], p0[1], width, height)
        glColor4f(*zone_colors.get(item.get("zone"), (0.5, 0.5, 0.5, 0.25)))
        glBegin(GL_QUADS)
        glVertex2f(x0, y0); glVertex2f(x1, y0); glVertex2f(x1, y1); glVertex2f(x0, y1)
        glEnd()
        glColor3f(0.68, 0.78, 0.82)
        glLineWidth(1.2)
        glBegin(GL_LINE_LOOP)
        glVertex2f(x0, y0); glVertex2f(x1, y0); glVertex2f(x1, y1); glVertex2f(x0, y1)
        glEnd()

    glDisable(GL_BLEND)

    visible_lo, visible_hi = max(0.0, m_lo), min(GIZA_DIST_M, m_hi)
    main_color = (0.70, 0.78, 0.83)
    for x_track in (MAIN_UP_X, MAIN_DOWN_X):
        points = [(x + _mainline_offset(m), m) for x, m in
                  _builder_straight_points(x_track, visible_lo, x_track, visible_hi, 18.0)]
        _builder_draw_track(points, width, height, main_color, True)

    # Station sidings.
    for station_m in STATION_POSITIONS_M:
        yard_lo = max(0.0, station_m - STATION_YARD_RADIUS_M)
        yard_hi = min(GIZA_DIST_M, station_m + STATION_YARD_RADIUS_M)
        if yard_hi < m_lo or yard_lo > m_hi:
            continue
        for track_id in (2, 3, 4):
            tx = LINE_X[track_id]
            pts = _builder_straight_points(tx, max(yard_lo, m_lo), tx, min(yard_hi, m_hi), 55.0)
            _builder_draw_track(pts, width, height, (0.48, 0.60, 0.66), True)
        _builder_draw_station(0.0, station_m, width, height, (0.80, 0.68, 0.42))

    # Existing directional turnout geometry, using exactly the route's V9 data.
    turnout_groups = [(XO_EXIT_STARTS_M[0], EXIT_TURNOUT_GEOMETRY)]
    for k in range(2):
        turnout_groups.append((XO_STARTS_M[k], ENTRY_TURNOUT_GEOMETRY))
        turnout_groups.append((XO_EXIT_STARTS_M[k + 1], EXIT_TURNOUT_GEOMETRY))
    for group_start, connections in turnout_groups:
        for a, b, offset in connections:
            start_m = group_start + offset
            end_m = start_m + XO_LENGTH_M
            if end_m < m_lo or start_m > m_hi:
                continue
            _builder_draw_track(_builder_curve_between(LINE_X[a], start_m, LINE_X[b], end_m, 56),
                                width, height, (0.91, 0.70, 0.34), False)

    # Current signal aspects for the two directions.
    for sig_idx, sig_m in enumerate(SIGNAL_POSITIONS_M):
        if m_lo <= sig_m <= m_hi:
            aspect = signal_aspect(sig_idx)
            tint = {"red": (0.98, 0.25, 0.20), "yellow": (0.98, 0.76, 0.20),
                    "green": (0.20, 0.88, 0.48)}.get(aspect, (0.20, 0.88, 0.48))
            shift = _mainline_offset(sig_m)
            _builder_draw_signal(SIGNAL_X + shift, sig_m, width, height, tint)
            _builder_draw_signal(SIGNAL_DOWN_X + shift, sig_m, width, height, (0.22, 0.66, 0.98))

    # User-added objects.
    for item in BUILDER_ITEMS:
        if item["type"] in ("track", "points"):
            if item["type"] == "points":
                tint = (1.0, 0.62, 0.18)
                _builder_draw_track(_builder_track_points(item), width, height, tint, True)
                # Highlight the switch toe and give the turnout a clear ID marker.
                tx, ty = _builder_world_to_screen(item["p0"][0], item["p0"][1], width, height)
                glColor3f(1.0, 0.38, 0.12)
                glPointSize(11.0)
                glBegin(GL_POINTS); glVertex2f(tx, ty); glEnd()
            else:
                tint = (0.98, 0.78, 0.28) if item.get("style") == "curve" else (0.35, 0.92, 0.78)
                _builder_draw_track(_builder_track_points(item), width, height, tint, True)
        elif item["type"] == "signal":
            _builder_draw_signal(item["x"], item["chainage_m"], width, height, (0.98, 0.28, 0.22))
        elif item["type"] == "station":
            _builder_draw_station(item["x"], item["chainage_m"], width, height, (0.30, 0.76, 0.98))

    for track in _station_siding_items():
        _builder_draw_track(_builder_track_points(track), width, height, (0.6, 0.7, 0.76))

    # Train location markers.
    player_x, player_y = _builder_world_to_screen(line_offset_at(progress_m), progress_m, width, height)
    glColor3f(1.0, 0.31, 0.16)
    glPointSize(15.0)
    glBegin(GL_POINTS); glVertex2f(player_x, player_y); glEnd()
    for train in AI_FLEET:
        if train.get("active"):
            tx = track_offset_for_train(train, train["progress_m"])
            sx, sy = _builder_world_to_screen(tx, train["progress_m"], width, height)
            glColor3f(0.20, 0.72, 1.0)
            glPointSize(12.0)
            glBegin(GL_POINTS); glVertex2f(sx, sy); glEnd()

    # Live preview of the segment being placed.
    if BUILDER_PENDING_START is not None and BUILDER_TOOL in ("track", "curve", "points"):
        ex, ey = BUILDER_CURSOR
        raw_x, raw_m = builder_screen_to_world(ex, ey, width, height)
        end_x, end_m, end_snapped, snap_label = _builder_snap_world(raw_x, raw_m, width, height)
        end_sx, end_sy = _builder_world_to_screen(end_x, end_m, width, height)
        preview_style = "curve" if BUILDER_TOOL in ("curve", "points") else "straight"
        if preview_style == "curve":
            preview = {"type": "track", "style": "curve",
                       "p0": [BUILDER_PENDING_START[0], BUILDER_PENDING_START[1]],
                       "p1": [end_x, end_m]}
            _builder_draw_track(_builder_track_points(preview, 32), width, height,
                                (1.0, 0.67, 0.20) if BUILDER_TOOL == "points" else (0.20, 0.98, 0.80), False)
        else:
            sx, sy = _builder_world_to_screen(BUILDER_PENDING_START[0], BUILDER_PENDING_START[1], width, height)
            glColor3f(0.20, 0.98, 0.80)
            glLineWidth(2.2)
            glBegin(GL_LINES); glVertex2f(sx, sy); glVertex2f(end_sx, end_sy); glEnd()
        sx, sy = _builder_world_to_screen(BUILDER_PENDING_START[0], BUILDER_PENDING_START[1], width, height)
        glColor3f(0.20, 0.98, 0.80)
        glPointSize(10.0)
        glBegin(GL_POINTS); glVertex2f(sx, sy); glEnd()
        glColor3f(0.20, 0.98, 0.80) if end_snapped else glColor3f(0.98, 0.78, 0.28)
        glPointSize(13.0 if end_snapped else 8.0)
        glBegin(GL_POINTS); glVertex2f(end_sx, end_sy); glEnd()

    # Environment zone preview while selecting its opposite corner.
    if BUILDER_TOOL == "city_rail" and BUILDER_CITY_SNAPPED and BUILDER_PENDING_START is not None:
        raw_x, raw_m = builder_screen_to_world(*BUILDER_CURSOR, width, height)
        end_x, end_m, snapped, _ = _builder_snap_world(raw_x, raw_m, width, height)
        if snapped:
            interval = _city_rail_alignment(BUILDER_PENDING_START, (end_x, end_m), step=18.0)
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            _draw_city_plan_strip(interval, width, height, (0.91, 0.70, 0.34, 0.55))
            glDisable(GL_BLEND)
    zone_tool = "city" if BUILDER_TOOL == "city_rail" and not BUILDER_CITY_SNAPPED else BUILDER_TOOL
    if zone_tool in ("road", "city", "grass", "bridge") and BUILDER_PENDING_START is not None:
        raw_ex, raw_em = builder_screen_to_world(BUILDER_CURSOR[0], BUILDER_CURSOR[1], width, height)
        sx0, sy0 = _builder_world_to_screen(BUILDER_PENDING_START[0], BUILDER_PENDING_START[1], width, height)
        sx1, sy1 = _builder_world_to_screen(raw_ex, raw_em, width, height)
        tint = {"road": (0.68, 0.75, 0.82),
                "bridge": (0.48, 0.72, 0.84),
                "city": (0.92, 0.70, 0.46),
                "grass": (0.30, 0.82, 0.45)}[zone_tool]
        glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glColor4f(tint[0], tint[1], tint[2], 0.20)
        glBegin(GL_QUADS)
        glVertex2f(sx0, sy0); glVertex2f(sx1, sy0)
        glVertex2f(sx1, sy1); glVertex2f(sx0, sy1)
        glEnd()
        glColor3f(*tint); glLineWidth(2.0)
        glBegin(GL_LINE_LOOP)
        glVertex2f(sx0, sy0); glVertex2f(sx1, sy0)
        glVertex2f(sx1, sy1); glVertex2f(sx0, sy1)
        glEnd()
        glDisable(GL_BLEND)

    if BUILDER_BRIDGE_DRAFT is not None:
        glColor3f(.35, .95, 1.0)
        glLineWidth(2.0)
        glBegin(GL_LINE_LOOP)
        for wx, wm in _bridge_footprint(BUILDER_BRIDGE_DRAFT[1]):
            glVertex2f(*_builder_world_to_screen(wx, wm, width, height))
        glEnd()
    # Snap-assist cursor marker, visible even before the first click.
    raw_cx, raw_cm = builder_screen_to_world(BUILDER_CURSOR[0], BUILDER_CURSOR[1], width, height)
    snap_x, snap_m, is_snapped, snap_kind = _builder_snap_world(raw_cx, raw_cm, width, height)
    snap_sx, snap_sy = _builder_world_to_screen(snap_x, snap_m, width, height)
    glColor3f(0.20, 0.98, 0.80) if is_snapped else glColor3f(0.90, 0.74, 0.30)
    glPointSize(9.0 if is_snapped else 5.0)
    glBegin(GL_POINTS); glVertex2f(snap_sx, snap_sy); glEnd()

    glEnable(GL_DEPTH_TEST)
    glEnable(GL_LIGHTING)
    shader_uniform("uLighting", 1)
    shader_uniform("uFog", 1)


def _build_builder_hud_image(width, height):
    base = Image.new("RGBA", (1366, 768), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base, "RGBA")
    try:
        title = ImageFont.truetype("arialbd.ttf", 25)
        tool_font = ImageFont.truetype("arialbd.ttf", 16)
        body = ImageFont.truetype("arial.ttf", 14)
        small = ImageFont.truetype("arial.ttf", 12)
    except Exception:
        title = tool_font = body = small = ImageFont.load_default()

    draw.rounded_rectangle((20, 18, 610, 96), radius=16,
                           fill=(6, 15, 25, 232), outline=(50, 190, 177, 230), width=2)
    draw.rounded_rectangle((20, 18, 29, 96), radius=4, fill=(42, 215, 183, 255))
    draw.text((48, 29), "RAILWAY BUILDER", font=title, fill=(112, 240, 213, 255))
    view_label = "3D VIEW" if BUILDER_3D_ENABLED else "PLAN VIEW"
    draw.text((50, 64), f"{view_label}  /  RAMSES - BASHTIL - GIZA", font=small,
              fill=(190, 211, 220, 255))
    draw.rounded_rectangle((477, 39, 584, 75), radius=10,
                           fill=(21, 54, 61, 245), outline=(73, 190, 173, 190), width=1)
    draw.text((492, 49), "F6 DRIVER", font=small, fill=(143, 242, 218, 255))

    draw.rounded_rectangle((20, 112, 256, 600), radius=15,
                           fill=(7, 16, 26, 224), outline=(72, 105, 121, 215), width=2)
    draw.text((40, 128), "BUILD TOOLS", font=tool_font, fill=(226, 237, 243, 255))
    tools = (("1", "Straight track", "track"), ("2", "Smooth curve", "curve"),
             ("3", "Signal", "signal"), ("4", "Station", "station"),
             ("5", "Erase item", "erase"), ("6", "Points / turnout", "points"),
             ("7", "Road zone", "road"), ("8", "City", "city_rail"),
             ("9", "Grass / nature", "grass"), ("0", "Bridge span", "bridge"))
    y = 165
    for key, label, tool in tools:
        active = BUILDER_TOOL == tool or (tool == "city_rail" and BUILDER_TOOL == "city")
        draw.rounded_rectangle((34, y, 242, y + 36), radius=8,
                               fill=(20, 91, 83, 235) if active else (17, 30, 43, 220),
                               outline=(71, 224, 190, 235) if active else (55, 77, 91, 180), width=1)
        draw.rounded_rectangle((42, y + 5, 68, y + 31), radius=6,
                               fill=(43, 194, 164, 255) if active else (43, 62, 78, 255))
        draw.text((51, y + 9), key, font=small, fill=(255, 255, 255, 255))
        draw.text((80, y + 9), label, font=body,
                  fill=(235, 247, 245, 255) if active else (192, 207, 216, 255))
        y += 42

    draw.rounded_rectangle((1090, 18, 1346, 145), radius=15,
                           fill=(7, 16, 26, 224), outline=(72, 105, 121, 215), width=2)
    draw.text((1106, 32), "NETWORK OVERVIEW", font=tool_font, fill=(226, 237, 243, 255))
    draw.text((1106, 66), "ROUTE LENGTH", font=small, fill=(137, 163, 179, 255))
    draw.text((1106, 85), "13.0 km", font=title, fill=(255, 211, 120, 255))
    draw.text((1240, 66), "STATIONS", font=small, fill=(137, 163, 179, 255))
    draw.text((1240, 85), "03", font=title, fill=(112, 220, 244, 255))
    draw.text((1106, 119), f"CUSTOM OBJECTS  {len(BUILDER_ITEMS):02d}", font=small,
              fill=(168, 218, 209, 255))

    draw.rounded_rectangle((20, 680, 1346, 748), radius=13,
                           fill=(6, 14, 23, 232), outline=(65, 100, 116, 210), width=2)
    message = BUILDER_AUTOSAVE_MESSAGE
    if BUILDER_STATION_DRAFT is not None:
        message = f"Station name: {BUILDER_STATION_DRAFT['name']}  [Enter to save]"
    draw.text((42, 693), message[:72], font=body,
              fill=(117, 235, 197, 255))
    hint = ("Q/E rotate  ·  A align  ·  [ ] width  ·  - + span" if BUILDER_BRIDGE_DRAFT is not None
            else "8: click a rail or draw two city corners")
    draw.text((650, 693), hint,
              font=small, fill=(120, 211, 230, 255))
    footer = ("Click / arrows: move bridge | Enter: save | Esc: cancel | Wheel: pan | Ctrl+Wheel: zoom"
              if BUILDER_BRIDGE_DRAFT is not None else
              "LMB: place | RMB: cancel | Wheel/MMB: pan | Ctrl+Wheel: zoom | Shift+MMB: orbit | Tab: view | F: fit | H: train")
    draw.text((42, 719), footer,
              font=small, fill=(205, 218, 226, 255))
    draw.text((1060, 693), "CTRL+S  SAVE", font=small, fill=(255, 211, 120, 255))
    draw.text((1182, 693), "CTRL+O  LOAD", font=small, fill=(155, 217, 244, 255))
    draw.text((1060, 719), "CTRL+Z  UNDO", font=small, fill=(196, 204, 214, 255))
    draw.text((1182, 719), "F6  DRIVER", font=small, fill=(117, 235, 197, 255))

    # Uniform scaling preserves typography and panel proportions on ultrawide displays.
    scale = min(width / 1366.0, height / 768.0)
    size = (max(1, int(1366 * scale)), max(1, int(768 * scale)))
    scaled = base.resize(size, Image.Resampling.LANCZOS)
    output = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    output.alpha_composite(scaled, ((width - size[0]) // 2, (height - size[1]) // 2))
    return output


def draw_builder_hud(width, height):
    global BUILDER_HUD_TEXTURE, BUILDER_HUD_SIGNATURE
    draft_name = None if BUILDER_STATION_DRAFT is None else BUILDER_STATION_DRAFT["name"]
    signature = (width, height, BUILDER_TOOL, len(BUILDER_ITEMS), BUILDER_AUTOSAVE_MESSAGE,
                 draft_name, BUILDER_3D_ENABLED, BUILDER_BRIDGE_DRAFT is not None)
    if BUILDER_HUD_TEXTURE is None or signature != BUILDER_HUD_SIGNATURE:
        image = _build_builder_hud_image(width, height)
        if BUILDER_HUD_TEXTURE is not None:
            glDeleteTextures([BUILDER_HUD_TEXTURE])
        BUILDER_HUD_TEXTURE = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, BUILDER_HUD_TEXTURE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, image.width, image.height, 0,
                     GL_RGBA, GL_UNSIGNED_BYTE, image.tobytes())
        glBindTexture(GL_TEXTURE_2D, 0)
        BUILDER_HUD_SIGNATURE = signature

    glMatrixMode(GL_PROJECTION)
    glPushMatrix(); glLoadIdentity(); glOrtho(0, width, height, 0, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix(); glLoadIdentity()
    glDisable(GL_DEPTH_TEST); glDisable(GL_LIGHTING)
    glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    shader_uniform("uLighting", 0); shader_uniform("uFog", 0); shader_uniform("uUseTexture", 1)
    glEnable(GL_TEXTURE_2D); glBindTexture(GL_TEXTURE_2D, BUILDER_HUD_TEXTURE)
    glColor4f(1.0, 1.0, 1.0, 1.0)
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(width, 0)
    glTexCoord2f(1, 1); glVertex2f(width, height)
    glTexCoord2f(0, 1); glVertex2f(0, height)
    glEnd()
    glBindTexture(GL_TEXTURE_2D, 0); glDisable(GL_TEXTURE_2D); glDisable(GL_BLEND)
    shader_uniform("uUseTexture", 0); shader_uniform("uLighting", 1); shader_uniform("uFog", 1)
    glEnable(GL_LIGHTING); glEnable(GL_DEPTH_TEST)
    glPopMatrix(); glMatrixMode(GL_PROJECTION); glPopMatrix(); glMatrixMode(GL_MODELVIEW)


def _build_builder_map_labels(width, height):
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image, "RGBA")
    try:
        label_font = ImageFont.truetype("arialbd.ttf", max(12, int(min(width, height) * 0.018)))
        small_font = ImageFont.truetype("arial.ttf", max(10, int(min(width, height) * 0.013)))
    except Exception:
        label_font = small_font = ImageFont.load_default()

    preferred_x = width * 0.5 + 335
    for name, chainage, sub in (("RAMSES TERMINAL", RAMSES_DIST_M, "KM 0.0"),
                                ("BASHTIL JUNCTION", BASHTIL_DIST_M, "KM 5.9"),
                                ("GIZA TERMINUS", GIZA_DIST_M, "KM 13.0")):
        _, raw_y = _builder_world_to_screen(0.0, chainage, width, height)
        y = max(190, min(height - 165, int(raw_y)))
        right_edge, _ = _builder_world_to_screen(max(LINE_X), chainage, width, height)
        lead_x = right_edge + 14
        label_x = min(width - 235, max(preferred_x, lead_x + 24))
        draw.line((lead_x, raw_y, lead_x + 15, y, label_x, y),
                  fill=(90, 205, 190, 205), width=2)
        draw.rounded_rectangle((label_x, y - 25, label_x + 205, y + 25), radius=9,
                               fill=(7, 20, 31, 232), outline=(72, 176, 163, 225), width=1)
        draw.text((label_x + 11, y - 17), name, font=label_font, fill=(224, 244, 241, 255))
        draw.text((label_x + 12, y + 5), sub, font=small_font, fill=(255, 207, 124, 255))

    for number, chainage in enumerate(BRIDGE_POSITIONS_M, 1):
        _, sy = _builder_world_to_screen(0.0, chainage, width, height)
        if -25 <= sy <= height + 25:
            x = max(18, int(width * 0.055))
            y = max(10, min(height - 28, int(sy - 12)))
            draw.rounded_rectangle((x, y, x + 92, y + 23), radius=7,
                                   fill=(18, 50, 67, 224), outline=(65, 137, 164, 190), width=1)
            draw.text((x + 10, y + 4), f"BRIDGE {number}", font=small_font,
                      fill=(155, 218, 239, 255))
    for item in BUILDER_ITEMS:
        if item["type"] == "station":
            x, y = _builder_world_to_screen(item["x"], item["chainage_m"], width, height)
            if 0 <= x < width and 0 <= y < height:
                draw.text((x + 8, y - 10), item["name"], font=label_font,
                          fill=(209, 239, 255, 255), stroke_width=2, stroke_fill=(9, 17, 26, 255))

    # North arrow.
    ax, ay = width - 68, 190
    draw.rounded_rectangle((ax - 27, ay - 50, ax + 27, ay + 26), radius=12,
                           fill=(7, 16, 26, 218), outline=(72, 105, 121, 195), width=1)
    draw.text((ax - 7, ay - 42), "N", font=label_font, fill=(226, 237, 243, 255))
    draw.polygon([(ax, ay - 14), (ax - 9, ay + 6), (ax, ay + 1), (ax + 9, ay + 6)],
                 fill=(84, 226, 198, 255))

    # Accurate vertical scale bar (chainage axis).
    ppu = _builder_view_scale(width, height)
    choices = (50, 100, 200, 500, 1000, 2000, 5000)
    scale_m = min(choices, key=lambda value: abs((value / SCENE_METERS_PER_UNIT) * ppu - 82.0))
    scale_px = (scale_m / SCENE_METERS_PER_UNIT) * ppu
    bx, by = width - 200, height - 140
    draw.line((bx, by - scale_px, bx, by), fill=(222, 235, 241, 245), width=4)
    draw.line((bx - 5, by - scale_px, bx + 5, by - scale_px), fill=(222, 235, 241, 245), width=2)
    draw.line((bx - 5, by, bx + 5, by), fill=(222, 235, 241, 245), width=2)
    text = f"{scale_m / 1000:g} KM" if scale_m >= 1000 else f"{scale_m} M"
    draw.text((bx + 12, by - scale_px * 0.5 - 8), text, font=small_font,
              fill=(222, 235, 241, 245))
    return image


def draw_builder_map_labels(width, height):
    global BUILDER_MAP_LABEL_TEXTURE, BUILDER_MAP_LABEL_SIGNATURE
    signature = (width, height, round(BUILDER_CENTER_CHAINAGE_M / 100.0),
                 round(BUILDER_CENTER_X * 2.0), round(BUILDER_VIEW_HEIGHT_UNITS / 25.0),
                 tuple((item["x"], item["chainage_m"], item.get("name")) for item in BUILDER_ITEMS
                       if item["type"] == "station"))
    if BUILDER_MAP_LABEL_TEXTURE is None or signature != BUILDER_MAP_LABEL_SIGNATURE:
        image = _build_builder_map_labels(width, height)
        if BUILDER_MAP_LABEL_TEXTURE is not None:
            glDeleteTextures([BUILDER_MAP_LABEL_TEXTURE])
        BUILDER_MAP_LABEL_TEXTURE = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, BUILDER_MAP_LABEL_TEXTURE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0,
                     GL_RGBA, GL_UNSIGNED_BYTE, image.tobytes())
        glBindTexture(GL_TEXTURE_2D, 0)
        BUILDER_MAP_LABEL_SIGNATURE = signature

    glMatrixMode(GL_PROJECTION)
    glPushMatrix(); glLoadIdentity(); glOrtho(0, width, height, 0, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix(); glLoadIdentity()
    glDisable(GL_DEPTH_TEST); glDisable(GL_LIGHTING)
    glEnable(GL_BLEND); glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    shader_uniform("uLighting", 0); shader_uniform("uFog", 0); shader_uniform("uUseTexture", 1)
    glEnable(GL_TEXTURE_2D); glBindTexture(GL_TEXTURE_2D, BUILDER_MAP_LABEL_TEXTURE)
    glColor4f(1.0, 1.0, 1.0, 1.0)
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(width, 0)
    glTexCoord2f(1, 1); glVertex2f(width, height)
    glTexCoord2f(0, 1); glVertex2f(0, height)
    glEnd()
    glBindTexture(GL_TEXTURE_2D, 0); glDisable(GL_TEXTURE_2D); glDisable(GL_BLEND)
    shader_uniform("uUseTexture", 0); shader_uniform("uLighting", 1); shader_uniform("uFog", 1)
    glEnable(GL_LIGHTING); glEnable(GL_DEPTH_TEST)


def _builder_emit_rail_prism(points, normals, side):
    """Textured raised steel rail; uses the same metal material as built-in sidings."""
    rail_offset = WHEEL_TRACK_X * side
    rail_half = 0.075
    y_bottom, y_top = 0.235, 0.385
    glColor3f(0.92, 0.95, 0.98)
    glBegin(GL_QUADS)
    for i in range(len(points) - 1):
        (x0, z0), (nx0, nz0) = points[i], normals[i]
        (x1, z1), (nx1, nz1) = points[i + 1], normals[i + 1]
        c0 = (x0 + nx0 * rail_offset, z0 + nz0 * rail_offset)
        c1 = (x1 + nx1 * rail_offset, z1 + nz1 * rail_offset)
        l0 = (c0[0] - nx0 * rail_half, c0[1] - nz0 * rail_half)
        r0 = (c0[0] + nx0 * rail_half, c0[1] + nz0 * rail_half)
        l1 = (c1[0] - nx1 * rail_half, c1[1] - nz1 * rail_half)
        r1 = (c1[0] + nx1 * rail_half, c1[1] + nz1 * rail_half)
        u0, u1 = i / 8.0, (i + 1) / 8.0
        # Web faces
        glNormal3f(1.0, 0.0, 0.0)
        glTexCoord2f(u0, 0); glVertex3f(l0[0], y_bottom, l0[1])
        glTexCoord2f(u0, 1); glVertex3f(l0[0], y_top, l0[1])
        glTexCoord2f(u1, 1); glVertex3f(l1[0], y_top, l1[1])
        glTexCoord2f(u1, 0); glVertex3f(l1[0], y_bottom, l1[1])
        glTexCoord2f(u0, 0); glVertex3f(r0[0], y_bottom, r0[1])
        glTexCoord2f(u0, 1); glVertex3f(r0[0], y_top, r0[1])
        glTexCoord2f(u1, 1); glVertex3f(r1[0], y_top, r1[1])
        glTexCoord2f(u1, 0); glVertex3f(r1[0], y_bottom, r1[1])
        # Railhead
        glNormal3f(0.0, 1.0, 0.0)
        glTexCoord2f(u0, 0); glVertex3f(l0[0], y_top, l0[1])
        glTexCoord2f(u0, 1); glVertex3f(r0[0], y_top, r0[1])
        glTexCoord2f(u1, 1); glVertex3f(r1[0], y_top, r1[1])
        glTexCoord2f(u1, 0); glVertex3f(l1[0], y_top, l1[1])
    glEnd()


def _custom_builder_points_lists(item, bounds=None):
    """Compile a V9-style turnout with 8 m rail overlap at both stock-rail ends.

    The switch geometry uses the same quintic turnout blend as built-in points and
    player movement.  The overlap lets the custom rails meet the existing track
    instead of stopping a few centimetres short at either end.
    """
    p0, p1 = item["p0"], item["p1"]
    if float(p1[1]) < float(p0[1]):
        p0, p1 = p1, p0
    x0, m0 = float(p0[0]), float(p0[1])
    x1, m1 = float(p1[0]), float(p1[1])
    key = (item["type"], item.get("style"), x0, m0, x1, m1, bounds, item.get("join"))
    if key in CUSTOM_BUILDER_POINTS_LISTS:
        return CUSTOM_BUILDER_POINTS_LISTS[key]

    profile = TRACK_DRAW_PROFILE
    rail_gauge = float(profile["gauge_half_width"])
    ballast_half_width = float(profile["ballast_width"]) * 0.5
    sleeper_width = float(profile["sleeper_width"])
    web_width = float(profile["rail_web_width"])
    web_height = float(profile["rail_web_height"])
    head_width = float(profile["rail_head_width"])
    head_height = float(profile["rail_head_height"])
    sleeper_spacing_m = float(profile["sleeper_spacing"]) * SCENE_METERS_PER_UNIT
    sleeper_depth = float(profile["sleeper_depth"])
    overlap_m = 8.0 if item["type"] == "points" else 0.0
    start_m, end_m = bounds or (m0 - overlap_m, m1 + overlap_m)
    total_m = end_m - start_m
    straight = item.get("style") == "straight" and not item.get("join")
    samples = 1 if straight else max(2, math.ceil(total_m / 1.5))
    centres = []
    for i in range(samples + 1):
        chainage = start_m + total_m * i / samples
        x = _builder_curve_x_at_chainage(item, chainage)
        z = -(chainage - start_m) / SCENE_METERS_PER_UNIT
        centres.append((x, z))

    normals = []
    for i in range(samples + 1):
        a = centres[max(0, i - 1)]
        b = centres[min(samples, i + 1)]
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz) or 1.0
        normals.append((-dz / length, dx / length))

    def build_ballast():
        glColor3f(0.56, 0.52, 0.45)
        glBegin(GL_QUAD_STRIP)
        glNormal3f(0.0, 1.0, 0.0)
        for (x, z), (nx, nz) in zip(centres, normals):
            glVertex3f(x - nx * ballast_half_width, 0.105, z - nz * ballast_half_width)
            glVertex3f(x + nx * ballast_half_width, 0.105, z + nz * ballast_half_width)
        glEnd()

    def emit_rail(side, y, width, height, rgb):
        left = rail_gauge * side - width * 0.5
        right = rail_gauge * side + width * 0.5
        low, high = y - height * 0.5, y + height * 0.5
        glColor3f(*rgb)
        for a, ay, b, by, normal in ((left, high, right, high, 0),
                                      (left, low, left, high, -1),
                                      (right, high, right, low, 1)):
            glBegin(GL_QUAD_STRIP)
            for (x, z), (nx, nz) in zip(centres, normals):
                glNormal3f(nx * normal, 1.0 if normal == 0 else 0.0, nz * normal)
                glVertex3f(x + nx * a, ay, z + nz * a)
                glVertex3f(x + nx * b, by, z + nz * b)
            glEnd()

    def build_rails():
        for side in (-1.0, 1.0):
            emit_rail(side, 0.20, web_width, web_height, (0.43, 0.47, 0.51))
            emit_rail(side, 0.31, head_width, head_height, (0.86, 0.88, 0.90))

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

    lists = (compile_static(build_ballast), compile_static(build_rails), compile_static(build_sleepers))
    CUSTOM_BUILDER_POINTS_LISTS[key] = lists
    return lists


def _builder_draw_custom_turnout_3d(item, off):
    """Draw a custom turnout with the same ballast/rail/sleeper construction as V9 points."""
    p0, p1 = item["p0"], item["p1"]
    if float(p1[1]) < float(p0[1]):
        p0, p1 = p1, p0
    x0, m0 = float(p0[0]), float(p0[1])
    x1, m1 = float(p1[0]), float(p1[1])
    start_m = m0 - 8.0
    end_m = m1 + 8.0
    z_start = (progress_m - start_m) / SCENE_METERS_PER_UNIT - off
    z_end = (progress_m - end_m) / SCENE_METERS_PER_UNIT - off
    if max(z_start, z_end) < TRACK_Z_MIN - 10.0 or min(z_start, z_end) > TRACK_Z_MAX + 10.0:
        return
    lists = _custom_builder_points_lists(item)
    glPushMatrix()
    glTranslatef(0.0, 0.0, z_start)
    glDisable(GL_TEXTURE_2D); shader_uniform("uUseTexture", 0)
    for display_list in lists:
        glCallList(display_list)
    # Switch actuator at the actual toe, not at the overlap start.
    z_toe_local = -8.0 / SCENE_METERS_PER_UNIT
    direction = 1.0 if x1 >= x0 else -1.0
    box(x0 + direction * 2.15, 0.32, z_toe_local - 0.45, 0.62, 0.42, 0.88,
        (0.30, 0.34, 0.37), "metal")
    box(x0, 0.205, z_toe_local, 3.55, 0.12, 0.22, (0.53, 0.56, 0.58), "metal")
    glPopMatrix()


def _builder_draw_3d_track_item(item, off, bounds=None):
    """Draw custom rails; turnout items use the full V9 switch geometry."""
    if item.get("type") == "points":
        _builder_draw_custom_turnout_3d(item, off)
        return
    start, end = bounds or sorted((item["p0"][1], item["p1"][1]))
    if end <= start:
        return
    z = (progress_m - start) / SCENE_METERS_PER_UNIT - off
    if z < TRACK_Z_MIN - off or z - (end - start) / SCENE_METERS_PER_UNIT > TRACK_Z_MAX - off:
        return
    glPushMatrix()
    glTranslatef(0, 0, z)
    glDisable(GL_TEXTURE_2D)
    shader_uniform("uUseTexture", 0)
    for display_list in _custom_builder_points_lists(item, (start, end)):
        glCallList(display_list)
    glPopMatrix()


def _builder_environment_items():
    return [item for item in BUILDER_ITEMS if item.get("type") == "environment"
            and item.get("zone") != "bridge"]


def _builder_track_x_at_chainage(item, chainage_m):
    lo, hi = sorted((item["p0"][1], item["p1"][1]))
    if lo <= chainage_m <= hi:
        return _builder_curve_x_at_chainage(item, chainage_m)
    return None


def _custom_track_corridors(m0, m1, margin):
    """Exact lateral envelope of each monotonic track across a chainage interval."""
    for item in _builder_track_items():
        lo, hi = sorted((item["p0"][1], item["p1"][1]))
        lo, hi = max(lo, m0), min(hi, m1)
        if lo <= hi:
            a, b = sorted((_builder_curve_x_at_chainage(item, lo),
                           _builder_curve_x_at_chainage(item, hi)))
            yield a - margin, b + margin


def _builder_track_centres_at(chainage_m):
    """All track centre-lines that must win over environment geometry."""
    offset = _mainline_offset(chainage_m)
    centres = [MAIN_UP_X + offset, MAIN_DOWN_X + offset]
    if in_any_station_yard_zone(chainage_m):
        centres.extend(LINE_X[2:])
    for item in (*_builder_track_items(), *_station_siding_items()):
        cx = _builder_track_x_at_chainage(item, chainage_m)
        if cx is not None:
            centres.append(cx)
    return centres


def _builder_environment_zone_at(x, chainage_m):
    zone = None
    for item in _builder_environment_items():
        p0, p1 = item["p0"], item["p1"]
        if p0[0] <= x <= p1[0] and p0[1] <= chainage_m <= p1[1]:
            alignment = item.get("alignment")
            if not alignment or abs(x - _city_rail_x(alignment, chainage_m)) <= _trackside_item_half_width(item):
                zone = item.get("zone")
    return zone


def _builder_draw_environment_3d(off):
    """Paint user-defined road/city/grass areas. Unpainted ground remains grass.

    Roads use low asphalt at crossings and buildings stay clear of track corridors.
    """
    zones = _builder_environment_items()
    if not zones:
        return
    visible_m0 = max(0.0, progress_m - (TRACK_Z_MAX + off) * SCENE_METERS_PER_UNIT - 40.0)
    visible_m1 = min(GIZA_DIST_M, progress_m - (TRACK_Z_MIN + off) * SCENE_METERS_PER_UNIT + 40.0)
    for zi, item in enumerate(zones):
        p0, p1 = item["p0"], item["p1"]
        x0, x1 = p0[0], p1[0]
        m0, m1 = max(p0[1], visible_m0), min(p1[1], visible_m1)
        if m1 <= m0 or x1 <= x0:
            continue
        zone = item.get("zone", "grass")
        z_top = (progress_m - m0) / SCENE_METERS_PER_UNIT - off
        z_bottom = (progress_m - m1) / SCENE_METERS_PER_UNIT - off

        if zone == "grass":
            begin_textured(); glBindTexture(GL_TEXTURE_2D, _tex_id("grass" if "grass" in TEXTURES else "ground")); glColor3f(1,1,1)
            glBegin(GL_QUADS)
            _hquad(x0, x1, z_bottom, z_top, 0.025, m0/14.0, m1/14.0, x0/8.0, x1/8.0, "z")
            glEnd(); end_textured()
            continue

        if zone == "road":
            # Keep the roadway continuous and lift the crossing surface over the ties.
            begin_textured(); glBindTexture(GL_TEXTURE_2D, _tex_id("asphalt")); glColor3f(1,1,1)
            step_m = 12.0
            cursor = m0
            while cursor < m1:
                next_m = min(m1, cursor + step_m)
                mid_m = (cursor + next_m) * 0.5
                za = (progress_m - next_m) / SCENE_METERS_PER_UNIT - off
                zb = (progress_m - cursor) / SCENE_METERS_PER_UNIT - off
                if _builder_environment_zone_at((x0 + x1) * 0.5, mid_m) == "road":
                    glBegin(GL_QUADS)
                    _hquad(x0, x1, za, zb, 0.055, za / 8.0, zb / 8.0,
                           x0 / 8.0, x1 / 8.0, "z")
                    glEnd()
                    _draw_crossing_pavement(x0, x1, cursor, next_m, off, 0.055)
                # Dashed centre marking, omitted where a rail corridor crosses the road.
                lane_x = (x0 + x1) * 0.5
                if not any(abs(lane_x - cx) < 3.0 for cx in _builder_track_centres_at(mid_m)):
                    dash_m = cursor + 2.0
                    dash_z0 = (progress_m - min(next_m, dash_m + 4.0)) / SCENE_METERS_PER_UNIT - off
                    dash_z1 = (progress_m - dash_m) / SCENE_METERS_PER_UNIT - off
                    glDisable(GL_TEXTURE_2D)
                    glColor3f(0.88, 0.83, 0.67)
                    glBegin(GL_QUADS)
                    glVertex3f(lane_x - 0.055, 0.061, dash_z0)
                    glVertex3f(lane_x + 0.055, 0.061, dash_z0)
                    glVertex3f(lane_x + 0.055, 0.061, dash_z1)
                    glVertex3f(lane_x - 0.055, 0.061, dash_z1)
                    glEnd()
                    glEnable(GL_TEXTURE_2D)
                cursor = next_m
            end_textured()
            # Road kerbs follow the outside edges only; never across a rail gap.
            glColor3f(0.50, 0.51, 0.50)
            for ex in (x0, x1):
                glBegin(GL_QUADS)
                for za, zb in _road_edge_segments(ex, z_bottom, z_top, off):
                    glVertex3f(ex-0.12,0.07,za); glVertex3f(ex+0.12,0.07,za)
                    glVertex3f(ex+0.12,0.07,zb); glVertex3f(ex-0.12,0.07,zb)
                glEnd()
            continue

        if zone == "city":
            if item.get("alignment"):
                _draw_trackside_city(item, m0, m1, off)
                continue
            begin_textured(); glBindTexture(GL_TEXTURE_2D, _tex_id("concrete")); glColor3f(0.92,0.91,0.88)
            cell_m, cell_x = 18.0, 12.0
            cm = m0
            while cm < m1:
                nm = min(m1, cm + cell_m)
                cx0 = x0
                while cx0 < x1:
                    nx0 = min(x1, cx0 + cell_x)
                    if _builder_environment_zone_at((cx0 + nx0) * 0.5, (cm + nm) * 0.5) == "city":
                        za = (progress_m - nm) / SCENE_METERS_PER_UNIT - off
                        zb = (progress_m - cm) / SCENE_METERS_PER_UNIT - off
                        glBegin(GL_QUADS)
                        _hquad(cx0, nx0, za, zb, 0.035, cm/8.0, nm/8.0, cx0/8.0, nx0/8.0, "z")
                        glEnd()
                    cx0 = nx0
                cm = nm
            end_textured()
            # Repeatable block placement makes the city deterministic after reload.
            columns = max(1, round((x1 - x0) / 13.0))
            rows = max(1, round((p1[1] - p0[1]) / 40.0))
            cell_width, cell_depth_m = (x1 - x0) / columns, (p1[1] - p0[1]) / rows
            for column in range(columns):
                x = x0 + (column + .5) * cell_width
                for row in range(rows):
                    m = p0[1] + (row + .5) * cell_depth_m
                    if not m0 <= m <= m1:
                        continue
                    width = min(cell_width * .72, 5.0 + ((column * 3 + int(m // 10)) % 3))
                    depth = min(cell_depth_m / SCENE_METERS_PER_UNIT * .72,
                                6.0 + ((column + int(m // 20)) % 3) * 1.4)
                    if width < 2.0 or depth < 1.6:
                        continue
                    # Track has absolute priority: do not create a building within
                    # its right-of-way plus clearance margin.
                    half_width = (width + 0.25) * 0.5
                    half_depth_m = (depth + 0.25) * 0.5 * SCENE_METERS_PER_UNIT
                    if _city_block_fits(x, m, half_width, half_depth_m):
                        h = 3.2 + ((column * 5 + int(m // 13)) % 5) * 1.15
                        zc = (progress_m - m) / SCENE_METERS_PER_UNIT - off
                        wall = ((0.76,0.68,0.56),(0.70,0.72,0.72),(0.82,0.75,0.65))[(column + int(m//15)) % 3]
                        box(x, h*0.5, zc, width, h, depth, wall, "concrete")
                        tex_box(x, h + 0.10, zc, width+0.25, 0.20, depth+0.25,
                                (0.35,0.36,0.36), "roofpave", 3.0)
                        # A pair of dark glass window bands gives the blocks scale.
                        box(x, min(h-0.65, 2.0), zc-depth*0.5-0.012,
                            width*0.62, 0.52, 0.025, (0.20,0.32,0.40), "glass")


def draw_builder_layout_3d(editor=False):
    """Render user-built tracks, points and automatic bridge decks in Driver Mode."""
    if not BUILDER_ITEMS:
        return
    off = current_scenery_offset()
    shader_uniform("uLighting", 1)
    shader_uniform("uFog", int(not editor))
    glEnable(GL_TEXTURE_2D)
    _builder_draw_custom_rail_bridges_3d(off)
    active_tracks = {}
    for _, _, _, parts in _builder_route(1):
        for index, (start, end, part) in enumerate(parts):
            # Keep the stock rail visible beyond a turnout. Trim only overlaps
            # between consecutive lengths of ordinary rail.
            if index + 1 < len(parts) and parts[index + 1][2]["type"] == "points":
                end = max(part["p0"][1], part["p1"][1])
            key = (part["type"], part.get("style"), part["p0"], part["p1"])
            active_tracks[key] = (part, (start, end))
    for track in _station_siding_items():
        key = (track["type"], track.get("style"), track["p0"], track["p1"])
        part, bounds = active_tracks.get(key, (track, None))
        _builder_draw_3d_track_item(part, off, bounds)
        if track["type"] == "track":
            x, m = track["p1"]
            z = (progress_m - m) / SCENE_METERS_PER_UNIT - off
            if TRACK_Z_MIN - off <= z <= TRACK_Z_MAX - off:
                box(x, .52, z, 2.8, .70, .28, (.65, .31, .20), "metal")
    drawn_yards = set()
    for item in BUILDER_ITEMS:
        if item.get("type") in ("track", "points"):
            key = (item["type"], item.get("style"), tuple(item["p0"]), tuple(item["p1"]))
            part, bounds = active_tracks.get(key, (item, None))
            _builder_draw_3d_track_item(part, off, bounds)
        elif item.get("type") in ("signal", "station"):
            z_local = (progress_m - item["chainage_m"]) / SCENE_METERS_PER_UNIT - off
            if not TRACK_Z_MIN - off <= z_local <= TRACK_Z_MAX - off:
                continue
            x = item["x"]
            if item["type"] == "signal":
                glColor3f(0.18, 0.20, 0.22)
                glBegin(GL_LINES); glVertex3f(x, 0.2, z_local); glVertex3f(x, 4.0, z_local); glEnd()
                glColor3f(0.98, 0.24, 0.15)
                glPointSize(10.0); glBegin(GL_POINTS); glVertex3f(x, 4.0, z_local); glEnd()
            else:
                yard = _yard_for_station(item)
                if yard:
                    key = yard["m"], yard["x"]
                    if key in drawn_yards:
                        continue
                    drawn_yards.add(key)
                draw_builder_station_3d(item, z_local, yard)
    glBindTexture(GL_TEXTURE_2D, 0)
    glEnable(GL_TEXTURE_2D)
    shader_uniform("uLighting", 1)
    shader_uniform("uUseTexture", 0)


def draw_builder_station_3d(item, z, yard=None):
    name = item.get("name") or f"Station {item['chainage_m']:.0f}"
    key = ("builder", name)
    if key not in STATION_SIGN_TEXTURES:
        STATION_SIGN_TEXTURES[key] = _upload_world_texture(_make_platform_sign(name))
    if yard:
        _draw_custom_station_hall(item, yard, z)
        return
    chainage, rail_x = _builder_station_key(item)
    centre = chainage
    length = 46
    slope_fn = line_offset_at
    tracks = [(abs(x - rail_x), order, track) for order, track in enumerate(_builder_track_items())
              if (x := _builder_track_x_at_chainage(track, chainage)) is not None
              and abs(x - rail_x) < 1.25]
    if tracks:
        _, _, track = min(tracks)
        lo, hi = sorted((track["p0"][1], track["p1"][1]))
        length = min(length, max(2, int((hi - lo) / SCENE_METERS_PER_UNIT)))
        margin = length * SCENE_METERS_PER_UNIT * 0.5
        centre = _clamp(chainage, lo + margin, hi - margin)
        rail_x = _builder_curve_x_at_chainage(track, centre)
        slope_fn = lambda m: _builder_curve_x_at_chainage(track, m)
    glPushMatrix()
    glTranslatef(rail_x, 0.0, z + (chainage - centre) / SCENE_METERS_PER_UNIT)
    glRotatef(_track_heading_deg_at(centre, slope_fn), 0.0, 1.0, 0.0)
    if item.get("side", 1.0) < 0:
        glRotatef(180.0, 0.0, 1.0, 0.0)
    _station_side_geometry(0.0, key, length, side_sign=1)
    glPopMatrix()


