"""Regression: coaches must remain coupled while chainage crosses a lateral branch."""
import importlib.util
import math
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
base = runpy.run_path(str(ROOT / "tests" / "test_consist_physics.py"))
consist = base["module"]
config = base["config"]

# Add only the constants used by the shared target-speed integrator.
config.MAX_SPEED_KMH = 220.0
config.BRIDGE_SOUND_RANGE_M = 100.0
config.WHEEL_CIRCUMFERENCE = 2.0 * math.pi * 0.39
config.AI_SERVICE_ACCEL_KMH_S = 1.5
config._clamp = lambda value, lo, hi: max(lo, min(hi, value))

spec = importlib.util.spec_from_file_location("train_dynamics_branch_test", ROOT / "train_dynamics.py")
train_dynamics = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = train_dynamics
spec.loader.exec_module(train_dynamics)
train_dynamics._clamp = config._clamp


def quintic(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (10.0 + t * (-15.0 + 6.0 * t))


def run_direction(direction):
    start, end = 1228.0, 1299.0
    offset = lambda p: -23.44 * quintic((float(p) - start) / (end - start))
    route = consist._build_arc_map(f"branch-{direction}", direction, offset, ("branch", direction))
    initial_progress = start if direction > 0 else end
    motion = {
        "progress_m": initial_progress,
        "speed_kmh": 80.0,
        "train_accel_kmh_s": 0.0,
        "wheel_rotation_deg": 0.0,
    }
    state = consist._initial_consist_state(
        f"branch-consist-{direction}", initial_progress, direction, 80.0, route)
    min_gap = 0.32
    max_gap = 0.32
    max_force = 0.0

    for _ in range(2400):
        dt = 1.0 / 120.0
        metric = consist.route_metric_from_offset(motion["progress_m"], offset)
        train_dynamics.integrate_train_motion(
            motion, dt, direction=direction, target_speed_kmh=80.0,
            force_model={"max_speed_kmh": 220.0, "route_metric": metric})
        consist._advance_consist(
            state, route, motion["progress_m"], motion["speed_kmh"],
            motion.get("train_accel_kmh_s", 0.0), 0.0, 0.0, dt)
        forces, gaps = consist._coupler_forces(state)
        min_gap = min(min_gap, min(gaps))
        max_gap = max(max_gap, max(gaps))
        max_force = max(max_force, max(abs(force) for force in forces))

    assert min_gap > 0.28, (direction, min_gap)
    assert max_gap < 0.46, (direction, max_gap)
    assert max_force < 450000.0, (direction, max_force)
    vehicle_speeds = [vehicle["speed_m_s"] for vehicle in state["vehicles"]]
    assert max(vehicle_speeds) - min(vehicle_speeds) < 0.10, (direction, vehicle_speeds)
    return min_gap, max_gap, max_force


def main():
    # Correct arc length uses X in metres while longitudinal chainage is also metres.
    start, end = 1228.0, 1299.0
    offset = lambda p: -23.44 * quintic((float(p) - start) / (end - start))
    route = consist._build_arc_map("arc-unit-check", 1, offset, ("arc-units",))
    chainage_length = end - start
    actual_path_length = consist._arc_at(route, end) - consist._arc_at(route, start)
    samples = 10000
    expected = 0.0
    previous_x = offset(start)
    previous_p = start
    for i in range(1, samples + 1):
        p = start + chainage_length * i / samples
        x = offset(p)
        expected += math.hypot(p - previous_p, x - previous_x)
        previous_x, previous_p = x, p
    assert abs(actual_path_length - expected) < 0.02, (actual_path_length, expected)

    for direction in (1, -1):
        min_gap, max_gap, max_force = run_direction(direction)
        print(f"PASS direction={direction:+d}: coupler gap {min_gap:.3f}..{max_gap:.3f} m, peak force {max_force/1000:.1f} kN")


if __name__ == "__main__":
    main()
