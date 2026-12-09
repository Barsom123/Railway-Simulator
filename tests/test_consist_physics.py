"""Regression tests for the V9 arc-length consist physics.

These tests import the pure physics module with a small config stub, so they can
run without an OpenGL context or the graphical libraries.
"""
import importlib.util
import json
import math
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
config = types.ModuleType("config_runtime")
config.GIZA_DIST_M = 13000.0
config.SCENE_METERS_PER_UNIT = 5.0
config.SPEED_DISTANCE_SCALE = 1.0
config.BUILDER_POINTS_ROUTE_SELECTION = {}
config.BUILDER_ITEMS = []
config.CONSIST_PHYSICS_PROFILE = None
config.CONSIST_DYNAMICS_STATES = {}
config.CONSIST_ROUTE_MAPS = {}
config.RAIL_TOP_Y = 0.3475
config.WHEEL_TRACK_X = 1.435 * 0.5
config.AI_FLEET = []
config.AI_SERVICE_BRAKE_KMH_S = 3.0
config.LINE_X = (0.0, -4.6, 8.8, 14.5, -13.0)
config.MAIN_UP_X = 0.0
config.MAIN_DOWN_X = -4.6
config.MAINLINE_BENDS = ()
config.STATION_POSITIONS_M = (0.0, 5934.0, 13000.0)
config.STATION_YARD_RADIUS_M = 1000.0
config.POINTS_MIN_RADIUS_MAINLINE_M = 500.0
config.POINTS_MIN_RADIUS_YARD_M = 120.0
config.POINTS_CONNECTION_TOLERANCE_M = 2.2
config.BUILDER_CHAINAGE_JOIN_TOLERANCE_M = 1.0
config.POINTS_VALIDATION_CACHE = {}
config.XO_ROUTES = [0, 0]
config.XO_PAIR_OFFSETS = {(0, 1): 0.0, (1, 4): 180.0, (0, 2): 340.0, (2, 3): 480.0}
config.progress_m = 1000.0
config.speed = 0.0
config.train_accel = 0.0
config.brake_level = 0.0
config.eb_level = 0.0
config.stopped_at = None
config.Path = Path
config.json = json
config.math = math
sys.modules["config_runtime"] = config

spec = importlib.util.spec_from_file_location("consist_dynamics_test", ROOT / "consist_dynamics.py")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

route_spec = importlib.util.spec_from_file_location("route_network_test", ROOT / "route_network.py")
route_module = importlib.util.module_from_spec(route_spec)
sys.modules[route_spec.name] = route_module
route_spec.loader.exec_module(route_module)
route_module.in_any_station_yard_zone = lambda p: any(
    abs(float(p) - station) <= config.STATION_YARD_RADIUS_M
    for station in config.STATION_POSITIONS_M)
route_module._base_line_offset_at = lambda p: config.MAIN_UP_X
route_module._base_opposing_line_offset_at = lambda p: config.MAIN_DOWN_X
route_module._clamp = lambda value, low, high: max(low, min(high, value))


def assert_close(a, b, tol=1e-5):
    assert abs(a - b) <= tol, (a, b)


def _simulate_direction(direction):
    """Accelerate and service-brake an eight-vehicle consist in either direction."""
    curve = lambda p: 0.00005 * (p - 1000.0) ** 2
    route = module._build_arc_map(f"route-{direction}", direction, curve, (direction,))
    state = module._initial_consist_state(f"train-{direction}", 1000.0, direction, 36.0, route)
    progress = 1000.0
    speed_m_s = 10.0
    max_gap = 0.0
    min_gap = float("inf")
    max_force = 0.0

    # Controlled acceleration: 0.4 m/s² for ten seconds.
    for _ in range(1200):
        dt = 1.0 / 120.0
        accel = 0.4
        next_speed = speed_m_s + accel * dt
        ds = 0.5 * (speed_m_s + next_speed) * dt
        progress += direction * ds
        module._advance_consist(state, route, progress, next_speed * 3.6,
                                accel * 3.6, 0.0, 0.0, dt)
        forces, gaps = module._coupler_forces(state)
        max_gap = max(max_gap, max(gaps))
        min_gap = min(min_gap, min(gaps))
        max_force = max(max_force, max(abs(force) for force in forces))
        speed_m_s = next_speed

    # Service braking at 0.85 m/s² to a complete stop.
    braking_steps = 0
    while speed_m_s > 1e-8 and braking_steps < 5000:
        dt = 1.0 / 120.0
        next_speed = max(0.0, speed_m_s - 0.85 * dt)
        ds = 0.5 * (speed_m_s + next_speed) * dt
        progress += direction * ds
        module._advance_consist(state, route, progress, next_speed * 3.6,
                                -0.85 * 3.6, 1.0, 0.0, dt)
        forces, gaps = module._coupler_forces(state)
        max_gap = max(max_gap, max(gaps))
        min_gap = min(min_gap, min(gaps))
        max_force = max(max_force, max(abs(force) for force in forces))
        speed_m_s = next_speed
        braking_steps += 1

    return state, route, progress, min_gap, max_gap, max_force


def main():
    # Arc-length mapping round trip.
    curve = lambda p: 0.00005 * (p - 1000.0) ** 2
    route = module._build_arc_map("roundtrip", 1, curve, ("roundtrip",))
    for p in (100.0, 1000.0, 6500.0, 12000.0):
        s = module._arc_at(route, p)
        assert_close(module._chainage_at(route, s), p, 1e-4)

    # Nominal physical consist spacing and model count.
    state = module._initial_consist_state("spacing", 1000.0, 1, 36.0, route)
    initial_forces, initial_gaps = module._coupler_forces(state)
    assert len(state["vehicles"]) == 8
    assert len(initial_gaps) == 7
    assert all(abs(gap - 0.32) < 1e-6 for gap in initial_gaps)
    assert all(abs(force) < 1e-3 for force in initial_forces)

    # Full forward and reverse acceleration/braking regression.
    for direction in (1, -1):
        result, rmap, progress, min_gap, max_gap, max_force = _simulate_direction(direction)
        forces, gaps = module._coupler_forces(result)
        assert all(math.isfinite(v) for v in forces + gaps)
        assert min_gap > 0.28, (direction, min_gap)
        assert max_gap < 0.42, (direction, max_gap)
        assert max_force < 300000.0, (direction, max_force)
        assert max(result["vehicles"][i]["speed_m_s"] for i in range(1, 8)) < 0.08
        assert max(abs(v["speed_m_s"]) for v in result["vehicles"]) < 0.08

        # In UP service, the loco is ahead in chainage. In DOWN service the
        # leading locomotive has lower chainage than all trailing coaches.
        chainages = [module._travel_s_to_chainage(rmap, v["s_m"], direction)
                     for v in result["vehicles"]]
        if direction > 0:
            assert all(chainages[i] > chainages[i + 1] for i in range(7))
        else:
            assert all(chainages[i] < chainages[i + 1] for i in range(7))

    # The renderer receives per-vehicle, per-bogie and per-wheelset poses.
    render_data = module.get_consist_render_data("render-test", 1000.0, 1, curve, 1000.0)
    assert len(render_data["vehicles"]) == 8
    assert len(render_data["gangways"]) == 7
    for vehicle in render_data["vehicles"]:
        assert len(vehicle["bogies"]) == 2
        assert all(len(bogie["wheelsets"]) == 2 for bogie in vehicle["bogies"])
        assert_close(vehicle["wheel_center_y"] - vehicle["wheel_radius_m"], config.RAIL_TOP_Y)
        for bogie in vehicle["bogies"]:
            for wheelset in bogie["wheelsets"]:
                assert math.isfinite(wheelset["yaw_deg"])
    assert all(gangway["gap_m"] > 0.0 for gangway in render_data["gangways"])

    # A selected player turnout must never leak into an AI train without an
    # explicit route_points_ids selection.
    config.BUILDER_POINTS_ROUTE_SELECTION = {"P01": True}
    config.BUILDER_ITEMS = [{
        "type": "points", "style": "curve", "points_id": "P01",
        "p0": [0.0, 1000.0], "p1": [-4.6, 1400.0]
    }]
    player_signature = module._route_signature(1, None)
    ai_main_signature = module._route_signature(-1, {"direction": -1, "route_points_ids": []})
    ai_branch_signature = module._route_signature(-1, {"direction": -1, "route_points_ids": ["P01"]})
    assert player_signature != ai_main_signature
    assert ai_main_signature != ai_branch_signature

    # Saved BUILD36 P01 is rejected because its radius is too tight and the
    # endpoint is not joined to the saved custom track segment.
    invalid_point = {
        "type": "points", "style": "curve", "points_id": "P01",
        "p0": [0.0, 1227.996914856328],
        "p1": [-23.440506583136614, 1299.0],
    }
    invalid_track = {"type": "track", "style": "straight",
                     "p0": [-15.5, 1299.0], "p1": [-107.75, 1299.0]}
    config.BUILDER_ITEMS = [invalid_point, invalid_track]
    route_module.BUILDER_ITEMS = config.BUILDER_ITEMS
    config.POINTS_VALIDATION_CACHE.clear()
    invalid_report = route_module.point_geometry_report(invalid_point)
    assert invalid_report["min_radius_m"] < 50.0
    assert not invalid_report["valid"]
    config.BUILDER_POINTS_ROUTE_SELECTION = {"P01": True}
    route_module.BUILDER_POINTS_ROUTE_SELECTION = config.BUILDER_POINTS_ROUTE_SELECTION
    assert route_module.route_offset_at(1250.0, 1, None) == config.MAIN_UP_X

    # A long, connected station-yard turnout is admissible and is evaluated as
    # a smooth curve, not as a straight chord.
    valid_point = {"type": "points", "style": "curve", "points_id": "P02",
                   "p0": [0.0, 5200.0], "p1": [8.8, 6000.0]}
    config.BUILDER_ITEMS = [valid_point]
    route_module.BUILDER_ITEMS = config.BUILDER_ITEMS
    config.POINTS_VALIDATION_CACHE.clear()
    valid_report = route_module.point_geometry_report(valid_point)
    assert valid_report["valid"], valid_report
    curve_x = route_module.route_offset_at(5600.0, 1, ["P02"])
    assert 0.0 < curve_x < 8.8

    print("PASS: arc-length, consist spacing, forward/reverse dynamics and braking, bogie/wheelset poses, AI route isolation, and turnout geometry validation")


if __name__ == "__main__":
    main()
