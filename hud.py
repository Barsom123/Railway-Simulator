"""Driver HUD, power speed bands, and asynchronous HUD rendering.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def _hud_fonts():
    if not _HUD_FONTS:
        try:
            _HUD_FONTS.extend((ImageFont.truetype('arial.ttf', 18), ImageFont.truetype('arial.ttf', 13),
                               ImageFont.truetype('arialbd.ttf', 26)))
        except Exception:
            f = ImageFont.load_default()
            _HUD_FONTS.extend((f, f, f))
    return _HUD_FONTS


class HudWorker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self._cv = threading.Condition()
        self._request = None
        self._result = None

    def request(self, snap):
        with self._cv:
            self._request = snap
            self._cv.notify()

    def take(self):
        with self._cv:
            raw, self._result = self._result, None
        return raw

    def run(self):
        while True:
            with self._cv:
                while self._request is None:
                    self._cv.wait()
                snap, self._request = self._request, None
            try:
                raw = _build_hud_raw(snap)
            except Exception:
                traceback.print_exc()
                continue
            with self._cv:
                self._result = raw


def _power_level_from_speed(speed_kmh):
    """Map current speed into eight visible speed bands; zero speed is notch 0."""
    value = max(0.0, min(float(MAX_SPEED_KMH), float(speed_kmh)))
    if value <= 0.05:
        return 0
    return max(1, min(8, int(math.ceil(value / (MAX_SPEED_KMH / 8.0)))))


def _power_speed_range(level):
    level = max(0, min(8, int(level)))
    step = MAX_SPEED_KMH / 8.0
    if level == 0:
        return (0.0, 0.0)
    return ((level - 1) * step, level * step)


def _build_hud_raw(snap):
    font, small, big = _hud_fonts()
    canvas = Image.new('RGBA', (1366, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    def panel(rect, fill=(8, 13, 22, 225), outline=(92, 106, 120, 255), radius=13, width=2):
        d.rounded_rectangle(rect, radius=radius, fill=fill, outline=outline, width=width)

    def txt(x, y, value, f=font, fill=(235, 240, 245, 255)):
        d.text((x, y), str(value), font=f, fill=fill)

    speed, stopped = snap["speed"], snap["stopped_at"]
    sig, dwell = snap["sig_info"], snap["dwell"]
    speed_ratio = max(0.0, min(1.0, speed / MAX_SPEED_KMH))
    journey = snap["journey"]
    travelled, length = journey["travelled"], journey["length"]
    progress_ratio = travelled / length
    next_stop = journey["next_stop"]

    def fit(value, face, width):
        if d.textlength(value, font=face) <= width:
            return value
        while value and d.textlength(value + "…", font=face) > width:
            value = value[:-1]
        return value + "…"

    panel((22, 18, 420, 192))
    txt(42, 31, 'RAILWAY CONTROL', small, (120, 205, 190, 255))
    d.text((398, 31), "NIGHT" if snap.get("night") else "DAY",
           font=small, anchor="rt", fill=(150, 165, 180, 255))
    txt(42, 58, fit(f"RAMSES  →  {journey['destination'].upper()}", big, 358), big)
    if snap.get("custom_stop"):
        header, station = "AT CUSTOM STATION", snap["custom_stop"]
        sub = f"Doors close in {math.ceil(dwell)} s" if dwell > 0 else "Hold W to depart"
    elif stopped == 1:
        header, station = ('AT BASHTIL - DOORS OPEN' if dwell > 0 else 'AT BASHTIL - READY'), 'BASHTIL'
        sub = f'Doors close in {int(math.ceil(dwell))} s' if dwell > 0 else 'Hold W to depart'
    elif stopped == 2:
        header, station, sub = 'ARRIVED AT DESTINATION', 'GIZA STATION', 'Press ENTER to restart'
    elif next_stop:
        station, remaining = next_stop
        header, sub = "NEXT STOP", f"{remaining / 1000:.2f} km to go"
    elif journey["branch"]:
        header, station = ("JOURNEY COMPLETE" if progress_ratio >= 1.0 else "DESTINATION"), "END OF TRACK"
        sub = "Train held at the branch end" if progress_ratio >= 1.0 else f"{(length - travelled) / 1000:.2f} km to go"
    else:
        header, station, sub = "DESTINATION", journey["destination"], f"{(length - travelled) / 1000:.2f} km to go"
    txt(42, 100, header, small, (150, 165, 180, 255))
    txt(42, 122, fit(station.upper(), big, 357), big, (255, 197, 65, 255))
    txt(42, 162, sub, small)

    brake = snap["brake_txt"]
    if brake:
        warn_fill = (120, 22, 18, 235) if ("EMERGENCY" in brake or "ATP" in brake) else (20, 40, 58, 225)
        panel((440, 20, 920, 74), fill=warn_fill, outline=(255, 205, 75, 255))
        txt(462, 36, brake, font, (255, 240, 200, 255))

    panel((470, 88, 900, 178))
    txt(490, 98, f"NEXT SIGNAL  {sig['name']}   {sig['dist_m'] / 1000.0:.2f} km", small, (150, 165, 180, 255))
    asp_rgb = {"red": (235, 62, 50, 255), "yellow": (245, 200, 52, 255), "green": (60, 215, 125, 255)}
    for k, name in enumerate(("red", "yellow", "green")):
        lit = sig["aspect"] == name
        d.ellipse((492 + k * 34, 122, 518 + k * 34, 148),
                  fill=asp_rgb[name] if lit else (46, 54, 62, 255), outline=(15, 18, 22, 255), width=2)
    signal_title, _, signal_action = sig["title"].partition(" / ")
    txt(604, 120 if signal_action else 126, fit(signal_title, font, 280), font, asp_rgb[sig["aspect"]])
    if signal_action:
        txt(604, 138, fit(signal_action, small, 280), small, asp_rgb[sig["aspect"]])
    txt(490, 156, sig["detail"][:68], small, (235, 240, 245, 255))

    panel((470, 186, 900, 236))
    txt(490, 196, snap.get('points', ''), small, (120, 205, 190, 255))
    txt(490, 216, (snap.get('points_msg') or 'J/K: points list  •  L: set route  •  N: night  •  B: emerg brake')[:70],
        small, (235, 240, 245, 255))

    panel((920, 132, 1342, 236))
    txt(940, 144, 'OPPOSING SERVICE  /  TIMETABLE', small, (120, 205, 190, 255))
    txt(940, 169, snap.get('ai_status', 'D-101'), font, (255, 205, 90, 255))
    txt(940, 199, snap.get('ai_detail', ''), small, (235, 240, 245, 255))

    custom_points = snap.get('custom_points', [])
    if custom_points:
        rows_shown = min(6, len(custom_points))
        panel_bottom = 276 + rows_shown * 28
        panel((920, 248, 1342, panel_bottom), fill=(7, 15, 24, 230), outline=(67, 139, 151, 235))
        total_points = snap.get('custom_points_total', len(custom_points))
        txt(940, 257, f'CUSTOM POINTS  {total_points:02d}  |  J/K SELECT  •  L SET ROUTE', small, (120, 213, 205, 255))
        for row_index, row in enumerate(custom_points):
            y = 278 + row_index * 28
            if row.get('focused'):
                d.rounded_rectangle((934, y - 2, 1328, y + 23), radius=6,
                                    fill=(20, 82, 83, 220), outline=(65, 214, 187, 220), width=1)
            state = 'DIVERGE' if row.get('selected') else 'MAIN'
            tint = (255, 205, 110, 255) if row.get('selected') else (205, 217, 226, 255)
            txt(946, y + 1, row['id'], small, (115, 234, 207, 255) if row.get('focused') else tint)
            txt(1030, y + 1, f"{row['distance_km']:.2f} km", small, (205, 217, 226, 255))
            txt(1210, y + 1, state, small, tint)
        if total_points > rows_shown:
            txt(940, panel_bottom - 18, f"+ {total_points - rows_shown} more ahead", small, (145, 169, 184, 255))

    panel((970, 18, 1342, 112))
    txt(991, 30, f"YOUR JOURNEY   ·   {length / 1000:.2f} km", small, (210, 220, 230, 255))
    markers = journey["markers"]
    left, right = 1030, 1281
    d.line((left, 70, right, 70), fill=(80, 100, 115, 255), width=4)
    for i, (label, reached) in enumerate(markers):
        x = left + (right - left) * i / (len(markers) - 1)
        d.ellipse((x - 7, 63, x + 7, 77), fill=(45, 205, 135, 255) if reached else (225, 174, 58, 255))
        d.text((x, 88), fit(label.upper(), small, 114), font=small, anchor="mt", fill=(245, 245, 245, 255))

    panel((22, 520, 250, 746), fill=(7, 11, 17, 235))
    d.ellipse((42, 540, 230, 728), fill=(22, 29, 38, 255), outline=(190, 200, 205, 255), width=5)
    cx, cy = 136, 634
    for i in range(9):
        a = math.radians(135 + i * 270 / 8)
        d.line((cx + 72 * math.cos(a), cy + 72 * math.sin(a), cx + 82 * math.cos(a), cy + 82 * math.sin(a)),
               fill=(225, 230, 230, 255), width=3)
    needle = math.radians(135 + speed_ratio * 270)
    d.line((cx, cy, cx + 67 * math.cos(needle), cy + 67 * math.sin(needle)), fill=(255, 100, 65, 255), width=7)
    d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(220, 225, 230, 255))
    txt(84, 688, f'{speed:03.0f}', big, (255, 100, 75, 255))
    txt(165, 699, 'KM/H', small)

    panel((270, 614, 520, 744))
    limit_label = snap["limit_label"]
    txt(290, 631, f'LIMIT  ({limit_label})' if limit_label != 'LINE' else 'SPEED LIMIT', small, (155, 175, 190, 255))
    txt(290, 657, f'{int(snap["limit"])} km/h', big, (255, 205, 75, 255))
    d.rounded_rectangle((290, 704, 495, 721), radius=8, fill=(48, 58, 68, 255))
    d.rounded_rectangle((290, 704, 290 + int(205 * speed_ratio), 721), radius=8, fill=(50, 210, 135, 255))

    panel((1248, 478, 1352, 758))
    power_level = int(snap.get("power_level", _power_level_from_speed(speed)))
    range_low, range_high = _power_speed_range(power_level)
    txt(1265, 493, 'POWER', small)
    # Eight discrete notches follow current speed. Upper notches are amber/red
    # danger bands and expand/shrink with the current speed-derived power level.
    bar_top, bar_bottom = 525, 700
    d.rounded_rectangle((1286, bar_top, 1316, bar_bottom), radius=9, fill=(38, 48, 59, 255))
    segment_gap = 3
    segment_h = (bar_bottom - bar_top - 7 * segment_gap) / 8.0
    segment_colors = (
        (48, 205, 130, 255), (48, 205, 130, 255),
        (55, 205, 125, 255), (75, 205, 105, 255),
        (220, 190, 65, 255), (235, 150, 48, 255),
        (235, 90, 48, 255), (230, 48, 48, 255),
    )
    for segment in range(8):
        y1 = bar_bottom - segment * (segment_h + segment_gap)
        y0 = y1 - segment_h
        fill = segment_colors[segment] if segment < power_level else (54, 65, 76, 255)
        d.rounded_rectangle((1290, int(y0), 1312, int(y1)), radius=3, fill=fill)
    txt(1267, 710, f'{power_level} / 8', small)
    if power_level == 0:
        range_text = 'STOPPED'
    else:
        range_text = f'{range_low:.0f}-{range_high:.0f} km/h'
    txt(1254, 735, range_text, small, (165, 188, 205, 255))

    panel((270, 520, 610, 590))
    txt(290, 534, f"JOURNEY  {travelled / 1000:.2f} / {length / 1000:.2f} km   ({progress_ratio:.0%})",
        small, (155, 175, 190, 255))
    d.rounded_rectangle((290, 565, 590, 580), radius=7, fill=(48, 58, 68, 255))
    if progress_ratio > 0:
        d.rounded_rectangle((290, 565, 290 + int(300 * progress_ratio), 580), radius=7, fill=(40, 205, 135, 255))
    return canvas.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()


def _upload_hud(raw):
    global HUD_TEXTURE
    first = HUD_TEXTURE is None
    if first:
        HUD_TEXTURE = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, HUD_TEXTURE)
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
    if first:
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 1366, 768, 0, GL_RGBA, GL_UNSIGNED_BYTE, raw)
    else:
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1366, 768, GL_RGBA, GL_UNSIGNED_BYTE, raw)
    glBindTexture(GL_TEXTURE_2D, 0)


def draw_hud(width, height):
    global HUD_LAST, HUD_STATE_SIG, HUD_WORKER
    now = glfw.get_time()
    if HUD_TEXTURE is None:
        snap = hud_snapshot()
        _upload_hud(_build_hud_raw(snap))
        HUD_STATE_SIG, HUD_LAST = snap["sig"], now
        HUD_WORKER = HudWorker()
        HUD_WORKER.start()
    elif now - HUD_LAST > 0.20:
        HUD_LAST = now
        snap = hud_snapshot()
        if snap["sig"] != HUD_STATE_SIG:
            HUD_STATE_SIG = snap["sig"]
            HUD_WORKER.request(snap)
    raw = HUD_WORKER.take() if HUD_WORKER is not None else None
    if raw is not None:
        _upload_hud(raw)

    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    glOrtho(0, width, 0, height, -1, 1)
    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()
    glDisable(GL_DEPTH_TEST)
    glDisable(GL_LIGHTING)
    shader_uniform("uLighting", 0)
    shader_uniform("uFog", 0)
    shader_uniform("uUseTexture", 1)
    glEnable(GL_TEXTURE_2D)
    glBindTexture(GL_TEXTURE_2D, HUD_TEXTURE)
    glColor4f(1, 1, 1, 1)
    glEnable(GL_BLEND)
    glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
    glBegin(GL_QUADS)
    glTexCoord2f(0, 0); glVertex2f(0, 0)
    glTexCoord2f(1, 0); glVertex2f(width, 0)
    glTexCoord2f(1, 1); glVertex2f(width, height)
    glTexCoord2f(0, 1); glVertex2f(0, height)
    glEnd()
    glDisable(GL_BLEND)
    glBindTexture(GL_TEXTURE_2D, 0)
    glDisable(GL_TEXTURE_2D)
    glEnable(GL_LIGHTING)
    glEnable(GL_DEPTH_TEST)
    shader_uniform("uLighting", 1)
    shader_uniform("uFog", 1)
    glMatrixMode(GL_MODELVIEW)
    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)


def _player_journey():
    branch_end = branch_end_at()
    stops = _player_route_stations(branch_end)
    next_stop = _next_player_station(stops) if stopped_at != 2 else None
    route_map = _route_map("PLAYER", 1, line_offset_at)
    start_arc = _arc_at(route_map, START_PROGRESS_M)
    current_arc = _arc_at(route_map, progress_m)
    end = _branch_stop_position(branch_end, 1) if branch_end is not None else GIZA_DIST_M + STOP_OFFSET_M
    length = max(1.0, _arc_at(route_map, end) - start_arc)
    travelled = max(0.0, min(length, current_arc - start_arc))
    destination = "Branch end" if branch_end is not None else "Giza"

    # Keep names legible in the compact panel even if the route has many stops.
    origin = ("Ramses", True)
    previous = next((stop for stop in reversed(stops)
                     if _player_station_served(stop) and stop[0] < end), None)
    if previous is not None:
        origin = (previous[1], True)
    markers = [origin]
    if next_stop is not None and next_stop[0] < end - 1e-6:
        markers.append((next_stop[1], False))
    markers.append((destination, progress_m >= end - 1e-6))
    return {
        "branch": branch_end is not None, "destination": destination,
        "length": length, "travelled": travelled, "markers": tuple(markers),
        "next_stop": (next_stop[1], max(0.0, _arc_at(route_map, next_stop[0]) - current_arc))
        if next_stop is not None else None,
    }


def hud_snapshot():
    info = signal_hud_info()
    if eb_latched or eb_level > 0.2:
        brake_txt = "EMERGENCY BRAKE"
    elif atp_active:
        brake_txt = "ATP BRAKING"
    elif red_stop_signal_idx is not None:
        rem = max(0.0, RED_MANDATORY_STOP_S - red_stop_elapsed_s)
        brake_txt = f"RED STOP HOLD ({rem:.1f}s)"
    elif brake_level > 0.05:
        brake_txt = f"BRAKE {int(brake_level * 100)}%"
    else:
        brake_txt = ""
    points = _points_text()
    point_rows = []
    point_items = _builder_point_list_items()
    for item in point_items[:6]:
        pid = item.get("points_id", "P?")
        p_start = min(float(item["p0"][1]), float(item["p1"][1]))
        point_rows.append({
            "id": pid,
            "distance_km": max(0.0, p_start - progress_m) / 1000.0,
            "selected": bool(BUILDER_POINTS_ROUTE_SELECTION.get(pid, False)),
            "focused": pid == BUILDER_POINTS_LIST_FOCUS,
        })
    ai_status, ai_detail = oncoming_service_hud_info()
    snap = {
        "speed": speed,
        "progress_m": progress_m,
        "stopped_at": stopped_at,
        "custom_stop": CUSTOM_STATION_STOP["name"] if CUSTOM_STATION_STOP else None,
        "journey": _player_journey(),
        "next_stop_index": next_stop_index,
        "paused": paused,
        "night": night_mode,
        "sig_info": info,
        "throttle": throttle,
        "power_level": _power_level_from_speed(speed),
        "dwell": dwell_left,
        "limit": limit_kmh,
        "limit_label": limit_label,
        "brake_txt": brake_txt,
        "points": points,
        "points_msg": points_message,
        "custom_points": point_rows,
        "custom_points_total": len(point_items),
        "ai_status": ai_status,
        "ai_detail": ai_detail,
    }
    snap["sig"] = (
        round(speed),
        int(progress_m // 10),
        stopped_at,
        next_stop_index,
        snap["custom_stop"],
        (snap["journey"]["destination"], round(snap["journey"]["length"]),
         round(snap["journey"]["travelled"] / 10), snap["journey"]["markers"],
         snap["journey"]["next_stop"][0] if snap["journey"]["next_stop"] else None),
        paused,
        int(night_mode),
        info["sig"],
        _power_level_from_speed(speed),
        brake_txt,
        int(limit_kmh),
        limit_label,
        int(math.ceil(dwell_left)),
        points,
        points_message,
        tuple((r["id"], int(r["distance_km"] * 100), r["selected"], r["focused"])
              for r in point_rows),
        BUILDER_POINTS_LIST_FOCUS,
        ai_status,
        ai_detail,
        oncoming_train_state,
        int(math.ceil(oncoming_train_dwell_left_s)),
        round(oncoming_train_progress / 10.0),
    )
    return snap


