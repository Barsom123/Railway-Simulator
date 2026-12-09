"""Shared V9 simulator configuration and runtime state.

All original top-level imports and state/config assignments are kept here in their
original order. Component modules import these names, while run.py binds component
functions to one explicit shared runtime namespace.
"""
import math

import gc

import random

import threading

import traceback

import struct

import json

from functools import lru_cache

from pathlib import Path

import pywavefront

import glfw

import numpy as np

import OpenGL

OpenGL.ERROR_CHECKING = False

OpenGL.ERROR_LOGGING = False

OpenGL.FULL_LOGGING = False

from OpenGL.GL import *

from OpenGL.GLU import *

from PIL import Image, ImageDraw, ImageFont

import warnings

try:
    import pygame
    AUDIO_OK = True
except Exception:
    AUDIO_OK = False

W, H = 1366, 768

TITLE = "EGYPT RAILWAY | DIESEL TRAIN SIMULATOR"

BUILD_ID = "V4: 3D Railway Builder and rendering improvements"
DAY_SKY_COLOR = (0.43, 0.55, 0.68)

VSYNC_ENABLED = False  # Set True to synchronize to the monitor; False favors maximum FPS.

ROOT = Path(__file__).resolve().parent

ASSETS = ROOT / "assets"

train_z = 0.0

progress_m = 0.0

speed = 0.0

stopped_at = None

next_stop_index = 1

map_visible = False

MAP_TEXTURE = None

engine_channel = None

wheel_channel = None

wheel_sound_bank = {}

wheel_sound_band = None

wheel_rotation = 0.0

camera_mode = 0

camera_yaw = 0.0

camera_pitch = 0.0

camera_dragging = False

mouse_last_x = 0.0

mouse_last_y = 0.0

MOUSE_SENSITIVITY = 0.15

CAMERA_PITCH_LIMIT = 75.0

paused = False

night_mode = False

horn = None

engine = None

quadric = None

last_time = 0.0

SCENE_METERS_PER_UNIT = 5.0

SCENERY_LOOP_LENGTH = 144.0

MAX_SPEED_KMH = 220.0

FULL_ROUTE_SECONDS = 180.0

RAMSES_DIST_M = 0.0

BASHTIL_DIST_M = 5934.0

GIZA_DIST_M = 13000.0

STATION_POSITIONS_M = (RAMSES_DIST_M, BASHTIL_DIST_M, GIZA_DIST_M)

STATION_YARD_RADIUS_M = 1000.0

SPEED_DISTANCE_SCALE = (GIZA_DIST_M / FULL_ROUTE_SECONDS) / (MAX_SPEED_KMH / 3.6)

BRIDGE_POSITIONS_M = (1250.0, 3300.0, 7400.0, 9800.0, 11600.0)

BRIDGE_LENGTH_M = 120.0

BRIDGE_SOUND_RANGE_M = 100.0

AI_BRIDGE_AUDIO_AUDIBLE_RANGE_M = 320.0  # AI bridge noise fades out beyond this player/train clearance

AI_TRAIN_HORN_AUDIBLE_RANGE_M = 260.0

# Physical envelope from the original V9 rolling-stock meshes (metres / scene units).
# The loco nose is 2.63 scene units ahead; seven coaches are placed from vehicle
# lengths plus 0.32 m drawgear gaps rather than hand-tuned 5.65-unit spacing.
TRAIN_FRONT_Z = -2.63

_V9_LOCO_LENGTH_M = 24.15
_V9_COACH_LENGTH_M = 23.75
_V9_COUPLER_GAP_M = 0.32
_V9_FIRST_COACH_OFFSET_M = 0.5 * _V9_LOCO_LENGTH_M + _V9_COUPLER_GAP_M + 0.5 * _V9_COACH_LENGTH_M
_V9_COACH_PITCH_M = _V9_COACH_LENGTH_M + _V9_COUPLER_GAP_M

TRAIN_REAR_Z = (_V9_FIRST_COACH_OFFSET_M + 6 * _V9_COACH_PITCH_M + 0.5 * _V9_COACH_LENGTH_M) / SCENE_METERS_PER_UNIT

BRIDGE_DECK_LENGTH = 24.0

BRIDGE_ROAD_Z_OFFSET = -17.4

ROAD_BRIDGE_RAMP = 3.4

ROAD_BRIDGE_Y = 0.14

ROAD_GROUND_Y = 0.05

BRIDGE_CAR_STOP_X = -9.4

BRIDGE_CAR_CLEAR_X = 3.3

CAR_CRUISE_SPEED = 11.0

CAR_ACCEL = 5.0

CAR_BRAKE = 9.0

CAR_GAP = 1.2

CAR_SPAWN_X = -26.0

CAR_EXIT_X = 40.0

TRACK_Z_MIN = -440.0

TRACK_Z_MAX = 60.0

TRACK_Z_CENTER = (TRACK_Z_MIN + TRACK_Z_MAX) / 2.0

TRACK_Z_LENGTH = TRACK_Z_MAX - TRACK_Z_MIN

BALLAST_TOP_Y = 0.27

TRACK_TILE_LENGTH = 6.0

TRACK_TILE_WIDTH = 4.6

VISIBLE_Z_MIN, VISIBLE_Z_MAX = -300.0, 90.0

# Egyptian standard gauge: 1435 mm total track gauge.
WHEEL_TRACK_X = 1.435 * 0.5

# The visual rail-head top is .3475 m; running-gear wheels are positioned tangent to it.
RAIL_TOP_Y = 0.31 + 0.075 * 0.5
WHEEL_CIRCUMFERENCE = 2.0 * math.pi * 0.52

# Builder turnouts are validated before a train may route onto them.
POINTS_MIN_RADIUS_MAINLINE_M = 500.0
POINTS_MIN_RADIUS_YARD_M = 120.0
POINTS_CONNECTION_TOLERANCE_M = 2.2
BUILDER_CHAINAGE_JOIN_TOLERANCE_M = 1.0
BRANCH_END_CLEARANCE_M = 2.0
POINTS_VALIDATION_CACHE = {}

bridge_cars = []

MAIN_UP_X = 0.0

MAIN_DOWN_X = -4.6

SECOND_TRACK_X = MAIN_DOWN_X

RIVER_VISIBLE_M = 800.0

ROAD_Y = 0.14

CROSSING_SURFACE_Y = 0.285

CROSSING_HALF = 3.4

GATE_IN_X, GATE_OUT_X = -8.8, 4.3

GATE_UP_DEG = 82.0

STREET_R, SIDEWALK_R, FACE_R = (18.0, 23.0), (23.0, 25.0), 25.0

STREET_L, SIDEWALK_L, FACE_L = (-23.0, -18.0), (-25.0, -23.0), -27.0

PALM_X_R, PALM_X_L = 24.0, -24.0

LAMP_X_R, LAMP_X_L = 24.6, -24.6

FLOOR_H = 2.4

BAY_W = 4.8

BUILDING_DEPTH = 4.4

BUILDING_STYLES = (
    {"width": 5.0, "wall": (0.90, 0.84, 0.70)},
    {"width": 4.4, "wall": (0.88, 0.74, 0.55)},
    {"width": 6.0, "wall": (0.84, 0.84, 0.82)},
    {"width": 4.8, "wall": (0.90, 0.78, 0.74)},
)

STEEL_COLOURS = ((0.36, 0.41, 0.46), (0.30, 0.42, 0.34), (0.47, 0.35, 0.30), (0.40, 0.40, 0.44))

CROSSING_STOP_CLEARANCE = 8.0  # clear distance from the vehicle front to the gate arm

STOP_U_POS, STOP_U_NEG = (GATE_IN_X - CROSSING_STOP_CLEARANCE), -(GATE_OUT_X + CROSSING_STOP_CLEARANCE)

CAR_EXIT_U, CAR_SPAWN_U = 40.0, -26.0

CROSSING_ACTIVE_M = 1500.0

BRIDGES = []
PLACED_BRIDGE_SIGNATURE = None
PLACED_BRIDGE_STATES = {}
PLACED_BRIDGE_ROAD_LISTS = {}
PLACED_BRIDGE_DECK_LISTS = {}

TRACTION_KMH_PER_SEC = 10.5

TRACTION_FADE_KMH = 280.0

ROLLING_RESIST = 0.18

AERO_RESIST = 3.4

SERVICE_BRAKE_KMH_PER_SEC = 0.85 * 3.6 / SPEED_DISTANCE_SCALE  # 0.85 m/s^2 consist service brake

EMERGENCY_BRAKE_KMH_PER_SEC = 1.15 * 3.6 / SPEED_DISTANCE_SCALE  # 1.15 m/s^2 consist emergency brake

THROTTLE_UP, THROTTLE_DOWN = 0.55, 1.6

BRAKE_APPLY, BRAKE_RELEASE = 0.85, 0.65

EB_APPLY, EB_RELEASE = 2.4, 0.45

TRAIN_JERK_KMH_PER_S2 = 2.0            # gradual traction/brake force build-up to reduce drawgear shocks

ATP_DESIGN_KMH_PER_SEC = 9.5

BRAKE_REACTION_S = 1.2

ATP_EMERGENCY_OVERSPEED = 14.0

STATION_CREEP_KMH = 4.0

BASHTIL_DWELL_S = 15.0

TRAIN_LENGTH_M = (TRAIN_REAR_Z - TRAIN_FRONT_Z) * SCENE_METERS_PER_UNIT

STOP_OFFSET_M = (TRAIN_FRONT_Z + TRAIN_REAR_Z) / 2.0 * SCENE_METERS_PER_UNIT

START_PROGRESS_M = STOP_OFFSET_M

SPEED_ZONES = (
    [(d - 150.0, d + 60.0, 100.0, "BRIDGE") for d in BRIDGE_POSITIONS_M]
    + [(0.0, 450.0, 90.0, "STATION"),
       (5900.0, 6400.0, 90.0, "STATION"),
       (12300.0, 13000.0, 80.0, "STATION")]
)

throttle = 0.0

brake_level = 0.0

eb_level = 0.0

eb_latched = False

train_accel = 0.0

dwell_left = 0.0

limit_kmh = 220.0

limit_label = "LINE"

engine_rpm = 450.0

vib_y = vib_vy = vib_r = vib_vr = vib_lat = vib_vlat = 0.0

vib_joint = -1

CAMERA_MODES = 5

bridge_cam_enabled = True

bridge_cam_blend = 0.0

bridge_cam_bridge = None

bridge_cam_z = 0.0

bridge_cam_follow_ai = False

CAB_EYE = (0.40, 1.95, -1.10)
CAB_YAW_LIMIT = 75.0
CAB_PITCH_LIMIT = 40.0
LOCO_MESH_HEIGHT = 0.32
LOCO_LAMP_X = 0.86
LOCO_LAMP_Y = 1.55
LOCO_LAMP_Z = 2.34
LOCO_BEAM_DROP = 0.12

AMBIENT_LANES = (
    (19.3, 21.6), (-21.6, -19.3)
)
URBAN_SECTIONS = ((0.0, 3800.0), (4510.0, 8050.0), (9500.0, 13000.0))
MAINLINE_BENDS = ((3500.0, 3950.0, 4450.0, -11.0),
                  (8820.0, 9135.0, 9450.0, 14.0),
                  (10100.0, 10550.0, 11100.0, -10.0))
BUILDER_STATION_DRAFT = None
CUSTOM_STATION_STOP = None
CUSTOM_STATIONS_SERVED = set()

ambient_cars = []
AMBIENT_CROSSING_GATES = {}
AMBIENT_GATE_OFFSET_M = 2.0
AMBIENT_GATE_STOP_M = 16.0

AI_SERVICE_LINE_SPEED_KMH = 130.0

AI_SERVICE_YARD_SPEED_KMH = 40.0

AI_SERVICE_ACCEL_KMH_S = 1.5

AI_SERVICE_BRAKE_KMH_S = 0.85 * 3.6 / SPEED_DISTANCE_SCALE

AI_SERVICE_STOPS = (
    ("GIZA", max(0.0, GIZA_DIST_M - TRAIN_LENGTH_M * 0.5), 18.0, 5, 4),
    ("BASHTIL", max(0.0, BASHTIL_DIST_M - TRAIN_LENGTH_M * 0.5), 24.0, 6, 5),
    ("RAMSES", 25.0, 30.0, 8, 0),
)

TRAIN_SERVICE_TIMETABLE = [
    {
        "service_id": "D-101",
        "direction": -1,
        "track_group": "DOWN",
        "first_departure_s": 0.0,
        "headway_s": 420.0,
        "line_speed_kmh": AI_SERVICE_LINE_SPEED_KMH,
        "yard_speed_kmh": AI_SERVICE_YARD_SPEED_KMH,
        "accel_kmh_s": AI_SERVICE_ACCEL_KMH_S,
        "brake_kmh_s": AI_SERVICE_BRAKE_KMH_S,
        "stops": AI_SERVICE_STOPS,
        "enabled": True,
    },
]

AI_FLEET = []

SERVICE_CLOCK_S = 0.0

SERVICE_DISPATCH = []

AI_SERVICE_ID = TRAIN_SERVICE_TIMETABLE[0]["service_id"]

AI_SERVICE_HEADWAY_S = TRAIN_SERVICE_TIMETABLE[0]["headway_s"]

oncoming_train_progress = AI_SERVICE_STOPS[0][1]

oncoming_train_speed_kmh = AI_SERVICE_LINE_SPEED_KMH

oncoming_train_current_speed_kmh = 0.0

oncoming_train_active = False

oncoming_train_state = "layover"

oncoming_train_current_stop_index = 0

oncoming_train_next_stop_index = 1

oncoming_train_dwell_left_s = AI_SERVICE_STOPS[0][2]

oncoming_train_dwell_total_s = AI_SERVICE_STOPS[0][2]

oncoming_train_dwell_elapsed_s = 0.0

oncoming_train_door_fraction = 0.0

oncoming_train_alighting = AI_SERVICE_STOPS[0][3]

oncoming_train_boarding = AI_SERVICE_STOPS[0][4]

oncoming_service_clock = 0.0

oncoming_next_departure_s = AI_SERVICE_HEADWAY_S

oncoming_horn_latched = False

LINE_X = (MAIN_UP_X, MAIN_DOWN_X, 8.8, 14.5, -13.0)

LINE_NAMES = (
    "MAIN UP - east running line",
    "MAIN DOWN - west running line",
    "YARD 3 - east siding",
    "YARD 4 - outer east siding",
    "YARD 5 - west siding",
)

LINE_ORDER = (4, 1, 0, 2, 3)

XO_PAIR_OFFSETS = {(0, 2): 0.0, (2, 3): 460.0}

EXIT_PAIR_OFFSETS = {(2, 3): 0.0, (0, 2): 460.0}

ENTRY_TURNOUT_GEOMETRY = (
    (0, 2, 0.0),       # right: MAIN_UP -> east siding for up-direction entry
    (2, 3, 460.0),     # right: inner -> outer siding
    (1, 4, 0.0),       # left: MAIN_DOWN -> west siding for down-direction departure
)

EXIT_TURNOUT_GEOMETRY = (
    (3, 2, 0.0),       # right: outer -> inner siding
    (2, 0, 460.0),     # right: siding -> MAIN_UP for up-direction departure
    (4, 1, 0.0),       # left: west siding -> MAIN_DOWN for down-direction entry
)

XO_STARTS_M = (BASHTIL_DIST_M - 900.0, GIZA_DIST_M - 900.0)

XO_EXIT_STARTS_M = tuple(st + 60.0 for st in STATION_POSITIONS_M)

XO_LENGTH_M = 420.0

XO_BLOCK_END_M = 800.0

XO_LOCK_M = 150.0

XO_SPEED_KMH = 40.0

TRACK_CATALOG = {
    "UP_MAIN": {"index": 0, "x": MAIN_UP_X, "direction": 1, "signal_group": "UP", "speed_kmh": MAX_SPEED_KMH},
    "DOWN_MAIN": {"index": 1, "x": MAIN_DOWN_X, "direction": -1, "signal_group": "DOWN", "speed_kmh": MAX_SPEED_KMH},
    "YARD_EAST_INNER": {"index": 2, "x": LINE_X[2], "direction": 0, "signal_group": "YARD_EAST", "speed_kmh": XO_SPEED_KMH},
    "YARD_EAST_OUTER": {"index": 3, "x": LINE_X[3], "direction": 0, "signal_group": "YARD_EAST", "speed_kmh": XO_SPEED_KMH},
    "YARD_WEST": {"index": 4, "x": LINE_X[4], "direction": 0, "signal_group": "YARD_WEST", "speed_kmh": XO_SPEED_KMH},
}

TRACK_DRAW_PROFILE = {
    "gauge_half_width": WHEEL_TRACK_X,
    "ballast_width": 3.40,
    "sleeper_width": 3.25,
    "sleeper_spacing": 0.12,  # 0.12 scene units × 5 m = 0.60 m physical spacing
    "sleeper_depth": 0.25 / SCENE_METERS_PER_UNIT,
    "rail_web_width": 0.20,
    "rail_web_height": 0.20,
    "rail_head_width": 0.105,
    "rail_head_height": 0.075,
    "chunk_length": 16.0,
}

XO_ROUTES = [0, 0]

points_message = ""

_TRANSITIONS_CACHE_ROUTES = None

_TRANSITIONS_CACHE = ()

_OPPOSING_TRANSITIONS_CACHE = None

BRIDGE_KINDS = ("bridge", "bridge", "tunnel", "bridge", "bridge")

TUNNEL_PORTAL_Z = BRIDGE_DECK_LENGTH / 2.0 + 3.4

SIGNAL_POSITIONS_M = (
    1000.0, 2000.0, 3000.0, 4000.0, 5000.0, 6060.0,
    7000.0, 8000.0, 9000.0, 10000.0, 11000.0, 12000.0
)

SIGNAL_X = 3.35

SIGNAL_DOWN_X = MAIN_DOWN_X - 3.35

SIGNAL_STOP_MARGIN_M = 45.0

SIGNAL_MIN_WARNING_M = 900.0

YELLOW_LIMIT_KMH = 120.0

RED_MANDATORY_STOP_S = 10.0

ATP_KMH_PER_SEC = 44.0

ATP_DESIGN_KMH_PER_SEC = 10.0

SIGNAL_REASONS = (
    "Track maintenance ahead",
    "Train stopped ahead",
    "Signal fault - hold position",
    "Obstruction reported on the line",
    "Level crossing inspection",
    "Points failure - repair crew on site",
    "Passenger emergency at the next station",
)

signal_holds = {}

signal_event_timer = 20.0

atp_active = False

yellow_zone_active = False

yellow_zone_end_m = None

red_stop_signal_idx = None

red_stop_elapsed_s = 0.0

red_stop_satisfied_signals = set()

crossing_light = "green"

crossing_timer = 0.0

gate_in_deg = GATE_UP_DEG

gate_out_deg = GATE_UP_DEG

bridge_sound = None

bridge_channel = None

bridge_was_active = False

RED = (0.62, 0.045, 0.035)

DARK_RED = (0.25, 0.025, 0.02)

GOLD = (0.95, 0.63, 0.13)

BLACK = (0.045, 0.055, 0.065)

STEEL = (0.34, 0.38, 0.42)

GLASS = (0.10, 0.34, 0.48)

TEXTURES = {}

STATION_SIGN_TEXTURES = {}

KM_SIGN_TEXTURES = {}

PEOPLE_TEXTURES = []

SHADER_PROGRAM = None

WHITE_TEXTURE = None

CAR_PALETTE_TEXTURE = None

SHADER_UNIFORMS = {}

CAR_MODELS = {}

CAR_FOLDER = ASSETS / "cars"

CAR_TARGET_LENGTH = {"armor": 5.6, "jeep": 4.2, "van": 5.0}

CAR_FLIP_FACING = {}

_MATERIAL_TEXTURES = {}

_VERTEX_COMPONENT_SIZE = {"T": 2, "N": 3, "C": 3, "V": 3}

VERTEX_SHADER = """#version 330 compatibility
varying vec3 vNormal;
varying vec2 vUV;
varying vec4 vColor;
varying float vDistance;
varying vec3 vViewPos;
void main() {
    vec4 viewPos = gl_ModelViewMatrix * gl_Vertex;
    gl_Position = gl_ProjectionMatrix * viewPos;
    vNormal = normalize(gl_NormalMatrix * gl_Normal);
    vUV = gl_MultiTexCoord0.st;
    vColor = gl_Color;
    vDistance = length(viewPos.xyz);
    vViewPos = viewPos.xyz;
}
"""

FRAGMENT_SHADER = """#version 330 compatibility
uniform sampler2D uDiffuse;
uniform int uUseTexture;
uniform int uLighting;
uniform int uFog;
uniform int uAlphaTest;
uniform int uNightMode;
uniform float uHeadlightPower;
uniform vec3 uLocoPos;
uniform vec3 uHeadlightDir;
uniform vec3 uLightDirection;
uniform vec3 uFogColor;
varying vec3 vNormal;
varying vec2 vUV;
varying vec4 vColor;
varying float vDistance;
varying vec3 vViewPos;
void main() {
    vec4 base = vColor;
    if (uUseTexture == 1) base *= texture2D(uDiffuse, vUV);
    if (uAlphaTest == 1 && base.a < 0.4) discard;
    float light = 1.0;
    if (uLighting == 1) {
        vec3 n = normalize(vNormal);
        float diffuse = max(dot(n, normalize(uLightDirection)), 0.0);
        if (uNightMode == 1) {
            // A moonlit base level keeps unlit sides, bogies and track details readable.
            light = 0.46 + 0.43 * diffuse;
        } else {
            light = 0.58 + 0.62 * diffuse;
        }

        // Real spotlight test in view-space. The light position and direction are
        // transformed with the active camera matrix before the locomotive is drawn.
        vec3 toFrag = vViewPos - uLocoPos;
        float lightDistance = length(toFrag);
        if (lightDistance > 0.35 && lightDistance < 115.0 && uHeadlightPower > 0.01) {
            vec3 rayDir = toFrag / max(lightDistance, 0.001);
            float facing = dot(rayDir, normalize(uHeadlightDir));
            float cone = smoothstep(0.73, 0.94, facing);
            float spot = cone * cone;
            float atten = 1.0 / (1.0 + 0.010 * lightDistance
                                 + 0.00020 * lightDistance * lightDistance);
            float beamBoost = (uNightMode == 1) ? 5.2 : 1.15;
            light += spot * atten * beamBoost * uHeadlightPower;
        }
    }
    vec3 rgb = base.rgb * light;
    if (uNightMode == 1) rgb *= vec3(0.94, 0.97, 1.0);
    if (uFog == 1) {
        float fogDensity = (uNightMode == 1) ? 0.00090 : 0.00024;
        float fogAmount = 1.0 - exp(-fogDensity * vDistance * vDistance);
        float maxFog = (uNightMode == 1) ? 0.52 : 0.65;
        rgb = mix(rgb, uFogColor, clamp(fogAmount, 0.0, maxFog));
    }
    gl_FragColor = vec4(rgb, base.a);
}
"""

_FACADE_PALETTES = (
    ((226, 208, 170), (246, 241, 229), (70, 112, 82)),
    ((214, 178, 130), (238, 228, 207), (128, 74, 52)),
    ((206, 206, 199), (240, 240, 236), (62, 92, 122)),
    ((226, 192, 178), (244, 233, 225), (92, 102, 112)),
)

_SHOP_SIGN_COLOURS = ((188, 42, 42), (32, 92, 162), (42, 132, 72), (226, 168, 40))

BUILDING_LISTS = {}

PALM_LISTS = {}

TRACK_PHOTO_NAMES = ("road_rails_0039_01_s.jpg", "track.jpg", "track.png")

xy_map = [(.8043, .6792), (.1743, .7479), (.4014, .2375)]

BUILDER_MODE = False
BUILDER_3D_ENABLED = True
BUILDER_ORBIT_ACTIVE = False
BUILDER_YAW = 0.0
BUILDER_PITCH = 56.0

BUILDER_PREVIOUS_PAUSED = False

BUILDER_TOOL = "track"               # track / curve / points / signal / station / erase / road / city / grass

BUILDER_ITEMS = []

BUILDER_POINTS_ROUTE_SELECTION = {}    # custom turnout ID -> selected route (player train)

BUILDER_ACTIVE_POINTS_ID = None

BUILDER_POINTS_LIST_FOCUS = None       # point ID highlighted by J/K in Driver Mode

BUILDER_SNAP_TARGET = None

BUILDER_SNAP_LABEL = ""

BUILDER_SNAP_RADIUS_PX = 18.0

BUILDER_NODE_MERGE_RADIUS_PX = 22.0

BUILDER_LAYOUT_PATH = ROOT / "railway_builder_layout.json"

BUILDER_VIEW_HEIGHT_UNITS = (GIZA_DIST_M / SCENE_METERS_PER_UNIT) * 1.40

BUILDER_X_PIXELS_PER_UNIT = 12.0  # fallback for degenerate window sizes

BUILDER_VIEW_X_MIN = min(LINE_X) - 2.0

BUILDER_VIEW_X_MAX = max(LINE_X) + 2.0

BUILDER_CENTER_X = 0.75

BUILDER_CENTER_CHAINAGE_M = GIZA_DIST_M * 0.5

BUILDER_PENDING_START = None
BUILDER_CITY_SNAPPED = False
BUILDER_BRIDGE_DRAFT = None
BUILDER_UNDO_STACK = []

BUILDER_CURSOR = (W * 0.5, H * 0.5)

BUILDER_PAN_ACTIVE = False

BUILDER_LAST_MOUSE = (0.0, 0.0)

BUILDER_HUD_TEXTURE = None

BUILDER_HUD_SIGNATURE = None

BUILDER_MAP_LABEL_TEXTURE = None

BUILDER_MAP_LABEL_SIGNATURE = None

BUILDER_AUTOSAVE_MESSAGE = ""

BUILDER_SEGMENT_SAMPLES = 48
CITY_HALF_WIDTH = 15.0
CITY_ROW_OFFSET = 10.0
CITY_RAIL_CLEARANCE = 4.5

_UNIFORM_CACHE = {}

WHEEL_LISTS = {}

TRAIN_LISTS = {}

BOGIE_LISTS = {}

COACH_Z = tuple((_V9_FIRST_COACH_OFFSET_M + _V9_COACH_PITCH_M * i) / SCENE_METERS_PER_UNIT
                for i in range(7))

# Legacy compatibility only; rolling-stock rendering now places axles from each spec.
WHEEL_ZS = (-1.53, -0.97, 0.97, 1.53)

CONSIST_PHYSICS_PROFILE = None
CONSIST_DYNAMICS_STATES = {}
CONSIST_ROUTE_MAPS = {}

BRIDGE_LISTS = {}
BRIDGE_APPROACH_LISTS = {}
ROAD_BRIDGE_SPAN_LIST = None

BR_LEFT, BR_RIGHT = -8.5, 4.2

BR_WIDTH = BR_RIGHT - BR_LEFT

_ASPECT_RGB = {"red": (1.0, 0.16, 0.12), "yellow": (1.0, 0.76, 0.12), "green": (0.18, 1.0, 0.42)}

LAMP_LISTS = {}

STATION_LISTS = {}

HUD_TEXTURE = None

HUD_LAST = 0.0

HUD_STATE_SIG = None

HUD_WORKER = None

_HUD_FONTS = []

CUSTOM_BUILDER_POINTS_LISTS = {}

YARD_TRACK_CHUNK_LENGTH = float(TRACK_DRAW_PROFILE["chunk_length"])

EXTRA_YARD_CHUNK_LIST = None

CUSTOM_TRACK_CHUNK_LISTS = None

CUSTOM_BRIDGE_MERGE_GAP_X = 14.0

CUSTOM_BRIDGE_TRACK_HALF_WIDTH = 2.7

HALL_LISTS = {}
CUSTOM_STATION_HALL_LISTS = {}

TURNOUT_GEOMETRY_LISTS = {}

# Explicit exports include private helpers/constants used across component modules.
__all__ = [name for name in globals() if not name.startswith("__")]
