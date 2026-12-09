"""Egypt Railway V9 modular launcher.

Run with: python run.py
All component modules live in this same folder next to config_runtime.py.
"""
import builtins
import types
from functools import lru_cache
from pathlib import Path
import config_runtime
import vehicle_assets
import graphics_pipeline
import drawing_primitives
import world_rendering
import signalling_atp
import audio_input
import train_dynamics
import consist_dynamics
import camera_controls
import train_rendering
import traffic_bridges
import hud
import controls
import builder_editor
import builder_view
import builder_city
import builder_bridges
import station_builder
import track_geometry
import route_network
import application


# The original V9 is stateful: all simulation globals must be the same objects in
# every subsystem. Bind imported functions/classes to this one namespace explicitly.
_RUNTIME = dict(vars(config_runtime))
_RUNTIME["__builtins__"] = builtins.__dict__
_RUNTIME["__name__"] = "__main__"
_RUNTIME["__file__"] = str(Path(__file__).resolve())
_COMPONENTS = (
    vehicle_assets,
    graphics_pipeline,
    drawing_primitives,
    world_rendering,
    signalling_atp,
    audio_input,
    train_dynamics,
    consist_dynamics,
    camera_controls,
    train_rendering,
    traffic_bridges,
    hud,
    controls,
    builder_editor,
    builder_view,
    builder_city,
    builder_bridges,
    station_builder,
    track_geometry,
    route_network,
    application,
)

def _shared_function(function):
    rebound = types.FunctionType(
        function.__code__, _RUNTIME, function.__name__,
        function.__defaults__, function.__closure__)
    rebound.__kwdefaults__ = function.__kwdefaults__
    rebound.__annotations__ = dict(getattr(function, "__annotations__", {}))
    rebound.__dict__.update(getattr(function, "__dict__", {}))
    rebound.__module__ = "__main__"
    return rebound

for _module in _COMPONENTS:
    for _name, _value in tuple(vars(_module).items()):
        if isinstance(_value, types.FunctionType) and _value.__module__ == _module.__name__:
            _RUNTIME[_name] = _shared_function(_value)
        elif (
            callable(_value)
            and getattr(_value, "__module__", None) == _module.__name__
            and hasattr(_value, "__wrapped__")
            and hasattr(_value, "cache_parameters")
        ):
            _cache_options = _value.cache_parameters()
            _RUNTIME[_name] = lru_cache(
                maxsize=_cache_options["maxsize"],
                typed=_cache_options["typed"]
            )(_shared_function(_value.__wrapped__))
        elif isinstance(_value, type) and _value.__module__ == _module.__name__:
            # Rebind methods too; methods resolve globals from the shared runtime.
            for _member_name, _member in tuple(vars(_value).items()):
                if isinstance(_member, types.FunctionType):
                    setattr(_value, _member_name, _shared_function(_member))
            _value.__module__ = "__main__"
            _RUNTIME[_name] = _value

# Expose the same globals to each component for debugging/introspection. The
# function objects already use _RUNTIME as __globals__, so writes remain shared.
for _module in _COMPONENTS:
    _module.__dict__.update(_RUNTIME)
config_runtime.__dict__.update(_RUNTIME)

# Export the runtime for simple inspection and backward-compatible helpers.
globals().update({k: v for k, v in _RUNTIME.items() if not k.startswith("__")})
_SIMULATOR_MAIN = _RUNTIME["main"]


def run():
    try:
        _SIMULATOR_MAIN()
    except Exception as exc:
        print("\nSimulation error:", exc)
        import traceback
        traceback.print_exc()
        try:
            input("Press Enter to close...")
        except EOFError:
            pass


if __name__ == "__main__":
    run()
