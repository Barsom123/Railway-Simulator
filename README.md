# Railway Simulator 

Egypt Railway Simulator is a 3D diesel train simulator and railway layout editor written in Python. Drive a passenger train on the 13 km Ramses–Bashtil–Giza route, or use the F6 builder to add branches, stations, roads, and bridges. The same saved layout is available in Driver Mode, the 3D builder, and the 2D plan.

https://github.com/user-attachments/assets/c7877e19-0096-43ce-8d0f-8bf3bb65a420
## Features

- **Train dynamics.** The locomotive models traction, rolling resistance, service braking, and emergency braking. The coaches follow the rail path with individual bogie and wheel positions. Coupler forces and spacing are calculated as the consist moves through curves.
- **Signals and route selection.** Switches control which branch the train follows. Automatic Train Protection (ATP) supervises signals, speed restrictions, station approaches, and branch ends. On a dead-end branch it holds the locomotive nose 2 m before the end in route chainage. A connected branch can continue or rejoin the main line.
- **Stations and journeys.** Timetabled trains run in the opposite direction. Railway Control shows the next reachable station and progress along the selected route, including a custom branch. Custom stations can add platforms, an arched hall, and connected sidings where there is room.
- **Bridges and road traffic.** A new bridge can include animated water, a steel deck, a road crossing, red-and-white gates, and bridge audio. Cars already in the crossing can clear it before the gates lower. Waiting traffic resumes after the last coach clears.
- **3D views and layout editing.** Drive from the cab or use an external camera. Day and night modes change the scene lighting. In F6, switch between an orbitable 3D view and a 2D plan while editing the same layout.

## Run on Windows

The project was tested with **Python 3.13** and requires an **OpenGL 3.3 compatibility context**. Open PowerShell in the folder containing `run.py` and run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

The simulator opens in Driver Mode near Ramses. Hold **W** to apply power and **S** to brake. The included `railway_builder_layout.json` loads automatically.

## Driver controls

| Input | Action |
| --- | --- |
| Hold `W` | Apply power. Once a station's dwell time ends, hold to depart. |
| Hold `S` | Apply the service brake. |
| `B` | Apply the emergency brake. |
| `Enter` | Depart after the station dwell time, or restart after arriving at Giza. |
| `Space` | Pause or resume the simulation. |
| `R` | Restart the journey and reset signals and bridge traffic. |
| `J` / `K` | Select the previous or next available custom turnout. |
| `L` | Change the selected turnout route. When there are no custom turnouts ahead, cycle the next built-in turnout route. |
| `C` | Cycle camera views. |
| `V` | Toggle the cab view. |
| Right mouse drag | Look around in the cab or orbit in an external view. |
| `M` / `N` | Toggle the route map or switch between day and night, respectively. |
| `H` / `T` | Sound the horn or toggle the automatic bridge camera, respectively. |
| `F6` / `Esc` | Open the builder or quit the simulator, respectively. |

## F6 railway builder

Press **F6** to enter the builder and pause the train. Press **F6** again to return to Driver Mode. Completed placements save automatically. The layout file stores the custom railway and scenery together.

### View and file controls

| Input | Action |
| --- | --- |
| `Tab` | Switch between the 3D view and the 2D plan. |
| Mouse wheel / Shift + wheel | Pan vertically or horizontally across the view, respectively. |
| Ctrl + wheel | Zoom around the pointer. |
| Middle mouse drag | Pan freely. |
| Shift + middle mouse drag | Orbit in the 3D view. |
| `F` / `H` / `G` | Fit the route, focus on the train, or focus on Bashtil, respectively. |
| Left click / right click | Place or select an object, or cancel the pending placement, respectively. |
| `Ctrl+S` / `Ctrl+O` / `Ctrl+Z` | Save, reload the layout from disk, or undo the last edit, respectively. |

### Build tools

| Key | Tool | How to use it |
| --- | --- | --- |
| `1` | Straight track | Click a start and an endpoint. |
| `2` | Curved track | Click a start and an endpoint to draw a smooth curve. |
| `3` | Signal | Click near the track where the signal should go. |
| `4` | Station | Click the rail, type a station name, and press Enter. |
| `5` | Eraser | Click a custom object to remove it. |
| `6` | Turnout (points) | Snap both ends to existing rails. The builder checks the connection and the curve radius. |
| `7` | Road | Click opposite corners of the road area. |
| `8` | City | Click two points at least 48 m apart on connected rail for a trackside city, or start off the rail and draw a rectangle. Shift + 8 selects a rectangle directly. |
| `9` | Grass | Click opposite corners of the grass area. |
| `10` | Bridge | Click two corners to place a span, or select an existing span to edit it. |

For a **drivable branch**, draw the new track so it connects to the existing railway or add a turnout with **6**. In Driver Mode, use **J/K** to find the turnout and **L** to request the diverging route before the train enters its locked approach. Railway Control then shows the stops and destination reachable on that alignment.

To **edit a bridge**, select it with **0** active. Use **Q/E** to rotate in 5° steps, **Shift + Q/E** for 1° steps, and **A** to align it with the nearest rail. Use **[ / ]** for width and **− / =** for span. Click a new centre or use the arrow keys to move it. Press **Enter** to save or **Esc** to cancel. The deck, road, traffic, and gates rotate together.

## How the project is organized

| Files | Role |
| --- | --- |
| `run.py`, `application.py`, `config_runtime.py` | Launcher, shared simulator state, window, and update loop. |
| `train_dynamics.py`, `consist_dynamics.py`, `data/rolling_stock_v9.json` | Motion, braking, rolling stock, and coach dynamics. |
| `route_network.py`, `signalling_atp.py`, `track_geometry.py` | Rail alignment, turnouts, route selection, signals, and train protection. |
| `builder_editor.py`, `builder_view.py`, `builder_bridges.py`, `builder_city.py`, `station_builder.py` | Layout editing, geometry, and save/load. |
| `world_rendering.py`, `graphics_pipeline.py`, `train_rendering.py`, `hud.py` | OpenGL scene, train meshes, lighting, and dashboard. |
| `traffic_bridges.py`, `controls.py`, `audio_input.py`, `camera_controls.py` | Road traffic, bridge gates, controls, sound, and cameras. |
| `assets/`, `tests/` | Runtime textures, models, and audio, plus verification scripts and a test layout. |

## Verification

The tests cover consist motion, curved branches, stopping distance, station routing, F6 placement and save/load, crossing traffic, and complete mainline journeys. The OpenGL check opens a hidden window and renders Driver and Builder frames.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -B tests/test_consist_physics.py
& $python -B tests/test_branch_arc_following.py
& $python -B tests/test_player_consist_following.py
& $python -B tests/test_full_route.py
& $python -B tests/test_v3_integration.py --gl
```

