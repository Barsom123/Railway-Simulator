"""Data-driven track route evaluation and smooth UP/DOWN route geometry.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from functools import lru_cache
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def draw_station_hall(z, key):
    if key not in HALL_LISTS:
        HALL_LISTS[key] = compile_static(_hall_geometry)
    glPushMatrix()
    glTranslatef(0.0, 0.0, z)
    call_static(HALL_LISTS[key])
    glPopMatrix()


def _make_platform_sign(label):
    img = Image.new("RGB", (256, 64), (16, 48, 92))
    d = ImageDraw.Draw(img)
    d.rectangle((3, 3, 252, 60), outline=(240, 200, 60), width=3)
    try:
        f = ImageFont.truetype("arialbd.ttf", 30)
    except Exception:
        f = ImageFont.load_default()
    d.text((128, 32), label, font=f, fill=(255, 255, 255), anchor="mm")
    return img


def _line_path(a, b):
    ia, ib = LINE_ORDER.index(a), LINE_ORDER.index(b)
    step = 1 if ib >= ia else -1
    return [LINE_ORDER[i] for i in range(ia, ib + step, step)]


def _steps(a, b, offset_map=XO_PAIR_OFFSETS):
    """Return adjacent track pairs in travel order using the selected throat layout."""
    steps, last = [], -1.0
    path = _line_path(a, b)
    for x, y in zip(path, path[1:]):
        pair = tuple(sorted((x, y)))
        off = offset_map.get(pair)
        if off is None or off <= last:
            return None
        last = off
        steps.append((off, x, y))
    return steps


def _effective_routes():
    # Each station throat starts from the main line because the previous
    # station's exit throat has already merged the train back onto line 0.
    eff = []
    for target in XO_ROUTES:
        eff.append(target if _steps(0, target) is not None else 0)
    return eff


def _transitions():
    """Selected train path cached by the active points setting."""
    global _TRANSITIONS_CACHE_ROUTES, _TRANSITIONS_CACHE
    route_signature = tuple(XO_ROUTES)
    if route_signature == _TRANSITIONS_CACHE_ROUTES:
        return _TRANSITIONS_CACHE

    out = []
    stations = (BASHTIL_DIST_M, GIZA_DIST_M)
    eff = _effective_routes()
    for k, station_m in enumerate(stations):
        target = eff[k]
        for _off, x, y in (_steps(0, target) or []):
            pair = tuple(sorted((x, y)))
            a = XO_STARTS_M[k] + XO_PAIR_OFFSETS[pair]
            out.append((a, a + XO_LENGTH_M, LINE_X[x], LINE_X[y]))
        for _off, x, y in (_steps(target, 0, EXIT_PAIR_OFFSETS) or []):
            pair = tuple(sorted((x, y)))
            a = XO_EXIT_STARTS_M[k + 1] + EXIT_PAIR_OFFSETS[pair]
            out.append((a, a + XO_LENGTH_M, LINE_X[x], LINE_X[y]))

    _TRANSITIONS_CACHE = tuple(sorted(out, key=lambda item: item[0]))
    _TRANSITIONS_CACHE_ROUTES = route_signature
    return _TRANSITIONS_CACHE


def _turnout_blend(t):
    """Quintic easing: zero lateral slope and curvature at both turnout ends."""
    t = _clamp(t, 0.0, 1.0)
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def _mainline_offset(p):
    for start, middle, end, shift in MAINLINE_BENDS:
        if start <= p <= end:
            t = ((p - start) / (middle - start) if p <= middle
                 else (end - p) / (end - middle))
            return shift * _turnout_blend(t)
    return 0.0


def _base_line_offset_at(p):
    """Original V9 player route before user-created builder turnouts are applied."""
    x = MAIN_UP_X
    for s, e, xa, xb in _transitions():
        if p >= e:
            x = xb
        elif p >= s:
            return xa + (xb - xa) * _turnout_blend((p - s) / (e - s))
        else:
            break
    if not in_any_station_yard_zone(p):
        nearest_main = MAIN_UP_X if abs(x - MAIN_UP_X) <= abs(x - MAIN_DOWN_X) else MAIN_DOWN_X
        x = nearest_main
    return x + _mainline_offset(p)




def point_geometry_report(item):
    """Return geometric admissibility for a custom turnout in physical metres.

    The curve is the same quintic used by the route evaluator. A switch is
    routeable only when both ends connect to a known/custom track and its minimum
    radius meets the mainline or station-yard design floor.
    """
    if "yard_radius" in item:
        return {"valid": True, "min_radius_m": item["yard_radius"],
                "required_radius_m": POINTS_MIN_RADIUS_MAINLINE_M, "start_connected": True,
                "end_connected": True, "reason": "station siding turnout"}
    p0, p1 = item.get("p0", ()), item.get("p1", ())
    if len(p0) != 2 or len(p1) != 2:
        return {"valid": False, "min_radius_m": 0.0,
                "required_radius_m": POINTS_MIN_RADIUS_MAINLINE_M,
                "start_connected": False, "end_connected": False,
                "reason": "invalid endpoints"}
    x0, m0 = float(p0[0]), float(p0[1])
    x1, m1 = float(p1[0]), float(p1[1])
    if m1 < m0:
        x0, m0, x1, m1 = x1, m1, x0, m0
    builder_tracks = BUILDER_ITEMS
    if any(track["type"] == "station" for track in BUILDER_ITEMS):
        builder_tracks = (*builder_tracks, *_station_siding_items())
    track_signature = tuple(
        (tuple(float(v) for v in track.get("p0", ())),
         tuple(float(v) for v in track.get("p1", ())), track.get("style"), track.get("points_id"))
        for track in builder_tracks if track.get("type") in ("track", "points")
        and len(track.get("p0", ())) == 2 and len(track.get("p1", ())) == 2)
    signature = (x0, m0, x1, m1, item.get("points_id"), tuple(XO_ROUTES), track_signature)
    cached = POINTS_VALIDATION_CACHE.get(signature)
    if cached is not None:
        return cached

    length = m1 - m0
    lateral = x1 - x0  # lateral X coordinates are already metres
    if length <= 1e-6:
        result = {"valid": False, "min_radius_m": 0.0,
                  "required_radius_m": POINTS_MIN_RADIUS_MAINLINE_M,
                  "start_connected": False, "end_connected": False,
                  "reason": "zero longitudinal length"}
        POINTS_VALIDATION_CACHE[signature] = result
        return result

    max_curvature = 0.0
    for i in range(1, 400):
        t = i / 400.0
        d1 = 30.0 * t * t - 60.0 * t ** 3 + 30.0 * t ** 4
        d2 = 60.0 * t - 180.0 * t * t + 120.0 * t ** 3
        slope = lateral * d1 / length
        second = lateral * d2 / (length * length)
        curvature = abs(second) / max(1e-12, (1.0 + slope * slope) ** 1.5)
        max_curvature = max(max_curvature, curvature)
    min_radius = float("inf") if max_curvature <= 1e-12 else 1.0 / max_curvature
    midpoint = 0.5 * (m0 + m1)
    required = (POINTS_MIN_RADIUS_YARD_M if in_any_station_yard_zone(midpoint)
                else POINTS_MIN_RADIUS_MAINLINE_M)

    def endpoint_connected(x, chainage):
        tol = POINTS_CONNECTION_TOLERANCE_M
        candidate_x = [MAIN_UP_X + _mainline_offset(chainage),
                       MAIN_DOWN_X + _mainline_offset(chainage)]
        if in_any_station_yard_zone(chainage):
            candidate_x.extend(LINE_X[2:])
        candidate_x.extend((_base_line_offset_at(chainage), _base_opposing_line_offset_at(chainage)))
        if any(abs(float(x) - track_x) <= tol for track_x in candidate_x):
            return True
        for track in builder_tracks:
            if track.get("type") == "points" and track.get("points_id") != item.get("points_id"):
                if any(math.hypot(x - px, chainage - pm) <= tol
                       for px, pm in (track["p0"], track["p1"])):
                    return True
            if track is item or track.get("type") != "track":
                continue
            p_start, p_end = track.get("p0"), track.get("p1")
            if not (isinstance(p_start, (list, tuple)) and isinstance(p_end, (list, tuple))
                    and len(p_start) == 2 and len(p_end) == 2):
                continue
            tm0, tm1 = float(p_start[1]), float(p_end[1])
            lo, hi = sorted((tm0, tm1))
            if hi - lo <= 1e-6 or chainage < lo - 1.0 or chainage > hi + 1.0:
                continue
            track_x = _builder_curve_x_at_chainage(track, chainage)
            if track_x is not None and abs(float(x) - float(track_x)) <= tol:
                return True
        return False

    start_connected = endpoint_connected(x0, m0)
    end_connected = endpoint_connected(x1, m1)
    reasons = []
    if min_radius < required:
        reasons.append(f"radius {min_radius:.1f} m < {required:.0f} m")
    if not start_connected:
        reasons.append("entry is not connected to a track")
    if not end_connected:
        reasons.append("exit is not connected to a track")
    result = {
        "valid": not reasons,
        "min_radius_m": min_radius,
        "required_radius_m": required,
        "start_connected": start_connected,
        "end_connected": end_connected,
        "reason": ", ".join(reasons) if reasons else "geometry connected and admissible",
    }
    POINTS_VALIDATION_CACHE[signature] = result
    return result


def _builder_curve_x_at_chainage(item, chainage_m):
    """Evaluate a stored custom curve at a route chainage (curves are monotonic in m)."""
    join = item.get("join")
    if join is not None:
        start, end, x_start, x_end, slope_start, slope_end = join
        t = (chainage_m - start) / (end - start)
        if t <= 0.0:
            return x_start
        if t < 1.0:
            u = 1.0 - t
            return (u * u * ((1.0 + 2.0 * t) * x_start + t * (end - start) * slope_start)
                    + t * t * ((3.0 - 2.0 * t) * x_end - u * (end - start) * slope_end))
    (x0, m0), (x1, m1) = item["p0"], item["p1"]
    if abs(m1 - m0) < 1e-8:
        return x0
    t = _clamp((chainage_m - m0) / (m1 - m0), 0.0, 1.0)
    if item.get("style") == "curve" or item.get("type") == "points":
        blend = _turnout_blend(t)
        return x0 + (x1 - x0) * blend
    return x0 + (x1 - x0) * t


def _builder_join_parts(parts, direction):
    """Blend the entry of each connected rail into the previous rail's tangent."""
    joined = [parts[0]]
    for _, end_q, item in parts[1:]:
        _, start_q, previous = joined[-1]
        start = direction * start_q
        end = direction * (start_q + min(12.0, (end_q - start_q) / 2.0))
        delta = direction * 0.01
        x_start = _builder_curve_x_at_chainage(previous, start)
        x_end = _builder_curve_x_at_chainage(item, end)
        slope_start = (x_start - _builder_curve_x_at_chainage(previous, start - delta)) / delta
        slope_end = (_builder_curve_x_at_chainage(item, end + delta) -
                     _builder_curve_x_at_chainage(item, end - delta)) / (2.0 * delta)
        joined.append((start_q, end_q, dict(item, join=(start, end, x_start, x_end,
                                                       slope_start, slope_end))))
    return tuple(joined)


def _base_opposing_line_offset_at(p):
    """Built-in west-side route profile for trains travelling in the DOWN direction."""
    x = MAIN_DOWN_X
    for a, b, xa, xb in _opposing_transitions():
        if p >= b:
            x = xb
        elif p >= a:
            return xa + (xb - xa) * _turnout_blend((p - a) / (b - a))
        else:
            break
    return (x if in_any_station_yard_zone(p) else MAIN_DOWN_X) + _mainline_offset(p)


def _builder_route(direction, route_points_ids=None):
    """Return the connected branch sections in order of travel."""
    if route_points_ids is None:
        route_points_ids = [pid for pid, enabled in BUILDER_POINTS_ROUTE_SELECTION.items() if enabled]
    elif isinstance(route_points_ids, str):
        route_points_ids = (route_points_ids,)
    selected = frozenset(map(str, route_points_ids))
    geometry = tuple(
        (item["type"], item.get("points_id"), item.get("style"), tuple(item["p0"]), tuple(item["p1"]))
        for item in BUILDER_ITEMS
        if item.get("type") in ("track", "points"))
    if any(pid.startswith("Y") for pid in selected):
        geometry += _station_siding_route_geometry(selected)
    return _build_builder_route(direction, tuple(XO_ROUTES), geometry, selected)


@lru_cache(maxsize=32)
def _build_builder_route(direction, built_in_routes, geometry, selected):
    """Trace selected turnouts and the drawn track that is reachable from them."""
    # built_in_routes is part of the cache key for the base alignment below.
    base_fn = _base_line_offset_at if direction > 0 else _base_opposing_line_offset_at
    lateral_tol = POINTS_CONNECTION_TOLERANCE_M
    join_tol = BUILDER_CHAINAGE_JOIN_TOLERANCE_M
    points, tracks = [], []
    for kind, pid, style, p0, p1 in geometry:
        start_q, end_q = sorted((direction * p0[1], direction * p1[1]))
        if end_q - start_q <= 1e-6:
            continue
        item = {"type": kind.removeprefix("yard_"), "points_id": pid, "style": style, "p0": p0, "p1": p1}
        if kind in ("track", "yard_track"):
            tracks.append((start_q, end_q, item))
            # A drawn line can leave the stock rail directly. A separately
            # placed turnout still controls its own branch entrance.
            entry_m = direction * start_q
            if (kind == "track" and abs(_builder_curve_x_at_chainage(item, entry_m) - base_fn(entry_m)) < 0.05
                    and abs(_builder_curve_x_at_chainage(item, direction * end_q)
                            - base_fn(direction * end_q)) > lateral_tol):
                entry = dict(item, points_id=f"TRACK-{len(tracks)}")
                points.append((start_q, end_q, entry))
        elif pid in selected and (kind == "yard_points" or point_geometry_report(item)["valid"]):
            points.append((start_q, end_q, item))
    points.sort(key=lambda span: span[0])
    # The visible station sidings are also valid continuations of an F6 rail.
    for station_m in STATION_POSITIONS_M:
        lo = station_m - STATION_YARD_RADIUS_M
        hi = station_m + STATION_YARD_RADIUS_M
        for x in LINE_X[2:]:
            siding = {"type": "track", "style": "straight", "p0": (x, lo), "p1": (x, hi)}
            a, b = sorted((direction * lo, direction * hi))
            tracks.append((a, b, siding))

    branches = []
    resume_q = -float("inf")
    for index, (start_q, end_q, item) in enumerate(points):
        if start_q < resume_q:
            continue
        start_m = direction * start_q
        if abs(_builder_curve_x_at_chainage(item, start_m) - base_fn(start_m)) > lateral_tol:
            continue
        parts = []
        entry_q = start_q
        while True:
            # A selected turnout may leave from the interior of a drawn segment.
            next_point = next((
                (a, b, other) for a, b, other in points[index + 1:]
                if entry_q + 1e-6 < a <= end_q + join_tol
                and abs(_builder_curve_x_at_chainage(item, direction * a) -
                        _builder_curve_x_at_chainage(other, direction * a)) <= lateral_tol
            ), None)
            if next_point is not None:
                switch_q, next_end_q, other = next_point
                parts.append((entry_q, min(switch_q, end_q), item))
                entry_q, end_q, item = switch_q, next_end_q, other
                continue
            parts.append((entry_q, end_q, item))
            end_m = direction * end_q
            end_x = _builder_curve_x_at_chainage(item, end_m)
            if abs(end_x - base_fn(end_m)) <= lateral_tol:
                terminal = False
                break
            continuations = [
                (abs(_builder_curve_x_at_chainage(other, end_m) - end_x),
                 max(0.0, a - end_q), -b, order, a, other)
                for order, (a, b, other) in enumerate(tracks)
                if a <= end_q + join_tol and b > end_q + 1e-6
            ]
            connection = min(continuations, default=None)
            if connection is None or connection[0] > lateral_tol:
                terminal = True
                break
            _, _, next_end, _, next_start, next_item = connection
            if entry_q < next_start < end_q:
                join_m = direction * next_start
                if abs(_builder_curve_x_at_chainage(item, join_m) -
                       _builder_curve_x_at_chainage(next_item, join_m)) < 0.05:
                    parts[-1] = (entry_q, next_start, item)
                    end_q = next_start
            item = next_item
            entry_q, end_q = max(end_q, next_start), -next_end
        branches.append((start_q, end_q, terminal, _builder_join_parts(parts, direction)))
        if terminal:
            break
        resume_q = end_q
    return tuple(branches)


def _builder_route_context(position_m, direction=1, route_points_ids=None):
    """Return the branch and its last traversed turnout at this position."""
    q = direction * position_m
    for branch in _builder_route(direction, route_points_ids):
        start_q, end_q, terminal, parts = branch
        if start_q <= q and (q < end_q or terminal):
            route_id = parts[0][2]["points_id"]
            for entry_q, _, item in parts:
                if entry_q > q:
                    break
                route_id = item.get("points_id") or route_id
            return branch, route_id
    return None, None


def branch_end_at(direction=1, route_points_ids=None):
    """Return the physical endpoint of the selected route, if it dead-ends."""
    branches = _builder_route(direction, route_points_ids)
    if branches and branches[-1][2]:
        return direction * branches[-1][1]
    return None


def route_offset_at(position_m, direction=1, route_points_ids=None):
    """Evaluate the directional base route and its connected Builder branches."""
    p = float(position_m)
    direction = 1 if int(direction) >= 0 else -1
    base_fn = _base_line_offset_at if direction > 0 else _base_opposing_line_offset_at
    branch, _ = _builder_route_context(p, direction, route_points_ids)
    if branch is None:
        return base_fn(p)
    _, _, _, parts = branch
    for _, end_q, item in parts:
        if direction * p <= end_q:
            return _builder_curve_x_at_chainage(item, p)
    # The motion controller holds the train before this endpoint. Pose queries
    # outside the route use the end coordinate for the arc-map boundary sample.
    return _builder_curve_x_at_chainage(parts[-1][2], direction * parts[-1][1])


def line_offset_at(p):
    """Player UP route, including the selected user-built switch and branch."""
    return route_offset_at(p, 1)


def track_offset_for_train(train, position_m=None):
    """Return a train's own route; never leak the player's selected Points into another service."""
    p = float(train.get("progress_m", progress_m) if position_m is None else position_m)
    return route_offset_at(p, train.get("direction", 1), _train_route_points(train))


def _train_route_points(train):
    route_ids = train.get("route_points_ids")
    if isinstance(route_ids, str):
        return (route_ids,)
    return tuple(route_ids or ((str(train["route_id"]),) if train.get("route_id") else ()))



