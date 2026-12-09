"""Design custom station yards from the rails present at the platform."""
from config_runtime import *
from functools import lru_cache

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *


def _custom_station_yards():
    pins = tuple((*_builder_station_key(item), item.get("side", 1.0))
                 for item in BUILDER_ITEMS if item["type"] == "station")
    if not pins:
        return ()
    rails = tuple((item["type"], item.get("style"), tuple(item["p0"]), tuple(item["p1"]))
                  for item in BUILDER_ITEMS if item["type"] in ("track", "points"))
    roads = tuple((tuple(item["p0"]), tuple(item["p1"])) for item in BUILDER_ITEMS
                  if item.get("zone") in ("road", "bridge"))
    return _plan_custom_station_yards(pins, rails, roads)


@lru_cache(maxsize=12)
def _plan_custom_station_yards(pins, rails, roads):
    tracks = []
    for kind, style, p0, p1 in rails:
        a, b = sorted((p0[1], p1[1]))
        item = {"type": kind, "style": style, "p0": p0, "p1": p1}
        tracks.append((a, b, lambda m, item=item: _builder_curve_x_at_chainage(item, m)))
    for x in (MAIN_UP_X, MAIN_DOWN_X):
        tracks.append((0, GIZA_DIST_M, lambda m, x=x: x + _mainline_offset(m)))
    stock_yards = tuple((m - STATION_YARD_RADIUS_M, m + STATION_YARD_RADIUS_M)
                       for m in STATION_POSITIONS_M)
    for a, b in stock_yards:
        tracks.extend((a, b, lambda m, x=x: x) for x in LINE_X[2:])

    protected = list(roads)
    for a, b in URBAN_SECTIONS:
        protected.extend(((lo - 1.0, a), (hi + 1.0, b)) for lo, hi in (STREET_L, STREET_R))
    river_half = (BRIDGE_DECK_LENGTH * 0.5 + 5) * SCENE_METERS_PER_UNIT
    protected.extend(((-95.0, m - river_half), (95.0, m + river_half)) for m in BRIDGE_POSITIONS_M)

    yards = []
    for m, x, side in pins:
        if any(abs(m - yard["m"]) < 20.0 and abs(x - yard["x"]) < 16.0 for yard in yards):
            continue
        local = [(abs(fn(m) - x), a, b, fn) for a, b, fn in tracks if a <= m <= b]
        if not local:
            continue
        error, a, b, primary = min(local, key=lambda entry: entry[0])
        if error > 1.25:
            continue
        # Keep the platform within the available length of its primary rail.
        start, end = max(a, m - 175.0), min(b, m + 65.0)
        if end - start < 30.0:
            continue
        centre = (start + end) * .5
        sample = tuple(start + (end - start) * i / 8 for i in range(9))
        through = []
        for lo, hi, fn in sorted(tracks, key=lambda track: abs(track[2](m) - x)):
            if abs(fn(m) - x) > 16.0 or lo > start + 2.0 or hi < end - 2.0:
                continue
            if max(abs(fn(q) - primary(q) - (fn(m) - primary(m))) for q in sample) > 1.5:
                continue
            if not any(abs(fn(m) - other[2](m)) < 2.1 for other in through):
                through.append((lo, hi, fn))
        if not through:
            through.append((a, b, primary))
        through.sort(key=lambda track: track[2](m))

        added = []
        feeds = ((-1, through[0]), (1, through[-1]))
        feeds = sorted(feeds, key=lambda pair: (abs(pair[1][2](m) - x), -pair[0] * side))
        for index, (lo, hi, feed) in feeds:
            if len(through) + len(added) >= 3:
                break
            lane = feed(m) + index * 7.4
            toe, buffer = max(lo, start - 175.0), end
            heel = max(start + 10.0, toe + 185.0)
            if (buffer > hi or buffer - heel < 100.0 or heel > m
                    or max(abs(feed(q) - feed(m)) for q in (toe, heel, start, centre, end)) > 1.25):
                continue
            feed_x = feed(toe)
            left, right = sorted((feed_x, lane))
            if any(left - 2.6 < xr and right + 2.6 > xl and toe < mh and buffer > ml
                   for (xl, ml), (xr, mh) in protected):
                continue
            # The full swept turnout and siding must be clear of unrelated rails.
            blocked = False
            for ta, tb, other in tracks:
                if other is feed or tb <= toe or ta >= buffer:
                    continue
                low, high = max(ta, toe), min(tb, buffer)
                steps_to_check = max(1, math.ceil((high - low) / 6.0))
                for step in range(steps_to_check + 1):
                    q = low + (high - low) * step / steps_to_check
                    built = feed_x + (lane - feed_x) * _turnout_blend((q - toe) / (heel - toe))
                    existing = other(q)
                    if abs(existing - built) < 3.6 and abs(existing - feed(q)) > .85:
                        blocked = True
                        break
                if blocked:
                    break
            if blocked or any(abs(lane - old_lane) < 4 and toe < old_hi and buffer > old_lo
                              for yard in yards for old_lo, old_hi, old_lane in yard["reserved"]):
                continue
            # A quintic's maximum second derivative bounds its curvature.
            radius = (heel - toe) ** 2 / (5.774 * abs(lane - feed_x))
            if radius < POINTS_MIN_RADIUS_MAINLINE_M:
                continue
            pid = f"Y{round(m)}{'L' if index < 0 else 'R'}{round(x)}"
            points = {"type": "points", "style": "curve", "p0": (feed_x, toe), "p1": (lane, heel),
                      "points_id": pid, "yard_radius": radius}
            rail = {"type": "track", "style": "straight", "p0": (lane, heel), "p1": (lane, buffer)}
            added.append((points, rail))

        outer = [fn(q) for _, _, fn in through for q in sample]
        outer.extend(rail["p1"][0] for _, rail in added)
        platform_tracks = list(through)
        for _, rail in added:
            lane, heel = rail["p0"]
            platform_tracks.append((heel + 2.0, rail["p1"][1], lambda m, lane=lane: lane))
        platform_tracks.sort(key=lambda track: track[2](m))
        clearance_tracks = [*tracks, *platform_tracks]
        for points, _ in added:
            clearance_tracks.append((points["p0"][1], points["p1"][1],
                                     lambda m, points=points: _builder_curve_x_at_chainage(points, m)))
        islands = _station_islands(platform_tracks, clearance_tracks, protected, start, end)
        yards.append({"m": m, "x": x, "centre": centre, "length": (end - start) / SCENE_METERS_PER_UNIT,
                      "left": min(outer), "right": max(outer), "through": len(through),
                      "sidings": tuple(added), "islands": islands,
                      "reserved": tuple((points["p0"][1], rail["p1"][1], rail["p1"][0])
                                        for points, rail in added)})
    return tuple(yards)


def _station_islands(platform_tracks, clearance_tracks, protected, start, end):
    """Fit level boarding surfaces into the shared, obstruction-free rail gaps."""
    islands = []
    for left, right in zip(platform_tracks, platform_tracks[1:]):
        lo, hi = max(start, left[0], right[0]), min(end, left[1], right[1])
        if hi - lo < 35.0:
            continue
        count = math.ceil((hi - lo) / 6.0)
        steps = tuple(lo + (hi - lo) * i / count for i in range(count + 1))
        x0 = max(left[2](m) for m in steps) + 2.55
        x1 = min(right[2](m) for m in steps) - 2.55
        if x1 - x0 < 1.4:
            continue
        cuts = [(m0, m1) for (a, m0), (b, m1) in protected if a < x1 and b > x0]
        for a, b, track in clearance_tracks:
            for m0, m1 in zip(steps, steps[1:]):
                q0, q1 = max(m0, a), min(m1, b)
                if q0 >= q1:
                    continue
                xs = (track(q0), track((q0 + q1) * .5), track(q1))
                if min(xs) - 2.50 < x1 and max(xs) + 2.50 > x0:
                    cuts.append((m0, m1))
        islands.extend((x0, x1, a, b) for a, b in _free_segments(lo, hi, cuts) if b - a >= 35.0)
    return tuple(islands)


def _yard_for_station(item):
    m, x = _builder_station_key(item)
    return next((yard for yard in _custom_station_yards()
                 if abs(yard["m"] - m) < 20.0 and abs(yard["x"] - x) < 16.0), None)


def _station_siding_items():
    return tuple(item for yard in _custom_station_yards() for pair in yard["sidings"] for item in pair)


def _station_siding_route_geometry(selected):
    if not any(pid.startswith("Y") for pid in selected):
        return ()
    return tuple((kind, item.get("points_id"), item["style"], item["p0"], item["p1"])
                 for yard in _custom_station_yards() for points, rail in yard["sidings"]
                 if points["points_id"] in selected
                 for kind, item in (("yard_points", points), ("yard_track", rail)))


def _custom_station_screen_clear(x, m, length):
    half_m = length * SCENE_METERS_PER_UNIT * .5
    left, right = x - 0.5, x + 0.5
    if not _city_rail_clear(left, right, m - half_m, m + half_m):
        return False
    if left < 95.0 and right > -95.0 and any(
            abs(m - bridge) < half_m + BRIDGE_DECK_LENGTH * SCENE_METERS_PER_UNIT * .5
            for bridge in BRIDGE_POSITIONS_M):
        return False
    if any(left < x1 and right > x0 and m - half_m < hi and m + half_m > lo
           for (x0, x1) in (STREET_L, STREET_R) for lo, hi in URBAN_SECTIONS):
        return False
    return not any(left < item["p1"][0] and right > item["p0"][0]
                   and m - half_m < item["p1"][1] and m + half_m > item["p0"][1]
                   for item in BUILDER_ITEMS if item.get("zone") in ("road", "bridge"))


def _build_custom_station_hall(length, left, right, screens, islands):
    """The same roof and platform construction used by the original stations."""
    _station_hall_roof(left - 6.2, right + 6.2, length)
    for x0, x1, z0, z1 in islands:
        z, span = (z0 + z1) * .5, z1 - z0
        platform_at(z, span, (x0 + x1) * .5, x0 + .06, width=x1 - x0, second_edge=x1 - .06)
    for flank, rail_x in ((-1, left), (1, right)):
        platform_at(0.0, length, x_center=rail_x + flank * 4.25, edge_x=rail_x + flank * 2.63)
        x = rail_x + flank * 6.3
        box(x, 1.8, 0, 1.0, 3.6, length * .74, (.82, .75, .64), "concrete")
        box(x, 3.68, 0, 1.4, .2, length * .76, (.39, .43, .46), "roof")
        if flank in screens:
            wall_x = rail_x + flank * 7.7
            box(wall_x, 1.20, 0.0, .38, 2.4, length, (.62, .61, .57), "concrete")
            box(wall_x, 2.43, 0.0, .52, .14, length, (.29, .33, .36), "concrete")
            for z in np.arange(-length * .5 + .5, length * .5, 8):
                box(wall_x, 1.30, float(z), .62, 2.6, .48, (.52, .52, .49), "concrete")


def _draw_custom_station_hall(item, yard, z):
    length, left, right = yard["length"], yard["left"], yard["right"]
    screens = tuple(side for side, x in ((-1, left - 7.7), (1, right + 7.7))
                    if _custom_station_screen_clear(x, yard["centre"], length))
    x, centre = yard["x"], yard["centre"]
    islands = tuple((a - x, b - x, (centre - m1) / SCENE_METERS_PER_UNIT,
                     (centre - m0) / SCENE_METERS_PER_UNIT) for a, b, m0, m1 in yard["islands"])
    key = (length, left - x, right - x, screens, islands)
    if key not in CUSTOM_STATION_HALL_LISTS:
        CUSTOM_STATION_HALL_LISTS[key] = compile_static(_build_custom_station_hall, *key)
    glPushMatrix()
    glTranslatef(yard["x"], 0.0, z + (item["chainage_m"] - yard["centre"]) / SCENE_METERS_PER_UNIT)
    call_static(CUSTOM_STATION_HALL_LISTS[key])
    for side, rail_x in ((-1, left), (1, right)):
        px = rail_x - yard["x"] + side * 4.4
        draw_station_signboard(px, 4.2, 0.0, ("builder", item["name"]), width=4.6, height=1.35)
        for i, dz in enumerate((-0.22 * length, 0.18 * length)):
            draw_person_sprite(px, .44, dz, variant_idx=i)
    for i, (x0, x1, z0, z1) in enumerate(islands):
        draw_person_sprite((x0 + x1) * .5, .44, (z0 + z1) * .5, variant_idx=i)
    glPopMatrix()
