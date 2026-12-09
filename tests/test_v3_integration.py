"""Exercise the real shared runtime. Pass --gl to also render GLFW frames."""
import math
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run

def load_fixture():
    previous = run._RUNTIME['BUILDER_LAYOUT_PATH']
    try:
        run._RUNTIME['BUILDER_LAYOUT_PATH'] = Path(__file__).with_name('baseline_layout.json')
        run.load_builder_layout()
    finally:
        run._RUNTIME['BUILDER_LAYOUT_PATH'] = previous



def test_saved_layout_and_route_cache():
    runtime = run._RUNTIME
    load_fixture()
    points = {item["points_id"]: item for item in runtime["BUILDER_ITEMS"]
              if item["type"] == "points"}
    assert set(points) == {"P01", "P02"}
    assert not run.point_geometry_report(points["P01"])["valid"]
    assert run._player_custom_route_context(1750.0) is None
    assert run.point_geometry_report(points["P02"])["valid"]
    assert 0.0 < run.line_offset_at(7200.0) < 10.5
    assert 10.5 < run.line_offset_at(7460.0) < 125.0
    assert run.track_offset_for_train({"direction": 1}, 7200.0) == run.MAIN_UP_X

    with patch.dict(runtime, {"XO_ROUTES": [0, 0]}):
        original = run._route_map("PLAYER", 1, run.line_offset_at)
        runtime["XO_ROUTES"][0] = 2
        switched = run._route_map("PLAYER", 1, run.line_offset_at)
        assert switched is not original
        assert not math.isclose(run._offset_at(original, run.BASHTIL_DIST_M),
                                run._offset_at(switched, run.BASHTIL_DIST_M))
    run.reset_consist_dynamics()


def test_turnout_revalidates_when_supporting_track_style_changes():
    track = {"type": "track", "style": "straight", "p0": [10.0, 1800.0],
             "p1": [30.0, 2200.0]}
    point = {"type": "points", "style": "curve", "p0": [0.0, 1200.0],
             "p1": [15.0, 1900.0]}
    with patch.dict(run._RUNTIME, {"BUILDER_ITEMS": [track, point]}):
        assert run.point_geometry_report(point)["valid"]
        track["style"] = "curve"
        assert not run.point_geometry_report(point)["end_connected"]


def test_builder_controls_and_validation():
    runtime = run._RUNTIME
    glfw = run.glfw
    size = (960, 720)

    def click(x, chainage):
        px, py = run._builder_world_to_screen(x, chainage, *size)
        with patch.object(glfw, "get_cursor_pos", return_value=(px, py)):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)

    with tempfile.TemporaryDirectory() as folder:
        layout = Path(folder) / "layout.json"
        settings = {"BUILDER_ITEMS": [], "BUILDER_POINTS_ROUTE_SELECTION": {},
                    "BUILDER_LAYOUT_PATH": layout, "paused": False}
        with (patch.dict(runtime, settings),
              patch.object(glfw, "get_window_size", return_value=size),
              patch.object(glfw, "get_framebuffer_size", return_value=size)):
            run.key_callback(None, glfw.KEY_F6, 0, glfw.PRESS, 0)
            assert runtime["BUILDER_MODE"] and runtime["paused"]
            runtime.update(BUILDER_VIEW_HEIGHT_UNITS=130.0, BUILDER_CENTER_CHAINAGE_M=1550.0)

            run.key_callback(None, glfw.KEY_1, 0, glfw.PRESS, 0)
            click(20.0, 1500.0)
            click(40.0, 1500.0)
            assert not runtime["BUILDER_ITEMS"]
            assert "chainages" in runtime["BUILDER_AUTOSAVE_MESSAGE"]

            run.key_callback(None, glfw.KEY_6, 0, glfw.PRESS, 0)
            click(run.MAIN_UP_X, 1400.0)
            click(run.MAIN_DOWN_X, 1440.0)
            assert not layout.exists()
            assert "POINTS REJECTED" in runtime["BUILDER_AUTOSAVE_MESSAGE"]
            assert runtime["BUILDER_PENDING_START"] == (run.MAIN_UP_X, 1400.0)
            click(run.MAIN_DOWN_X, 1600.0)
            assert "Rmin" in runtime["BUILDER_AUTOSAVE_MESSAGE"]
            assert layout.exists()
            run.key_callback(None, glfw.KEY_O, 0, glfw.PRESS, glfw.MOD_CONTROL)
            item, = runtime["BUILDER_ITEMS"]
            assert run.point_geometry_report(item)["valid"]
            assert math.isclose(run.route_offset_at(1500.0, 1, ["P01"]), run.MAIN_DOWN_X / 2)
            assert math.isclose(run.route_offset_at(1500.0, -1, ["P01"]), run.MAIN_DOWN_X / 2)
            run.key_callback(None, glfw.KEY_2, 0, glfw.PRESS, 0)
            if runtime["BUILDER_PENDING_START"] is None:
                click(run.MAIN_DOWN_X, 1600.0)
            click(-35.0, 1800.0)
            run.key_callback(None, glfw.KEY_1, 0, glfw.PRESS, 0)
            click(-35.0, 1870.0)
            pieces = runtime["BUILDER_ITEMS"]
            assert pieces[-2]["p1"] == pieces[-1]["p0"]
            assert run.branch_end_at(1, ["P01"]) == 1870.0
            assert run.route_offset_at(1840.0, 1, ["P01"]) == -35.0
            run.key_callback(None, glfw.KEY_0, 0, glfw.PRESS, 0)
            click(-40.0, 1650.0)
            click(-25.0, 1750.0)
            runtime["BUILDER_ITEMS"].clear()
            run.key_callback(None, glfw.KEY_O, 0, glfw.PRESS, glfw.MOD_CONTROL)
            span, = [s for s in run._builder_custom_bridge_specs() if s["mode"] == "placed"]
            assert span["length"] * run.SCENE_METERS_PER_UNIT == 100.0
            assert span["x1"] - span["x0"] == 15.0
            run.key_callback(None, glfw.KEY_4, 0, glfw.PRESS, 0)
            click(-35.0, 1840.0)
            for char in "Cairo Fields":
                run.builder_station_char_callback(None, ord(char))
            run.key_callback(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
            run.key_callback(None, glfw.KEY_O, 0, glfw.PRESS, glfw.MOD_CONTROL)
            station, = [item for item in runtime["BUILDER_ITEMS"] if item["type"] == "station"]
            assert station["name"] == "Cairo Fields" and station["track_x"] == -35.0
            run.key_callback(None, glfw.KEY_F6, 0, glfw.PRESS, 0)
            assert not runtime["BUILDER_MODE"] and not runtime["paused"]


def test_3d_builder_placement():
    runtime, glfw = run._RUNTIME, run.glfw
    size = (1200, 800)
    logical_size = (600, 400)

    def press(key, mods=0):
        run.key_callback(None, key, 0, glfw.PRESS, mods)

    def cursor(x, chainage):
        return tuple(pixel / 2 for pixel in run._builder_world_to_screen(x, chainage, *size))

    def click(x, chainage):
        with patch.object(glfw, "get_cursor_pos", return_value=cursor(x, chainage)):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)

    with tempfile.TemporaryDirectory() as folder:
        layout = Path(folder) / "layout.json"
        with (patch.dict(runtime, {"BUILDER_ITEMS": [], "BUILDER_LAYOUT_PATH": layout,
                                   "BUILDER_MODE": False, "BUILDER_3D_ENABLED": True,
                                   "BUILDER_YAW": 0.0, "BUILDER_PITCH": 56.0,
                                   "progress_m": 3300.0}),
              patch.object(glfw, "get_window_size", return_value=logical_size),
              patch.object(glfw, "get_framebuffer_size", return_value=size)):
            press(glfw.KEY_F6)
            with patch.object(glfw, "get_cursor_pos", return_value=(300, 200)):
                run.mouse_button_callback(None, glfw.MOUSE_BUTTON_MIDDLE, glfw.PRESS, glfw.MOD_SHIFT)
            run.cursor_position_callback(None, 390, 172)
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_MIDDLE, glfw.RELEASE, 0)
            assert 30 < runtime["BUILDER_YAW"] < 50
            assert 40 < runtime["BUILDER_PITCH"] < 50

            view_height = runtime["BUILDER_VIEW_HEIGHT_UNITS"]
            before_scroll = runtime["BUILDER_CENTER_CHAINAGE_M"]
            with patch.object(glfw, "get_key", return_value=glfw.RELEASE):
                run.builder_scroll_callback(None, 0, 1)
            assert runtime["BUILDER_VIEW_HEIGHT_UNITS"] == view_height
            assert runtime["BUILDER_CENTER_CHAINAGE_M"] > before_scroll

            mouse_x, mouse_y = cursor(-14.0, 3260.0)
            run.cursor_position_callback(None, mouse_x, mouse_y)
            with (patch.object(glfw, "get_key", side_effect=lambda window, key:
                               glfw.PRESS if key == glfw.KEY_LEFT_CONTROL else glfw.RELEASE),
                  patch.object(glfw, "get_cursor_pos", return_value=(mouse_x, mouse_y))):
                run.builder_scroll_callback(None, 0, 2)
            zoom_anchor = run.builder_screen_to_world(mouse_x * 2, mouse_y * 2, *size)
            assert math.isclose(zoom_anchor[0], -14.0, abs_tol=1e-8)
            assert math.isclose(zoom_anchor[1], 3260.0, abs_tol=1e-8)

            with patch.object(glfw, "get_cursor_pos", return_value=(mouse_x, mouse_y)):
                run.mouse_button_callback(None, glfw.MOUSE_BUTTON_MIDDLE, glfw.PRESS, 0)
            run.cursor_position_callback(None, mouse_x + 32, mouse_y - 17)
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_MIDDLE, glfw.RELEASE, 0)
            panned = run.builder_screen_to_world((mouse_x + 32) * 2, (mouse_y - 17) * 2, *size)
            assert all(math.isclose(a, b, abs_tol=1e-8) for a, b in zip(panned, zoom_anchor))

            press(glfw.KEY_0)
            click(-24.0, 3240)
            assert runtime["BUILDER_PENDING_START"] == (-24.0, 3240)
            press(glfw.KEY_TAB)
            assert not runtime["BUILDER_3D_ENABLED"]
            click(-10.0, 3375)
            press(glfw.KEY_TAB)
            press(glfw.KEY_O, glfw.MOD_CONTROL)
            span, = runtime["BUILDER_ITEMS"]
            assert span["zone"] == "bridge"
            assert tuple(span["p0"]) == (-24.0, 3240.0)
            assert tuple(span["p1"]) == (-10.0, 3375.0)
            press(glfw.KEY_F6)
            assert not runtime["BUILDER_MODE"]
    print("PASS: 3D orbit, high-DPI pan and zoom, mixed-view placement and bridge reload")


def test_cab_and_headlight_pose():
    runtime, glfw = run._RUNTIME, run.glfw
    loco = {"body_x": -9.0, "body_z": 0.2, "body_heading_deg": 128.0, "render_scale_z": .8}
    with patch.dict(runtime, {"BUILDER_MODE": False, "camera_mode": 4, "camera_yaw": 0.,
                              "camera_pitch": 0., "vib_lat": 0., "vib_y": 0.}):
        eye, target = run._cab_camera_pose(loco)
        direction = tuple((b - a) / 10.0 for a, b in zip(eye, target))
        lamp, beam = run._loco_headlight_pose(loco)
        assert math.isclose(direction[0], math.sin(math.radians(128.0)))
        assert math.isclose(direction[2], math.cos(math.radians(128.0)))
        assert math.isclose(lamp[0] - loco["body_x"], direction[0] * run.LOCO_LAMP_Z * .8)
        assert math.isclose(beam[0], direction[0]) and math.isclose(beam[2], direction[2])
        assert beam[1] < 0
        with (patch.object(glfw, "set_input_mode"),
              patch.object(glfw, "get_cursor_pos", return_value=(100, 100))):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_RIGHT, glfw.PRESS, 0)
            run.cursor_position_callback(None, 2000, -800)
            assert runtime["camera_yaw"] == run.CAB_YAW_LIMIT
            assert runtime["camera_pitch"] == run.CAB_PITCH_LIMIT
            assert run._loco_headlight_pose(loco) == (lamp, beam)
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_RIGHT, glfw.RELEASE, 0)
            assert not runtime["camera_dragging"]
    print("PASS: cab follows the locomotive, mouse look is bounded, and the beam follows the nose")


def test_custom_station_yards():
    runtime = run._RUNTIME
    pin = {"type": "station", "name": "Test Yard", "x": 4.1, "track_x": 0.,
           "side": 1.0, "chainage_m": 2000.0}
    standalone = dict(pin, x=64.1, track_x=60.0)
    track = {"type": "track", "style": "straight", "p0": [60.0, 1500.0], "p1": [60.0, 2300.0]}
    with (tempfile.TemporaryDirectory() as folder,
          patch.dict(runtime, {"BUILDER_ITEMS": [pin], "BUILDER_POINTS_ROUTE_SELECTION": {},
                               "CUSTOM_STATIONS_SERVED": set(), "CUSTOM_STATION_STOP": None,
                               "next_stop_index": 1, "stopped_at": None, "progress_m": 1500.})):
        runtime["BUILDER_LAYOUT_PATH"] = Path(folder) / "yard.json"
        yard, = run._custom_station_yards()
        assert yard["through"] == 2 and len(yard["sidings"]) == 1
        assert yard["islands"]
        (points, siding), = yard["sidings"]
        pid = points["points_id"]
        assert run.point_geometry_report(points)["valid"]
        assert points["p1"] == siding["p0"]
        assert run.branch_end_at() is None and run.line_offset_at(2000) == 0
        runtime["BUILDER_POINTS_ROUTE_SELECTION"][pid] = True
        run.save_builder_layout()
        run.load_builder_layout()
        assert runtime["BUILDER_POINTS_ROUTE_SELECTION"][pid]
        assert run.branch_end_at() == siding["p1"][1]
        assert run.line_offset_at(2000) == siding["p1"][0]
        assert run.next_player_station()[1] == pin["name"]
        runtime["BUILDER_ITEMS"].append(dict(pin, x=-8.7, track_x=-4.6, side=-1.0))
        assert len(run._custom_station_yards()) == 1
        runtime.update(BUILDER_ITEMS=[standalone, track], BUILDER_POINTS_ROUTE_SELECTION={})
        yard, = run._custom_station_yards()
        assert yard["through"] == 1 and len(yard["sidings"]) == 2
        runtime["BUILDER_ITEMS"].append(
            {"type": "environment", "zone": "road", "p0": [65.0, 1570.0], "p1": [75.0, 2200.0]})
        yard, = run._custom_station_yards()
        assert len(yard["sidings"]) == 1
        runtime["BUILDER_ITEMS"].append(
            {"type": "environment", "zone": "city", "p0": [30.0, 1500.0], "p1": [100.0, 2200.0]})
        yard, = run._custom_station_yards()
        assert run._city_rail_clear(yard["left"] - 8, yard["left"] - 6, 1980, 2020)
        assert not run._city_building_clear(yard["left"] - 8, yard["left"] - 6, 1980, 2020)
    print("PASS: one- and two-track station yards, road clearance, and selectable siding save/reload")


def test_trackside_city():
    runtime, glfw = run._RUNTIME, run.glfw
    size = (1200, 800)
    curve = {"type": "track", "style": "curve", "p0": [60.0, 3000.0], "p1": [92.0, 3400.0]}
    curve_x = lambda m: run._builder_curve_x_at_chainage(curve, m)

    def click(x, m):
        pixel = run._builder_world_to_screen(x, m, *size)
        with patch.object(glfw, "get_cursor_pos", return_value=pixel):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)

    with tempfile.TemporaryDirectory() as folder:
        layout = Path(folder) / "layout.json"
        with (patch.dict(runtime, {"BUILDER_ITEMS": [curve], "BUILDER_LAYOUT_PATH": layout,
                                   "BUILDER_POINTS_ROUTE_SELECTION": {},
                                   "BUILDER_MODE": True, "BUILDER_3D_ENABLED": True,
                                   "BUILDER_CENTER_X": 72., "BUILDER_CENTER_CHAINAGE_M": 3200.,
                                   "BUILDER_VIEW_HEIGHT_UNITS": 100.,
                                   "BUILDER_YAW": 24., "BUILDER_PITCH": 50.}),
              patch.object(glfw, "get_window_size", return_value=size),
              patch.object(glfw, "get_framebuffer_size", return_value=size)):
            run.key_callback(None, glfw.KEY_8, 0, glfw.PRESS, 0)
            click(curve_x(3040.0), 3040.0)
            click(112.0, 3320.0)
            assert len(runtime["BUILDER_ITEMS"]) == 1
            click(curve_x(3360.0), 3360.0)
            run.load_builder_layout()
            _, city = runtime["BUILDER_ITEMS"]
            assert city["zone"] == "city" and len(city["alignment"]) > 20
            assert all(math.isclose(x, curve_x(m), abs_tol=1e-7) for x, m in city["alignment"])
            assert run._builder_environment_zone_at(curve_x(3190.0) + 9.0, 3190.0) == "city"
            assert run._builder_environment_zone_at(curve_x(3190.0) + 17.0, 3190.0) is None
            x = curve_x(3065.0)
            # A building can clear the track at its centre while its rear corner intersects the sweep.
            assert not run._city_building_clear(x + 6, x + 15, 3045, 3185)
            assert not run._city_building_clear(x - 15, x - 3, 3045, 3065)
            assert run._city_building_clear(x + 10, x + 15, 3045, 3065)
            assert run._city_building_clear(x - 15, x - 10, 3045, 3065)
            continuation = {"type": "track", "style": "straight", "p0": [92.0, 3400.0], "p1": [92.0, 3530.0]}
            runtime["BUILDER_ITEMS"].append(continuation)
            connected = run._city_rail_alignment((curve_x(3260.0), 3260.0), (92.0, 3500.0))
            assert connected and connected[-1] == (92.0, 3500.0)
            run.key_callback(None, glfw.KEY_8, 0, glfw.PRESS, 0)
            click(43.0, 3150.0)
            click(52.0, 3190.0)
            rectangle = runtime["BUILDER_ITEMS"][-1]
            assert rectangle["zone"] == "city" and "alignment" not in rectangle
            assert run._builder_environment_zone_at(47.0, 3170.0) == "city"
    print("PASS: trackside city follows a real curve, reloads, and clears both sides")


def test_route_aware_journey():
    runtime = run._RUNTIME
    with patch.dict(runtime, {"BUILDER_POINTS_ROUTE_SELECTION": {}, "CUSTOM_STATIONS_SERVED": set(),
                              "stopped_at": None, "next_stop_index": 1, "progress_m": 7100.0}):
        load_fixture()
        runtime["BUILDER_POINTS_ROUTE_SELECTION"].clear()
        chainage = 7568.0
        branch_x = run.route_offset_at(chainage, 1, ("P02",))
        main_x = run.route_offset_at(chainage, 1, ())
        assert abs(branch_x - main_x) > 4
        for name, x in (("Branch Platform", branch_x), ("Main Platform", main_x)):
            runtime["BUILDER_ITEMS"].append({"type": "station", "name": name, "chainage_m": chainage,
                                             "track_x": x, "x": x + 4.1})
        main = run._player_journey()
        assert main["next_stop"][0] == "Main Platform" and main["destination"] == "Giza"
        runtime["BUILDER_POINTS_ROUTE_SELECTION"]["P02"] = True
        branch = run._player_journey()
        assert branch["next_stop"][0] == "Branch Platform" and branch["destination"] == "Branch end"
        assert branch["length"] < main["length"] and branch["length"] > branch["travelled"]
        runtime["progress_m"] = run._branch_stop_position(run.branch_end_at(), 1)
        done = run._player_journey()
        assert done["travelled"] == done["length"] and done["markers"][-1] == ("Branch end", True)

        m0, m1, m2 = run.BASHTIL_DIST_M - 1200, run.BASHTIL_DIST_M + 300, 8200.0
        runtime.update(BUILDER_POINTS_ROUTE_SELECTION={}, progress_m=m0 - 50, BUILDER_ITEMS=[
            {"type": "track", "style": "curve", "p0": [run._base_line_offset_at(m0), m0], "p1": [65.0, m1]},
            {"type": "track", "style": "curve", "p0": [65.0, m1], "p1": [run._base_line_offset_at(m2), m2]},
        ])
        assert run.branch_end_at() is None
        assert run.next_player_station()[1] == "Giza"
        assert all(label != "Bashtil" for label, _ in run._player_journey()["markers"])
    print("PASS: switched route changes the next platform and journey distance, and skips a bypassed station")


def test_layout_load_keeps_valid_items():
    runtime = run._RUNTIME
    editable = {"type": "environment", "zone": "city", "p0": [20.0, 1500.0], "p1": [40.0, 1650.0]}
    with tempfile.TemporaryDirectory() as folder:
        layout = Path(folder) / "layout.json"
        with patch.dict(runtime, {"BUILDER_ITEMS": [editable], "BUILDER_LAYOUT_PATH": layout,
                                  "BUILDER_POINTS_ROUTE_SELECTION": {}, "BUILDER_UNDO_STACK": []}):
            run.save_builder_layout()
            assert layout.exists() and not tuple(Path(folder).glob("*.tmp"))
            layout.write_text("{invalid json", encoding="utf-8")
            run.load_builder_layout()
            assert runtime["BUILDER_ITEMS"] == [editable]
            bad = {"type": "track", "p0": ["bad", 3000.0], "p1": [4.0, 3050.0]}
            layout.write_text(run.json.dumps({"items": [bad, editable]}), encoding="utf-8")
            run.load_builder_layout()
            assert runtime["BUILDER_ITEMS"] == [editable]
    print("PASS: invalid layout reload preserves live data and isolated malformed records are skipped")


def test_bridge_audio_recovers_after_channel_exhaustion():
    from unittest.mock import Mock

    runtime = run._RUNTIME
    channel = Mock()
    channel.get_busy.return_value = True
    sound = Mock()
    sound.play.side_effect = (None, channel)
    state = {"BUILDER_ITEMS": [], "AUDIO_OK": True, "engine": None, "wheel_sound_bank": {},
             "bridge_sound": sound, "bridge_channel": None, "bridge_was_active": False,
             "AI_FLEET": [], "BRIDGES": [{"dist": 1250.0}], "paused": False,
             "speed": 0.0, "progress_m": 1250.0}
    with patch.dict(runtime, state):
        run.update_audio()
        assert not runtime["bridge_was_active"]
        run.update_audio()
        assert sound.play.call_count == 2 and runtime["bridge_was_active"]
        channel.set_volume.assert_called_once()
        runtime["paused"] = True
        run.update_audio()
        channel.stop.assert_called_once()
    print("PASS: bridge sound retries a busy mixer and stops when paused")


def test_live_consists_and_sleeper_spacing():
    runtime = run._RUNTIME
    run.reset_train_state()
    run.reset_signals()
    start = runtime["progress_m"]
    with patch.object(run.glfw, "get_time", return_value=0.0):
        for _ in range(240):
            run.sim_step(1 / 120, True, False)
            run.update_oncoming_train(1 / 120)
            run.update_all_consist_dynamics(1 / 120)
    assert runtime["progress_m"] > start
    renders = run.get_consist_render_data("PLAYER", runtime["progress_m"], 1,
                                          run.line_offset_at, runtime["progress_m"])
    assert len(renders["vehicles"]) == 8
    assert len(renders["gangways"]) == 7
    assert all(math.isclose(vehicle["body_x"], run.MAIN_UP_X, abs_tol=1e-8)
               for vehicle in renders["vehicles"])
    assert all(0.28 - 1e-8 <= gap <= 0.38 + 1e-8 for gap in renders["coupler_gaps_m"])
    for train in runtime["AI_FLEET"]:
        if train["active"]:
            assert run.consist_physics_diagnostics(train["train_id"])["vehicle_count"] == 8

    sleepers = list(run._turnout_sleeper_poses([(0.0, 0.0), (1.2, -2.0)], 0.6))
    assert len(sleepers) == 17
    for (x0, z0, _), (x1, z1, _) in zip(sleepers, sleepers[1:]):
        assert math.isclose(math.hypot(x1 - x0, (z1 - z0) * run.SCENE_METERS_PER_UNIT), 0.6)
    run.reset_train_state()
    assert not runtime["CONSIST_DYNAMICS_STATES"]


def test_saved_p01():
    run.load_builder_layout()
    runtime = run._RUNTIME
    runtime["BUILDER_POINTS_ROUTE_SELECTION"] = {"P01": True}
    branch, route_id = run._builder_route_context(4600.0)
    assert route_id == "P01"
    _, end, terminal, parts = branch
    assert terminal and run.branch_end_at() == end
    curve_start, siding_start, final_curve = parts[-2]
    assert final_curve["style"] == "curve" and parts[-1][2]["style"] == "straight"
    siding_x = run._builder_curve_x_at_chainage(parts[-1][2], end)
    joins = [end for _, end, _ in parts[:-1]]
    eps = 0.001
    max_slope_change = 0.0
    for m in joins:
        x = run.line_offset_at(m)
        left = (x - run.line_offset_at(m - eps)) / eps
        right = (run.line_offset_at(m + eps) - x) / eps
        max_slope_change = max(max_slope_change, abs(left - right))
    assert max_slope_change < 0.003, (joins, max_slope_change)
    run.reset_train_state()
    run.reset_signals()
    run.reset_bridge_traffic()
    start = runtime["progress_m"]
    minimum_gap, maximum_gap = math.inf, -math.inf
    held_frames = 0
    branch_stop = run._branch_stop_position(end, 1)
    dt = 1 / 60
    with patch.object(run.glfw, "get_time", return_value=0.0):
        for frame in range(900 * 60):
            run.sim_step(dt, True, False)
            run.update_oncoming_train(dt)
            run.update_all_consist_dynamics(dt)
            if frame % 2 == 0:
                run.update_bridges(2 * dt)
            progress = runtime["progress_m"]
            assert progress <= branch_stop + 1e-8
            # Continue measuring until the rear has cleared the curve.
            if curve_start <= progress <= siding_start + run.TRAIN_LENGTH_M + 12:
                gaps = run.consist_physics_diagnostics("PLAYER")["coupler_gaps_m"]
                assert len(gaps) == 7
                minimum_gap = min(minimum_gap, *gaps)
                maximum_gap = max(maximum_gap, *gaps)
            if math.isclose(progress, branch_stop, rel_tol=0.0, abs_tol=0.01) and runtime["speed"] == 0.0:
                held_frames += 1
            else:
                held_frames = 0
            if held_frames == 120:
                break
    assert held_frames == 120, (runtime["progress_m"], runtime["speed"], runtime["limit_label"])
    assert runtime["limit_label"] == "END OF BRANCH"
    assert 0.28 - 1e-8 <= minimum_gap <= maximum_gap <= 0.38 + 1e-8
    poses = run.get_consist_render_data("PLAYER", progress, 1, run.line_offset_at, progress)
    assert len(poses["vehicles"]) == 8 and len(poses["gangways"]) == 7
    assert all(math.isclose(car["x"], siding_x, abs_tol=0.01) for car in poses["vehicles"])
    clearance = end - run._front_position_m(progress, 1)
    assert math.isclose(clearance, 2.0, rel_tol=0.0, abs_tol=0.01)
    print(f"PASS saved P01: drove from {start:.2f} m, joined siding at {siding_start:.2f} m, "
          f"held 2 s with {clearance:.3f} m nose clearance at the {end:.2f} m endpoint "
          f"({(frame + 1) * dt:.1f} simulated seconds)")
    print(f"PASS final curve: all seven couplings stayed connected, "
          f"gaps {minimum_gap:.3f} to {maximum_gap:.3f} m across the measured section")


def test_crossing_traffic_and_station_stop():
    runtime = run._RUNTIME
    with patch.dict(runtime, {"BUILDER_ITEMS": [], "AI_FLEET": [], "ambient_cars": [],
                              "AMBIENT_CROSSING_GATES": {}, "CUSTOM_STATIONS_SERVED": set(),
                              "BRIDGES": []}):
        run.reset_train_state()
        run.reset_signals()
        runtime["AI_FLEET"].clear()
        station = {"type": "station", "name": "Cairo Fields", "chainage_m": 550.0,
                   "track_x": run.MAIN_UP_X, "x": run.MAIN_UP_X + 4.1}
        runtime["BUILDER_ITEMS"][:] = [station]
        target = station["chainage_m"] + run.STOP_OFFSET_M
        runtime.update(progress_m=target - 45.0, speed=15.0)
        assert run.hud_snapshot()["journey"]["next_stop"][0] == station["name"]
        with patch.object(run.glfw, "get_time", return_value=0.0):
            for _ in range(120 * 60):
                run.sim_step(1 / 60, True, False)
                if runtime["CUSTOM_STATION_STOP"] is not None:
                    break
            assert runtime["CUSTOM_STATION_STOP"] == station
            assert runtime["progress_m"] == target and runtime["speed"] == 0
            assert run.hud_snapshot()["custom_stop"] == station["name"]
            for _ in range(20 * 60):
                run.sim_step(1 / 60, True, False)
            assert runtime["CUSTOM_STATION_STOP"] is None and runtime["progress_m"] > target

        track = {"type": "track", "style": "curve", "p0": [0.0, 1300.0], "p1": [30.0, 1650.0]}
        road = {"type": "environment", "zone": "road", "p0": [9.0, 1200.0], "p1": [17.0, 1950.0]}
        runtime["BUILDER_ITEMS"][:] = [track, road]
        runtime.update(progress_m=1350.0, speed=30.0)
        run.reset_ambient_traffic()
        car = next(car for car in runtime["ambient_cars"] if car["x"] == 11.0)
        spans = tuple(run._ambient_crossings(9.0, 17.0))
        start, end = spans[0]
        assert 0.195 < run._crossing_road_height((start + end) / 2, spans, 0.055) < run.RAIL_TOP_Y
        assert run._crossing_road_height(start - 15, spans, 0.055) == 0.055
        assert run._crossing_road_height(end + 15, spans, 0.055) == 0.055
        gate_lo, gate_hi = next(run._ambient_crossings(*car["road"][:2]))
        key = (car["road"], gate_lo, gate_hi)
        stop = run._ambient_gate_stop(gate_lo, gate_hi, 1)
        car.update(m=gate_lo, v=4.0)
        run.update_ambient_traffic(0.05)
        gate = runtime["AMBIENT_CROSSING_GATES"][key]
        assert gate["red"] and gate["angle"] == run.GATE_UP_DEG and car["m"] > gate_lo
        car.update(m=stop - 45.0, v=8.0)
        for _ in range(240):
            run.update_ambient_traffic(0.05)
        assert any(other is car for other in runtime["ambient_cars"])
        assert math.isclose(car["m"], stop, abs_tol=0.05) and car["v"] < 0.05
        assert gate["red"] and gate["angle"] == 0.0
        runtime["progress_m"] = 2000.0
        run.update_ambient_traffic(0.05)
        assert gate["red"] and 0.0 < gate["angle"] < run.GATE_UP_DEG
        assert math.isclose(car["m"], stop, abs_tol=0.05)
        for _ in range(120):
            run.update_ambient_traffic(0.05)
        assert any(other is car for other in runtime["ambient_cars"]) and car["m"] > gate_lo
        assert not gate["red"] and gate["angle"] == run.GATE_UP_DEG
        assert run._mainline_offset(3950.0) != 0
        assert math.isclose(run._base_line_offset_at(3950.0) - run._base_opposing_line_offset_at(3950.0),
                            run.MAIN_UP_X - run.MAIN_DOWN_X)
        print("PASS named station arrival and departure, persistent crossing queue and main-line bends")


def test_f6_automatic_crossing():
    runtime, glfw = run._RUNTIME, run.glfw
    size = (960, 720)

    def press(key, mods=0):
        run.key_callback(None, key, 0, glfw.PRESS, mods)

    def click(x, chainage):
        px, py = run._builder_world_to_screen(x, chainage, *size)
        with patch.object(glfw, "get_cursor_pos", return_value=(px, py)):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)

    def open_builder():
        press(glfw.KEY_F6)
        runtime.update(BUILDER_VIEW_HEIGHT_UNITS=260.0, BUILDER_CENTER_CHAINAGE_M=1810.0)

    with tempfile.TemporaryDirectory() as folder:
        layout = Path(folder) / "f6-crossing.json"
        with (patch.dict(runtime, {"BUILDER_LAYOUT_PATH": layout, "BUILDER_ITEMS": [],
                                   "BUILDER_POINTS_ROUTE_SELECTION": {}, "BUILDER_MODE": False,
                                   "paused": False, "BRIDGES": [], "AI_FLEET": [],
                                   "ambient_cars": [], "AMBIENT_CROSSING_GATES": {},
                                   "CONSIST_DYNAMICS_STATES": {}, "CONSIST_ROUTE_MAPS": {},
                                   "CUSTOM_STATIONS_SERVED": set()}),
              patch.object(glfw, "get_window_size", return_value=size),
              patch.object(glfw, "get_framebuffer_size", return_value=size),
              patch.object(glfw, "get_time", return_value=0.0)):
            run.reset_train_state()
            run.reset_signals()
            runtime["AI_FLEET"].clear()
            open_builder()
            press(glfw.KEY_7)
            click(9.0, 1300.0)
            click(17.0, 2220.0)
            press(glfw.KEY_F6)
            run.update_ambient_traffic(0.05)
            assert not runtime["AMBIENT_CROSSING_GATES"]

            open_builder()
            press(glfw.KEY_2)
            click(run.MAIN_UP_X, 1420.0)
            click(30.0, 1770.0)
            press(glfw.KEY_1)
            click(30.0, 2370.0)
            press(glfw.KEY_F6)
            run.update_ambient_traffic(0.05)
            road = (11.0, 15.0, 1300.0, 2220.0)
            key, = [key for key in runtime["AMBIENT_CROSSING_GATES"] if key[0] == road]
            _, lo, hi = key
            assert lo < hi < run.branch_end_at()

            open_builder()
            runtime["BUILDER_ITEMS"].clear()
            runtime["AMBIENT_CROSSING_GATES"].clear()
            press(glfw.KEY_O, glfw.MOD_CONTROL)
            assert [item["type"] for item in runtime["BUILDER_ITEMS"]] == ["environment", "track", "track"]
            press(glfw.KEY_F6)
            run.update_ambient_traffic(0.05)
            gate = runtime["AMBIENT_CROSSING_GATES"][key]
            cars = [car for car in runtime["ambient_cars"] if car["road"] == road]
            assert len(cars) == 2 and not gate["red"]
            stops = [run._ambient_gate_stop(lo, hi, car["dir"]) for car in cars]
            for car, stop in zip(cars, stops):
                car.update(m=stop - car["dir"] * 55, v=6.0)
            runtime.update(progress_m=1390.0, speed=26.0)

            waited = False
            for _ in range(120 * 20):
                run.sim_step(0.05, True, False)
                run.update_ambient_traffic(0.05)
                assert all(any(current is car for current in runtime["ambient_cars"]) for car in cars)
                if gate["red"]:
                    assert all(car["dir"] * (car["m"] - stop) <= 1e-7 for car, stop in zip(cars, stops))
                if gate["angle"] == 0.0 and all(car["v"] < 0.05 for car in cars):
                    waited = True
                if waited and all(car["dir"] * (car["m"] - stop) > 20 for car, stop in zip(cars, stops)):
                    assert not gate["red"] and gate["angle"] == run.GATE_UP_DEG
                    tail = runtime["progress_m"] - run.TRAIN_REAR_Z * run.SCENE_METERS_PER_UNIT
                    assert tail > hi
                    break
            else:
                raise AssertionError((runtime["progress_m"], runtime["limit_label"], gate, cars))
            print(f"PASS fresh F6 crossing at {lo:.2f}–{hi:.2f} m: generated on draw and reload; "
                  f"both original cars stopped and resumed after the train tail cleared at {tail:.2f} m")


def test_placed_bridge_crossing():
    runtime, glfw = run._RUNTIME, run.glfw
    size = (1200, 800)

    def click(x, m):
        pixel = run._builder_world_to_screen(x, m, *size)
        with patch.object(glfw, "get_cursor_pos", return_value=pixel):
            run.mouse_button_callback(None, glfw.MOUSE_BUTTON_LEFT, glfw.PRESS, 0)

    with (tempfile.TemporaryDirectory() as folder,
          patch.dict(runtime, {"BUILDER_ITEMS": [], "BUILDER_POINTS_ROUTE_SELECTION": {},
                               "BUILDER_MODE": True, "BUILDER_3D_ENABLED": True,
                               "BUILDER_CENTER_X": 0.0, "BUILDER_CENTER_CHAINAGE_M": 2530.0,
                               "BUILDER_VIEW_HEIGHT_UNITS": 120.0, "BUILDER_YAW": 12.0, "BUILDER_PITCH": 50.0,
                               "PLACED_BRIDGE_STATES": {}, "PLACED_BRIDGE_SIGNATURE": None,
                               "AI_FLEET": [], "BRIDGES": [], "speed": 55.0}),
          patch.object(glfw, "get_framebuffer_size", return_value=size),
          patch.object(glfw, "get_window_size", return_value=size)):
        runtime["BUILDER_LAYOUT_PATH"] = Path(folder) / "layout.json"
        run.key_callback(None, glfw.KEY_0, 0, glfw.PRESS, 0)
        click(-8.0, 2480.0)
        click(7.0, 2580.0)
        run.load_builder_layout()
        bridge, = run._placed_bridge_crossings()
        assert math.isclose(bridge["half"] * 2 * run.SCENE_METERS_PER_UNIT, 100.0)
        assert bridge["water"][0] < bridge["x0"] < bridge["x1"] < bridge["water"][1]
        road_m = bridge["dist"] - bridge["road_z"] * run.SCENE_METERS_PER_UNIT
        assert run._placed_road_height(0.0, bridge["road_rails"]) == run.CROSSING_SURFACE_Y
        runtime["progress_m"] = bridge["dist"]
        assert run._placed_bridge_train_near(bridge, 0.0)
        distant = run._plan_placed_bridge(80.0, 91.0, 2480.0, 2580.0)
        assert not run._placed_bridge_train_near(distant, 1200.0, crossing=True)

        cars = tuple(bridge["cars"])
        runtime["progress_m"] = road_m - 350.0
        for _ in range(480):
            run.update_bridges(1 / 30)
        assert bridge["light"] == "red" and bridge["gate_in"] == bridge["gate_out"] == 0.0
        assert all(car["waiting"] and car["v"] < .001 for car in cars)
        for car in cars:
            assert math.isclose(car["u"] + car["half"], run._bridge_stop_u(bridge, car["dir"]), abs_tol=.001)
        runtime["progress_m"] = road_m + 30.0
        run.update_bridges(1 / 30)
        assert bridge["light"] == "red"
        runtime["progress_m"] = road_m + run.TRAIN_LENGTH_M + 120.0
        for _ in range(150):
            run.update_bridges(1 / 30)
        assert bridge["gate_in"] == bridge["gate_out"] == run.GATE_UP_DEG
        assert all(a is b and a["v"] > 0.0 for a, b in zip(cars, bridge["cars"]))
        click(0.0, 2530.0)
        assert runtime["BUILDER_BRIDGE_DRAFT"] is not None
        for _ in range(6):
            run.key_callback(None, glfw.KEY_E, 0, glfw.PRESS, 0)
        run.key_callback(None, glfw.KEY_RIGHT_BRACKET, 0, glfw.PRESS, 0)
        run.key_callback(None, glfw.KEY_EQUAL, 0, glfw.PRESS, 0)
        run.key_callback(None, glfw.KEY_UP, 0, glfw.PRESS, 0)
        run.key_callback(None, glfw.KEY_ENTER, 0, glfw.PRESS, 0)
        rotated, = run._placed_bridge_crossings()
        assert rotated["angle"] == 30.0 and rotated["half"] == 11.0
        assert rotated["dist"] == 2535.0
        run.key_callback(None, glfw.KEY_Z, 0, glfw.PRESS, glfw.MOD_CONTROL)
        original, = runtime["BUILDER_ITEMS"]
        assert not original.get("angle_deg")
        assert original["p0"] == [-8.0, 2480.0]
        # Rotated bounds use the actual transformed alignment, not the nominal chainage.
        runtime["progress_m"] = rotated["dist"] - 100
        assert run._placed_bridge_train_near(rotated, 350.0, crossing=True)
        # Reapply after undo, then exercise the rotated traffic frame after a reload.
        runtime["BUILDER_ITEMS"][0]["angle_deg"] = 30.0
        run.save_builder_layout()
        run.load_builder_layout()
        rotated, = run._placed_bridge_crossings()
        cars = tuple(rotated["cars"])
        for _ in range(480):
            run.update_bridges(1 / 30)
        assert rotated["gate_in"] == rotated["gate_out"] == 0.0
        assert all(car["waiting"] for car in cars)
        runtime["progress_m"] = rotated["dist"] + 450
        for _ in range(150):
            run.update_bridges(1 / 30)
        assert rotated["gate_in"] == rotated["gate_out"] == run.GATE_UP_DEG
        assert all(a is b and a["v"] > 0 for a, b in zip(cars, rotated["cars"]))
        runtime["BUILDER_ITEMS"].clear()
        assert not run._placed_bridge_crossings()
    print("PASS: bridge move/resize/rotation, undo/reload and car stop/resume in both orientations")


def test_bridge_wall_clearance():
    runtime = run._RUNTIME
    bridge_m = 3300.0
    # Reverse endpoint order and sweep laterally across both riverbanks.
    track = {"type": "track", "style": "curve", "p0": [43.0, 3500.0], "p1": [0.0, 3100.0]}
    half = run.BRIDGE_DECK_LENGTH / 2
    cuts = {}
    with patch.dict(runtime, {"BUILDER_ITEMS": [track]}):
        for z in (-half - 0.3, half + 0.3, run.BRIDGE_ROAD_Z_OFFSET):
            z0, z1 = z - 0.3, z + 0.3
            if z == run.BRIDGE_ROAD_Z_OFFSET:
                cuts[z] = run._free_segments(-95.0, 95.0, run._bridge_rail_openings(bridge_m, z0, z1))
            else:
                cuts[z] = run._bridge_wall_segments(bridge_m, z0, z1)
            m0 = bridge_m - z1 * run.SCENE_METERS_PER_UNIT
            m1 = bridge_m - z0 * run.SCENE_METERS_PER_UNIT
            for lo, hi in run._custom_track_corridors(m0, m1, run.CUSTOM_BRIDGE_TRACK_HALF_WIDTH):
                assert all(right <= lo or left >= hi for left, right in cuts[z])
            assert any(left < 70.0 < right for left, right in cuts[z])
        assert cuts[-half - 0.3] != cuts[half + 0.3]
    print("PASS curved F6 railway clears both bridge parapets and the transverse road edge")


def test_bridge_gate_clearance():
    runtime = run._RUNTIME
    track = {"type": "track", "style": "straight", "p0": [29.0, 3200.0], "p1": [29.0, 3450.0]}
    with patch.dict(runtime, {"BUILDER_ITEMS": [track], "BRIDGES": [], "AI_FLEET": [],
                              "progress_m": 3750.0, "speed": 40.0}):
        run.reset_bridge_traffic()
        bridge = next(item for item in runtime["BRIDGES"] if item["dist"] == 3300)
        assert bridge["gate_out_x"] > 31.0
        car = next(item for item in bridge["cars"] if item["dir"] < 0)
        stop = run._bridge_stop_u(bridge, -1) - car["half"]
        car.update(u=stop, v=0.0)
        bridge.update(light="red", gate_in=0.0, gate_out=0.0)
        run.update_bridges(0.05)
        assert 0 < bridge["gate_out"] < run.GATE_UP_DEG
        assert car["u"] == stop and car["v"] == 0.0
        for _ in range(80):
            run.update_bridges(0.05)
        assert bridge["gate_out"] == run.GATE_UP_DEG and car["u"] > stop
    print("PASS bridge gates protect the drawn rail and hold traffic while raising")


def smoke_gl(saved_p01=False, capture=None):
    """Run the normal application loop with a hidden compatibility context."""
    glfw = run.glfw
    runtime = run._RUNTIME
    assert glfw.init()
    glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
    native_poll = glfw.poll_events
    frame_modes = []
    driver = None

    def poll():
        nonlocal driver
        native_poll()
        window = glfw.get_current_context()
        assert runtime["glGetError"]() == runtime["GL_NO_ERROR"]
        driver = runtime["glGetString"](runtime["GL_RENDERER"]).decode()
        frame_modes.append(runtime["BUILDER_MODE"])
        if len(frame_modes) in (1, 2):
            run.key_callback(window, glfw.KEY_F6, 0, glfw.PRESS, 0)
            if len(frame_modes) == 2:
                station = next((item for item in runtime["BUILDER_ITEMS"]
                                if item["type"] == "station"), None)
                runtime["progress_m"] = (4715.0 if saved_p01 else
                                         station["chainage_m"] if station else 7200.0)
                runtime["camera_mode"] = 3 if saved_p01 or station else 1
                if saved_p01:
                    runtime.update(bridge_cam_enabled=False, night_mode=False)
                    runtime["BUILDER_POINTS_ROUTE_SELECTION"] = {"P01": True}
                run.reset_consist_dynamics()
                if capture:
                    runtime["_upload_hud"](runtime["_build_hud_raw"](run.hud_snapshot()))
        elif len(frame_modes) == 3:
            glfw.set_window_should_close(window, True)

    try:
        native_swap = glfw.swap_buffers

        def swap(window):
            if capture and len(frame_modes) == 2:
                width, height = glfw.get_framebuffer_size(window)
                pixels = runtime["glReadPixels"](0, 0, width, height, runtime["GL_RGB"],
                                                  runtime["GL_UNSIGNED_BYTE"])
                image = runtime["Image"].frombytes("RGB", (width, height), pixels)
                image.transpose(runtime["Image"].Transpose.FLIP_TOP_BOTTOM).save(capture)
            native_swap(window)

        with (patch.object(glfw, "poll_events", side_effect=poll),
              patch.object(glfw, "swap_buffers", new=swap)):
            run._SIMULATOR_MAIN()
        assert frame_modes == [False, True, False]
    finally:
        glfw.terminate()
    print(f"PASS: OpenGL driver and F6 Builder frames on {driver}")


if __name__ == "__main__":
    test_saved_layout_and_route_cache()
    test_turnout_revalidates_when_supporting_track_style_changes()
    test_builder_controls_and_validation()
    test_3d_builder_placement()
    test_cab_and_headlight_pose()
    test_custom_station_yards()
    test_trackside_city()
    test_route_aware_journey()
    test_layout_load_keeps_valid_items()
    test_bridge_audio_recovers_after_channel_exhaustion()
    test_live_consists_and_sleeper_spacing()
    test_crossing_traffic_and_station_stop()
    test_f6_automatic_crossing()
    test_placed_bridge_crossing()
    test_bridge_wall_clearance()
    test_bridge_gate_clearance()
    print("PASS: runtime binding, saved layout, F6 input, active consists and sleeper spacing")
    saved_p01 = "--saved-p01" in sys.argv
    if saved_p01:
        test_saved_p01()
    if "--gl" in sys.argv:
        capture = sys.argv[sys.argv.index("--capture") + 1] if "--capture" in sys.argv else None
        smoke_gl(saved_p01, capture)
