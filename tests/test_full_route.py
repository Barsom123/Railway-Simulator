"""Drive the real V9 simulation, including signals and road crossings."""
import random
import sys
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



def _track(x0, m0, x1, m1):
    return {"type": "track", "style": "curve", "p0": [x0, m0], "p1": [x1, m1]}


def test_branch_connections():
    runtime = run._RUNTIME
    load_fixture()
    saved = runtime["BUILDER_ITEMS"]
    assert run.branch_end_at() == 7593.0
    records = run._player_route_signal_records("P02", 7200.0)
    assert max(r["pos_m"] for r in records) == 7593.0
    assert records[-1]["end_target"]
    assert run._custom_route_signal_aspect("P02", records, len(records) - 1) == "red"

    # Same lateral position across a gap is insufficient to prove a connection.
    with patch.dict(runtime, {"BUILDER_ITEMS": saved + [_track(125.0, 7605.0, 0.0, 8350.0)]}):
        assert run.branch_end_at() == 7593.0

    # A branch exit can join the middle of a continuing custom track.
    with patch.dict(runtime, {"BUILDER_ITEMS": saved + [_track(125.0, 7550.0, 125.0, 7800.0)]}):
        assert run.branch_end_at() == 7800.0
        assert run._player_custom_route_context(7700.0) == "P02"

    departing = {"type": "points", "points_id": "P03", "style": "curve",
                 "p0": [125.0, 7700.0], "p1": [0.0, 8725.0]}
    branches = saved + [_track(125.0, 7550.0, 125.0, 7800.0), departing]
    with patch.dict(runtime, {"BUILDER_ITEMS": branches}):
        assert run.branch_end_at() == 7800.0
        assert run.branch_end_at(1, ("P02", "P03")) is None
        assert 0.0 < run.route_offset_at(8250.0, 1, ("P02", "P03")) < 125.0
        assert run.route_offset_at(8750.0, 1, ("P02", "P03")) == run.MAIN_UP_X


def test_overspeed_cannot_pass_branch_end():
    runtime = run._RUNTIME
    load_fixture()
    run.reset_all()
    stop = run._branch_stop_position(run.branch_end_at(), 1)
    with (patch.dict(runtime, {"progress_m": stop - 0.1, "speed": 80.0,
                               "next_stop_index": 2}),
          patch.object(run.glfw, "get_time", return_value=0.0)):
        run.sim_step(0.02, True, False)
        assert runtime["progress_m"] == stop and runtime["speed"] == 0.0
        assert runtime["stopped_at"] is None


def _drive(layout, selection, *, extend_branch=False):
    """Advance with the application cadence for motion, signals and crossings."""
    runtime = run._RUNTIME
    dt = 1 / 60
    clock = 0.0
    player_stops = []
    ai_stops = []
    first_ai = None
    rest_frames = 0
    branch_hold = None
    endpoint = 7593.0
    random.seed(21)
    with (patch.dict(runtime, {"BUILDER_ITEMS": list(layout),
                               "BUILDER_POINTS_ROUTE_SELECTION": dict(selection)}),
          patch.object(run.glfw, "get_time", new=lambda: clock)):
        run.reset_all()
        for frame in range(60 * 1200):
            clock += dt
            run.sim_step(dt, True, False)
            run.update_oncoming_train(dt)
            run.update_all_consist_dynamics(dt)
            if frame % 2 == 0:
                run.update_bridges(dt * 2)
            if frame % 12 == 0:
                run.update_signals(dt * 12)
            if runtime["stopped_at"] and runtime["stopped_at"] not in player_stops:
                player_stops.append(runtime["stopped_at"])
            if first_ai is None and runtime["AI_FLEET"]:
                first_ai = runtime["AI_FLEET"][0]
            if first_ai is not None and first_ai["state"] == "dwell":
                stop = first_ai["current_stop_index"]
                if stop not in ai_stops:
                    ai_stops.append(stop)
            if extend_branch and branch_hold is None:
                nose = run._front_position_m(runtime["progress_m"], 1)
                assert nose <= endpoint - run.BRANCH_END_CLEARANCE_M + 1e-8
                terminal = (endpoint - 4.0 <= nose and runtime["speed"] < 0.03
                            and runtime["limit_label"] == "END OF BRANCH")
                rest_frames = rest_frames + 1 if terminal else 0
                if rest_frames == 120:
                    branch_hold = (clock, nose)
                    runtime["BUILDER_ITEMS"].append(_track(125.0, 7593.0, 0.0, 8500.0))
                    assert run.branch_end_at() is None
            if player_stops == [1, 2] and ai_stops == [0, 1, 2]:
                assert runtime["speed"] == 0.0
                assert runtime["progress_m"] == run.GIZA_DIST_M + run.STOP_OFFSET_M
                assert first_ai["progress_m"] == first_ai["stops"][-1][1]
                assert not extend_branch or branch_hold is not None
                print(f"PASS full route: player Ramses–Bashtil–Giza, "
                      f"{first_ai['train_id']} Giza–Bashtil–Ramses ({clock:.1f} s)")
                if branch_hold is not None:
                    print(f"PASS saved P02: held at nose chainage {branch_hold[1]:.2f} m "
                          f"at {branch_hold[0]:.1f} s, then rejoined and reached Giza")
                return
        raise AssertionError((clock, runtime["progress_m"], runtime["speed"],
                              runtime["limit_label"], player_stops, ai_stops, branch_hold,
                              first_ai and (first_ai["progress_m"], first_ai["speed_kmh"])))


def test_full_mainline():
    load_fixture()
    _drive(run._RUNTIME["BUILDER_ITEMS"], {})


def test_full_branch_and_rejoin():
    load_fixture()
    _drive(run._RUNTIME["BUILDER_ITEMS"], run._RUNTIME["BUILDER_POINTS_ROUTE_SELECTION"],
           extend_branch=True)


def test_reverse_service_branch_end():
    runtime = run._RUNTIME
    point = {"type": "points", "points_id": "R01", "style": "curve",
             "p0": [13.0, 10700.0], "p1": [run.MAIN_DOWN_X, 11030.0]}
    with patch.dict(runtime, {"BUILDER_ITEMS": [point, _track(24.0, 10300.0, 13.0, 10700.0)],
                              "BUILDER_POINTS_ROUTE_SELECTION": {}}):
        run.reset_all()
        fixture = dict(run.TRAIN_SERVICE_TIMETABLE[0], route_points_ids=("R01",))
        train = run._new_service_train(fixture, 1)
        assert run.branch_end_at(-1, ("R01",)) == 10300.0
        runtime["AI_FLEET"][:] = [train]
        train.update(state="running", progress_m=11300.0, speed_kmh=45.0, door_fraction=0.0)
        for frame in range(60 * 150):
            if frame % 2 == 0:
                run.update_bridges(1 / 30)
            run._update_one_service_train(train, 1 / 60)
            nose = run._front_position_m(train["progress_m"], -1)
            assert nose >= 10300.0 + run.BRANCH_END_CLEARANCE_M - 1e-8
        assert 10302.0 <= nose <= 10304.0, (nose, train["speed_kmh"])
        assert train["speed_kmh"] < 0.03 and train["state"] == "running"
        print(f"PASS DOWN timetable branch: held at nose chainage {nose:.2f} m")


if __name__ == "__main__":
    test_branch_connections()
    test_overspeed_cannot_pass_branch_end()
    test_reverse_service_branch_end()
    test_full_mainline()
    test_full_branch_and_rejoin()
