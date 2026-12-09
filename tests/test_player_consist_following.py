"""Regression for V9 player locomotive/coach coupling under real traction and brakes."""
import runpy
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ns = runpy.run_path(str(ROOT / "tests" / "test_consist_physics.py"))
m = ns["module"]
cfg = ns["config"]

def step_train(state, route, progress, speed_kmh, accel_kmh_s, dt, brake=0.0, emergency=0.0):
    m._advance_consist(state, route, progress, speed_kmh, accel_kmh_s, brake, emergency, dt)
    forces, gaps = m._coupler_forces(state)
    assert all(math.isfinite(v) for v in forces + gaps)
    return forces, gaps

def main():
    route = m._build_arc_map("player-following", 1, lambda p: 0.00002 * (p - 1000.0) ** 2, ("test",))
    state = m._initial_consist_state("player-following", 1000.0, 1, 0.0, route)
    progress, speed, accel = 1000.0, 0.0, 0.0
    max_gap, min_gap, max_force = 0.32, 0.32, 0.0

    # Accelerate using V9 throttle curve, with drawbar-force cap.
    for _ in range(12000):
        dt = 1.0 / 120.0
        limits = m.player_consist_force_model(speed)
        d = limits["davis_resistance"]
        v_track = speed / 3.6 * cfg.SPEED_DISTANCE_SCALE
        drag = ((d["a_n"] + d["b_ns_m"] * v_track + d["c_ns2_m2"] * v_track * v_track)
                / d["mass_kg"] * 3.6 / cfg.SPEED_DISTANCE_SCALE)
        traction = 10.5 * max(0.05, 1.0 - speed / 280.0)
        target = min(traction - drag, limits["max_net_accel_kmh_s"])
        accel += max(-42.0 * dt, min(42.0 * dt, target - accel))
        accel = min(accel, limits["max_net_accel_kmh_s"])
        new_speed = min(220.0, max(0.0, speed + accel * dt))
        ds = 0.5 * (speed + new_speed) / 3.6 * cfg.SPEED_DISTANCE_SCALE * dt
        progress += ds
        forces, gaps = step_train(state, route, progress, new_speed, accel, dt)
        max_gap = max(max_gap, max(gaps))
        min_gap = min(min_gap, min(gaps))
        max_force = max(max_force, max(abs(v) for v in forces))
        speed = new_speed
        if speed >= 120.0:
            break

    # Service brake at the same 0.85 m/s^2 declared in rolling_stock_v9.json.
    service_rate = limits["service_brake_kmh_s"]
    for _ in range(6000):
        dt = 1.0 / 120.0
        new_speed = max(0.0, speed - service_rate * dt)
        ds = 0.5 * (speed + new_speed) / 3.6 * cfg.SPEED_DISTANCE_SCALE * dt
        progress += ds
        forces, gaps = step_train(state, route, progress, new_speed, -service_rate, dt, brake=1.0)
        max_gap = max(max_gap, max(gaps))
        min_gap = min(min_gap, min(gaps))
        max_force = max(max_force, max(abs(v) for v in forces))
        speed = new_speed
        if speed <= 1e-4:
            break

    assert max_gap <= 0.38 + 1e-6, max_gap
    assert min_gap > 0.28, min_gap
    assert max_force < 450000.0, max_force
    assert max(abs(v["speed_m_s"]) for v in state["vehicles"]) < 0.04

    # The rendered body shells follow physical lengths and gangways remain short.
    render = m.get_consist_render_data("player-following-render", progress, 1,
                                       lambda p: 0.00002 * (p - 1000.0) ** 2, progress)
    assert len(render["vehicles"]) == 8
    assert len(render["gangways"]) == 7
    for vehicle in render["vehicles"]:
        assert 1.0 <= vehicle["body_scale_z"] <= 1.10
    for gangway in render["gangways"]:
        assert gangway["gap_scene"] <= 0.12 + 1e-8
        assert gangway["gap_scene"] >= 0.084 - 1e-8

    print(f"PASS: player consist remains connected; gap={min_gap:.3f}..{max_gap:.3f} m, peak drawbar={max_force/1000:.1f} kN")

if __name__ == "__main__":
    main()
