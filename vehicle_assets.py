"""Vehicle model parsing, material handling, and OBJ loading.

Functions are imported by run.py and rebound to one shared runtime so legacy V9
state remains consistent across all modules.
"""
from config_runtime import *

from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from runtime_symbols import *  # Shared names injected by run.py


def in_any_station_yard_zone(dist_m):
    """True when route position dist_m is within +/- 1000 m of any station."""
    return any(abs(dist_m - st_m) <= STATION_YARD_RADIUS_M for st_m in STATION_POSITIONS_M)


class VehicleModel:
    def __init__(self, parts, length, width, height):
        self.parts = parts
        self.length = length
        self.width = width
        self.height = height


def _parse_vertex_format(fmt):
    layout = {}
    offset = 0
    for token in str(fmt).split("_"):
        if len(token) < 2 or token[0] not in _VERTEX_COMPONENT_SIZE or not token[1].isdigit():
            return None
        layout[token[0]] = offset
        offset += int(token[1])
    if "V" not in layout:
        return None
    return offset, layout


def _material_diffuse(material):
    diffuse = getattr(material, "diffuse", None)
    try:
        r, g, b = (float(v) for v in diffuse[:3])
    except Exception:
        return (0.75, 0.75, 0.75, 1.0)
    if max(r, g, b) < 0.05:
        return (0.75, 0.75, 0.75, 1.0)
    return (r, g, b, 1.0)


def _material_texture_id(material, has_uv):
    if not has_uv:
        return None
    texture = getattr(material, "texture", None)
    if texture is not None:
        path = None
        try:
            path = texture.find()
        except Exception:
            path = getattr(texture, "path", None)
        if path and Path(str(path)).is_file():
            key = str(path)
            if key not in _MATERIAL_TEXTURES:
                try:
                    _MATERIAL_TEXTURES[key] = _upload_pil_rgb(
                        Image.open(key).convert("RGB"), GL_REPEAT, mipmaps=True)
                except Exception as exc:
                    print("[WARNING] Cannot load vehicle texture", key, exc)
                    _MATERIAL_TEXTURES[key] = None
            if _MATERIAL_TEXTURES[key] is not None:
                return _MATERIAL_TEXTURES[key]
    return CAR_PALETTE_TEXTURE


def _build_vehicle(name, scene):
    pieces = []
    seen = set()
    for mesh in scene.mesh_list:
        for material in mesh.materials:
            if id(material) in seen:
                continue
            seen.add(id(material))
            layout = _parse_vertex_format(getattr(material, "vertex_format", ""))
            if layout is None:
                continue
            stride, offsets = layout
            data = np.asarray(material.vertices, dtype=np.float32)
            count = (len(data) // stride) // 3 * 3
            if count == 0:
                continue
            data = data[:count * stride].reshape(count, stride)
            pieces.append({
                "material": material,
                "pos": data[:, offsets["V"]:offsets["V"] + 3].astype(np.float64),
                "nor": (data[:, offsets["N"]:offsets["N"] + 3].astype(np.float64)
                        if "N" in offsets else None),
                "uv": (data[:, offsets["T"]:offsets["T"] + 2].astype(np.float64)
                       if "T" in offsets else None),
            })
    if not pieces:
        return None

    everything = np.concatenate([p["pos"] for p in pieces])
    mins, maxs = everything.min(axis=0), everything.max(axis=0)
    size = maxs - mins
    along_z = size[2] >= size[0]
    length = size[2] if along_z else size[0]
    scale = CAR_TARGET_LENGTH.get(name, 4.5) / max(length, 1e-9)
    yaw = math.radians((90.0 if along_z else 0.0) + (180.0 if CAR_FLIP_FACING.get(name) else 0.0))
    cos_y, sin_y = math.cos(yaw), math.sin(yaw)
    origin = np.array([(mins[0] + maxs[0]) / 2.0, mins[1], (mins[2] + maxs[2]) / 2.0])

    def turn(v):
        out = v.copy()
        out[:, 0] = v[:, 0] * cos_y + v[:, 2] * sin_y
        out[:, 2] = -v[:, 0] * sin_y + v[:, 2] * cos_y
        return out

    height = size[1] * scale
    width = (size[0] if along_z else size[2]) * scale
    middle = np.array([0.0, height / 2.0, 0.0])
    parts = []
    for piece in pieces:
        pos = turn(piece["pos"] - origin) * scale
        if piece["nor"] is not None:
            nor = turn(piece["nor"])
        else:
            tri = pos.reshape(-1, 3, 3)
            face_n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            face_n /= np.maximum(np.linalg.norm(face_n, axis=1, keepdims=True), 1e-12)
            inward = np.einsum("ij,ij->i", face_n, tri.mean(axis=1) - middle) < 0.0
            face_n[inward] *= -1.0
            nor = np.repeat(face_n, 3, axis=0)
        uv = piece["uv"]
        material = piece["material"]
        texture = _material_texture_id(material, uv is not None)
        pos_l, nor_l = pos.tolist(), nor.tolist()
        uv_l = uv.tolist() if (uv is not None and texture is not None) else None

        display_list = glGenLists(1)
        glNewList(display_list, GL_COMPILE)
        glBegin(GL_TRIANGLES)
        for i in range(len(pos_l)):
            glNormal3f(*nor_l[i])
            if uv_l is not None:
                glTexCoord2f(*uv_l[i])
            glVertex3f(*pos_l[i])
        glEnd()
        glEndList()
        parts.append((display_list, texture, _material_diffuse(material)))
    return VehicleModel(parts, CAR_TARGET_LENGTH.get(name, 4.5), width, height)


def load_car_models():
    warnings.filterwarnings("ignore")
    for name in ("armor", "jeep", "van"):
        obj_path = CAR_FOLDER / f"{name}.obj"
        if not obj_path.exists():
            continue
        try:
            scene = pywavefront.Wavefront(str(obj_path), collect_faces=False,
                                          create_materials=True)
            model = _build_vehicle(name, scene)
            if model is not None:
                CAR_MODELS[name] = model
        except Exception as exc:
            print(f"Could not load {name}: {exc}")
            traceback.print_exc()


