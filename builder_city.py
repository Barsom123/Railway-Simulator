"""Trackside city geometry and building clearance shared by the editor and scenery."""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *


def _city_rail_alignment(start, finish, step=8.0):
    """Sample one existing continuous rail between two snapped clicks."""
    (x0, m0), (x1, m1) = sorted((start, finish), key=lambda point: point[1])
    if m1 - m0 < 48.0:
        return ()

    def matches(offset):
        return abs(offset(m0) - x0) <= 0.85 and abs(offset(m1) - x1) <= 0.85

    choices = []
    branch_end = branch_end_at()
    if branch_end is None or m1 <= branch_end:
        choices.append(line_offset_at)
    for x in (MAIN_UP_X, MAIN_DOWN_X):
        choices.append(lambda m, x=x: x + _mainline_offset(m))
    tracks = []
    for item in (*_builder_track_items(), *_station_siding_items()):
        a, b = sorted((item["p0"][1], item["p1"][1]))
        if a <= m1 and b >= m0:
            tracks.append((a, b, item))
        if a <= m0 and m1 <= b:
            choices.append(lambda m, item=item: _builder_curve_x_at_chainage(item, m))
    for station in STATION_POSITIONS_M:
        if station - STATION_YARD_RADIUS_M <= m0 and m1 <= station + STATION_YARD_RADIUS_M:
            choices.extend(lambda m, x=x: x for x in LINE_X[2:])
    for a, b, xa, xb in _city_stock_turnouts():
        if a <= m0 and m1 <= b:
            choices.append(lambda m, a=a, b=b, xa=xa, xb=xb:
                           xa + (xb - xa) * _turnout_blend((m - a) / (b - a)))

    offset = next((offset for offset in choices if matches(offset)), None)
    if offset is None:
        parts = _city_connected_drawn_rail(tracks, (x0, m0), (x1, m1))
        if not parts:
            return ()

        def offset(m):
            item = next(piece for _, end, piece in parts if m <= end + 1e-8)
            return _builder_curve_x_at_chainage(item, m)

    count = math.ceil((m1 - m0) / step)
    chainages = [m0 + (m1 - m0) * i / count for i in range(count + 1)]
    return tuple((offset(m), m) for m in chainages)


def _city_connected_drawn_rail(tracks, start, finish):
    """Try connected drawn segments when the clicks don't share a single track."""
    x0, m0 = start
    x1, m1 = finish
    pending = [((m0, b, item),) for a, b, item in tracks
               if a <= m0 < b and abs(_builder_curve_x_at_chainage(item, m0) - x0) <= .85]
    visited = set()
    while pending:
        parts = pending.pop()
        _, end, item = parts[-1]
        if id(item) in visited:
            continue
        visited.add(id(item))
        if end >= m1:
            if abs(_builder_curve_x_at_chainage(item, m1) - x1) <= .85:
                return _builder_join_parts(parts, 1)
            continue
        x = _builder_curve_x_at_chainage(item, end)
        for a, b, candidate in tracks:
            if (a <= end + BUILDER_CHAINAGE_JOIN_TOLERANCE_M and b > end
                    and abs(_builder_curve_x_at_chainage(candidate, end) - x) <= POINTS_CONNECTION_TOLERANCE_M):
                pending.append((*parts, (end, b, candidate)))
    return ()


def _city_stock_turnouts():
    groups = [(m, ENTRY_TURNOUT_GEOMETRY) for m in XO_STARTS_M]
    groups.extend((m, EXIT_TURNOUT_GEOMETRY) for m in XO_EXIT_STARTS_M)
    for base, group in groups:
        for a, b, offset in group:
            start = base + offset
            yield start, start + XO_LENGTH_M, LINE_X[a], LINE_X[b]


def _city_rail_corridors(m0, m1):
    """Lateral occupancy over the entire depth of a building, expanded equally on each side."""
    cuts = [m0, m1]
    cuts.extend(m for bend in MAINLINE_BENDS for m in bend[:3] if m0 < m < m1)
    shifts = [_mainline_offset(m) for m in cuts]
    for x in (MAIN_UP_X, MAIN_DOWN_X):
        yield x + min(shifts) - CITY_RAIL_CLEARANCE, x + max(shifts) + CITY_RAIL_CLEARANCE
    if any(m0 <= m + STATION_YARD_RADIUS_M and m1 >= m - STATION_YARD_RADIUS_M
           for m in STATION_POSITIONS_M):
        for x in LINE_X[2:]:
            yield x - CITY_RAIL_CLEARANCE, x + CITY_RAIL_CLEARANCE
    for a, b, xa, xb in _city_stock_turnouts():
        lo, hi = max(a, m0), min(b, m1)
        if lo <= hi:
            x0, x1 = sorted(xa + (xb - xa) * _turnout_blend((m - a) / (b - a)) for m in (lo, hi))
            yield x0 - CITY_RAIL_CLEARANCE, x1 + CITY_RAIL_CLEARANCE
    yield from _custom_track_corridors(m0, m1, CITY_RAIL_CLEARANCE)


def _city_rail_clear(x0, x1, m0, m1):
    return all(x1 <= lo or x0 >= hi for lo, hi in _city_rail_corridors(m0, m1))


def _city_building_clear(x0, x1, m0, m1):
    if any(item.get("zone") == "road" and x0 < item["p1"][0] and x1 > item["p0"][0]
           and m0 < item["p1"][1] and m1 > item["p0"][1] for item in BUILDER_ITEMS):
        return False
    for yard in _custom_station_yards():
        half = yard["length"] * SCENE_METERS_PER_UNIT * .5 + 4
        if (x0 < yard["right"] + 8.5 and x1 > yard["left"] - 8.5
                and m0 < yard["centre"] + half and m1 > yard["centre"] - half):
            return False
    for bridge in _placed_bridge_crossings():
        if _placed_bridge_overlaps(bridge, x0, x1, m0, m1):
            return False
    return _city_rail_clear(x0, x1, m0, m1)


def _city_rail_x(alignment, chainage):
    # Points are stored in (lateral x, chainage) order; bisect extracts only chainage.
    from bisect import bisect_right

    index = min(len(alignment) - 2, max(0, bisect_right(alignment, chainage, key=lambda p: p[1]) - 1))
    (x0, m0), (x1, m1) = alignment[index:index + 2]
    return x0 + (x1 - x0) * (chainage - m0) / (m1 - m0)


def _trackside_city_half_width(alignment):
    steepness = max((abs(b[0] - a[0]) * SCENE_METERS_PER_UNIT / (b[1] - a[1])
                     for a, b in zip(alignment, alignment[1:])), default=0.0)
    return CITY_HALF_WIDTH + _clamp((steepness - .6) * 5.0, 0.0, 16.0)


def _trackside_item_half_width(item):
    return item["half_width"] if "half_width" in item else _trackside_city_half_width(item["alignment"])


def _draw_city_plan_strip(alignment, width, height, rgba):
    if not alignment:
        return
    half = _trackside_city_half_width(alignment)
    glColor4f(*rgba)
    glBegin(GL_QUAD_STRIP)
    for x, m in alignment:
        glVertex2f(*_builder_world_to_screen(x - half, m, width, height))
        glVertex2f(*_builder_world_to_screen(x + half, m, width, height))
    glEnd()


def _draw_city_ground_strip(alignment, y, rgba):
    if not alignment:
        return
    half = _trackside_city_half_width(alignment)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glColor4f(*rgba)
    glBegin(GL_QUAD_STRIP)
    for x, m in alignment:
        z = (BUILDER_CENTER_CHAINAGE_M - m) / SCENE_METERS_PER_UNIT
        glVertex3f(x - half, y, z)
        glVertex3f(x + half, y, z)
    glEnd()
    glDisable(GL_BLEND)


def _trackside_building_poses(item, m0, m1):
    alignment = item["alignment"]
    start, end = alignment[0][1], alignment[-1][1]
    half = _trackside_item_half_width(item)
    rows = max(1, round((end - start) / 44.0))
    spacing = (end - start) / rows
    for index in range(rows):
        m = start + spacing * (index + .5)
        if not m0 <= m <= m1:
            continue
        x = _city_rail_x(alignment, m)
        delta = _city_rail_x(alignment, m + 4) - _city_rail_x(alignment, m - 4)
        yaw = -math.atan2(delta, 8.0 / SCENE_METERS_PER_UNIT)
        c, s = abs(math.cos(yaw)), abs(math.sin(yaw))
        for side in (-1, 1):
            selected = None
            for width, depth in ((5.6, 5.8), (4.0, 4.2), (3.0, 3.2)):
                dx = (c * (width + .25) + s * (depth + .25)) * .5
                dm = (s * (width + .25) + c * (depth + .25)) * .5 * SCENE_METERS_PER_UNIT
                if m - dm < start or m + dm > end:
                    continue
                for offset in np.arange(CITY_ROW_OFFSET - .5, half - dx + .01, 1.25):
                    cx = x + side * float(offset)
                    if _city_block_fits(cx, m, dx, dm):
                        selected = cx, m, yaw, width, depth, 4.6 + (index % 4) * 1.25, side
                        break
                if selected:
                    yield selected
                    break


def _city_block_fits(x, m, dx, dm):
    if any(m + dm > a and m - dm < b for a, b in URBAN_SECTIONS) and any(
            x + dx > a and x - dx < b for a, b in (STREET_L, STREET_R)):
        return False
    if x - dx < 95 and x + dx > -95 and any(
            abs(m - b["dist"]) < BRIDGE_DECK_LENGTH * SCENE_METERS_PER_UNIT * .5 + dm
            for b in BRIDGES):
        return False
    return (_builder_environment_zone_at(x, m) == "city"
            and _city_building_clear(x - dx, x + dx, m - dm, m + dm))


def _draw_trackside_city(item, m0, m1, off):
    alignment = item["alignment"]
    half = _trackside_item_half_width(item)
    count = max(1, math.ceil((m1 - m0) / 9.0))
    begin_textured()
    glBindTexture(GL_TEXTURE_2D, _tex_id("concrete"))
    glColor3f(.73, .70, .63)
    glBegin(GL_QUADS)
    glNormal3f(0, 1, 0)
    for i in range(count):
        a = m0 + (m1 - m0) * i / count
        b = m0 + (m1 - m0) * (i + 1) / count
        xa, xb = _city_rail_x(alignment, a), _city_rail_x(alignment, b)
        za = (progress_m - a) / SCENE_METERS_PER_UNIT - off
        zb = (progress_m - b) / SCENE_METERS_PER_UNIT - off
        for side in (-1, 1):
            if _builder_environment_zone_at((xa + xb) * .5 + side * (half + 5) * .5, (a + b) * .5) != "city":
                continue
            for x, z in ((xa + side * 5, za), (xa + side * half, za),
                         (xb + side * half, zb), (xb + side * 5, zb)):
                glTexCoord2f(x / 8.0, z / 8.0)
                glVertex3f(x, .037, z)
    glEnd()
    end_textured()
    for cx, m, yaw, width, depth, h, side in _trackside_building_poses(item, m0, m1):
        glPushMatrix()
        glTranslatef(cx, 0.0, (progress_m - m) / SCENE_METERS_PER_UNIT - off)
        glRotatef(math.degrees(yaw), 0, 1, 0)
        box(0, h * .5, 0, width, h, depth, (.79, .73, .63), "concrete")
        begin_textured()
        tex_box(0, h + .10, 0, width + .25, .20, depth + .25, (.44, .43, .40), "roofpave")
        end_textured()
        box(-side * (width * .5 + .02), h * .68, 0, .04, .64, depth * .74,
            (.27, .38, .48), "glass")
        glPopMatrix()
