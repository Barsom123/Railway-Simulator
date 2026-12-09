"""Main application loop and OpenGL window lifecycle.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def main():
    global quadric, last_time
    print(BUILD_ID)
    if not glfw.init():
        raise RuntimeError("GLFW initialization failed. Update your graphics driver.")
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_COMPAT_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.FALSE)
    window = glfw.create_window(W, H, TITLE, None, None)
    if not window:
        glfw.terminate()
        raise RuntimeError("Could not create OpenGL window.")
    glfw.make_context_current(window)
    glfw.swap_interval(1 if VSYNC_ENABLED else 0)

    glfw.set_key_callback(window, key_callback)
    glfw.set_char_callback(window, builder_station_char_callback)
    glfw.set_mouse_button_callback(window, mouse_button_callback)
    glfw.set_cursor_pos_callback(window, cursor_position_callback)
    glfw.set_scroll_callback(window, builder_scroll_callback)
    load_builder_layout()
    init_shader_pipeline()
    glUseProgram(SHADER_PROGRAM)
    glEnable(GL_DEPTH_TEST)
    glEnable(GL_TEXTURE_2D)
    glEnable(GL_LIGHTING)
    glEnable(GL_LIGHT0)
    glEnable(GL_COLOR_MATERIAL)
    glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
    glLightfv(GL_LIGHT0, GL_POSITION, (GLfloat * 4)(-15, 28, 15, 1))
    glLightfv(GL_LIGHT0, GL_DIFFUSE, (GLfloat * 4)(1.0, 1.0, .94, 1))
    glLightModelfv(GL_LIGHT_MODEL_AMBIENT, (GLfloat * 4)(.42, .42, .42, 1))
    glShadeModel(GL_SMOOTH)
    glClearColor(.13, .14, .21, 1)
    load_textures()
    load_route_map()
    load_car_models()
    reset_bridge_traffic()
    reset_ambient_traffic()
    reset_signals()
    reset_train_state()
    quadric = gluNewQuadric()
    gluQuadricNormals(quadric, GLU_SMOOTH)
    precompile_performance_geometry()
    init_audio()
    gc.collect()
    gc.freeze()
    gc.set_threshold(50000, 20, 20)
    last_time = glfw.get_time()
    title_elapsed = 0.0
    title_frames = 0
    title_fps = 0.0

    tasks = {
        "signals": [0.20, 0.00],
        "bridges": [1 / 30, 0.011],
        "ambient": [1 / 20, 0.023],
        "audio": [0.10, 0.037],
    }

    while not glfw.window_should_close(window):
        now = glfw.get_time()
        wall_dt = now - last_time
        frame_dt = min(wall_dt, 0.1)
        last_time = now

        w_pressed = glfw.get_key(window, glfw.KEY_W) == glfw.PRESS
        s_pressed = glfw.get_key(window, glfw.KEY_S) == glfw.PRESS

        if not paused:
            steps = max(1, int(math.ceil(frame_dt / 0.02)))
            h = frame_dt / steps
            for _ in range(steps):
                sim_step(h, w_pressed, s_pressed)
            update_oncoming_train(frame_dt)
            update_all_consist_dynamics(frame_dt)

        for name, slot in tasks.items():
            slot[1] += frame_dt
            if slot[1] < slot[0]:
                continue
            dt_acc, slot[1] = slot[1], 0.0
            if name == "audio":
                update_audio()
            elif paused:
                continue
            elif name == "signals":
                update_signals(dt_acc)
            elif name == "bridges":
                update_bridges(dt_acc)
            elif name == "ambient":
                update_ambient_traffic(dt_acc)
        if not BUILDER_MODE:
            update_bridge_camera(frame_dt)

        fbw, fbh = glfw.get_framebuffer_size(window)
        if fbw <= 0 or fbh <= 0:
            glfw.wait_events_timeout(0.05)
            continue
        glUseProgram(SHADER_PROGRAM)
        glViewport(0, 0, fbw, fbh)
        if BUILDER_MODE:
            glClearColor(0.105, 0.125, 0.145, 1.0)
        else:
            apply_lighting_mode()
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if BUILDER_MODE:
            if BUILDER_3D_ENABLED:
                draw_builder_3d(fbw, fbh)
            else:
                draw_builder_map(fbw, fbh)
                draw_builder_map_labels(fbw, fbh)
            draw_builder_hud(fbw, fbh)
        else:
            shader_uniform("uLighting", 1)
            shader_uniform("uFog", 1)
            glMatrixMode(GL_PROJECTION)
            glLoadIdentity()
            gluPerspective(52, fbw / max(fbh, 1), .1, 1600)

            # Keep the camera in MODELVIEW (the standard OpenGL order), so normals,
            # fog distance and all view-space lighting calculations use the real view.
            glMatrixMode(GL_MODELVIEW)
            glLoadIdentity()
            consist = get_consist_render_data("PLAYER", progress_m, 1, line_offset_at, progress_m)
            loco = consist["vehicles"][0]
            set_camera(loco)
            update_view_lighting_uniforms(_loco_headlight_pose(loco))

            glPushMatrix()
            shader_uniform("uFog", 0)
            shader_uniform("uLighting", 0)
            draw_sky()
            shader_uniform("uFog", 1)
            shader_uniform("uLighting", 1)
            glPopMatrix()

            glPushMatrix()
            glTranslatef(0.0, 0.0, current_scenery_offset())
            landscape()
            _builder_draw_environment_3d(current_scenery_offset())
            railway()
            draw_extra_lines()
            draw_builder_layout_3d()
            glPopMatrix()

            glMatrixMode(GL_MODELVIEW)
            glPushMatrix()
            draw_stations()
            _draw_crossovers()
            draw_signals()
            for B in BRIDGES:
                if _bridge_visible_to_scene(B):
                    draw_bridge(B, (progress_m - B["dist"]) / SCENE_METERS_PER_UNIT)
            for bridge in _placed_bridge_crossings():
                if _bridge_visible_to_scene(bridge):
                    draw_placed_bridge(bridge, (progress_m - bridge["dist"]) / SCENE_METERS_PER_UNIT)
            glPopMatrix()

            draw_train(consist)
            draw_oncoming_train()
            draw_map_hud(fbw, fbh)
            draw_hud(fbw, fbh)

        title_elapsed += wall_dt
        title_frames += 1
        if title_elapsed >= 0.5:
            title_fps = title_frames / max(title_elapsed, 1e-6)
            title_elapsed = 0.0
            title_frames = 0
            mode_str = "NIGHT" if night_mode else "DAY"
            if BUILDER_MODE:
                title_status = f"BUILDER | {BUILDER_TOOL.upper()} | {len(BUILDER_ITEMS)} objects | {BUILDER_AUTOSAVE_MESSAGE}"
            else:
                journey = _player_journey()
                if CUSTOM_STATION_STOP is not None:
                    status = f"AT {CUSTOM_STATION_STOP['name']}"
                elif stopped_at:
                    status = "AT BASHTIL" if stopped_at == 1 else "ARRIVED AT GIZA"
                elif journey["next_stop"]:
                    status = f"NEXT: {journey['next_stop'][0]}"
                else:
                    status = journey["destination"].upper()
                title_status = (f"{journey['travelled'] / 1000:.2f}/{journey['length'] / 1000:.2f} km"
                                f" | {speed:.0f} km/h | {status}")
            glfw.set_window_title(
                window,
                f"{TITLE} [{mode_str}] | {title_fps:.0f} FPS | {title_status}"
            )
        glfw.swap_buffers(window)
        glfw.poll_events()

    if AUDIO_OK:
        try:
            for ch in (engine_channel, wheel_channel, bridge_channel):
                if ch is not None:
                    ch.stop()
            pygame.mixer.quit()
        except Exception:
            pass
    gluDeleteQuadric(quadric)
    glfw.terminate()


