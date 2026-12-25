"""
Exportador offline Blender -> JSON (Chibi SD Framework v1).
Uso:
  blender --background base.blend --python compiler_blender/export_chibi_pack.py
  blender --background base.blend --python compiler_blender/export_chibi_pack.py -- --out assets/chibi_sd_pack.json

Observações:
- Converte coordenadas do Blender (Z-up, frente em -Y) para Three.js (Y-up, frente em +Z)
  usando (x, y, z) -> (x, z, -y), que preserva orientação destrogira e winding das faces.
- Corpos e cabeças são exportados em espaço global (montagem final).
- Mãos e cabelos modulares são exportados em espaço local (pivô 0,0,0 = ponto de encaixe no socket).
"""

import bpy
import json
import sys
from pathlib import Path
from mathutils import Vector

CONVERT_Z_UP_TO_Y_UP = True
EPSILON = 1e-5
ROUND_DIGITS = 5

MESH_TARGETS = {
    "bodies": {
        "male":   ("BODY_MALE_MASTER",   True),
        "female": ("BODY_FEMALE_MASTER", True),
    },
    "heads": {
        "male":   ("HEAD_MALE",   True),
        "female": ("HEAD_FEMALE", True),
    },
    "hands": {
        "c_grip_male":   ("HAND_CGRIP_MALE",   False),
        "c_grip_female": ("HAND_CGRIP_FEMALE", False),
        "articulated":   ("HAND_ARTICULATED",  False),
    },
    "hairPresets": {
        "adriana_normal": ("HAIR_ADRIANA",  False),
        "gabishin":       ("HAIR_GABISHIN", False),
        "mariana_kary":   ("HAIR_MARIANA",  False),
    },
}


def resolve_output_path():
    default_out = Path(__file__).resolve().parent.parent / "assets" / "chibi_sd_pack.json"
    if "--" in sys.argv:
        args = sys.argv[sys.argv.index("--") + 1:]
        if "--out" in args:
            idx = args.index("--out")
            if idx + 1 < len(args):
                return Path(args[idx + 1]).resolve()
    return default_out


def to_three(vec):
    if CONVERT_Z_UP_TO_Y_UP:
        return [
            round(float(vec.x), ROUND_DIGITS),
            round(float(vec.z), ROUND_DIGITS),
            round(float(-vec.y), ROUND_DIGITS),
        ]
    return [
        round(float(vec.x), ROUND_DIGITS),
        round(float(vec.y), ROUND_DIGITS),
        round(float(vec.z), ROUND_DIGITS),
    ]


def export_mesh_with_morphs(obj, use_world=True):
    mesh = obj.data
    mw = obj.matrix_world
    mw3 = mw.to_3x3()

    base_verts = []
    for v in mesh.vertices:
        co = (mw @ v.co) if use_world else v.co
        base_verts.append(to_three(co))

    faces = [list(p.vertices) for p in mesh.polygons]

    face_uvs = None
    uv_layer = mesh.uv_layers.active
    if uv_layer and len(uv_layer.data) > 0:
        face_uvs = []
        for p in mesh.polygons:
            coords = []
            for loop_idx in p.loop_indices:
                uv = uv_layer.data[loop_idx].uv
                coords.append([round(float(uv.x), ROUND_DIGITS), round(float(uv.y), ROUND_DIGITS)])
            face_uvs.append(coords)

    morphs = {}
    if mesh.shape_keys and mesh.shape_keys.key_blocks:
        basis = mesh.shape_keys.key_blocks[0]
        for kb in mesh.shape_keys.key_blocks[1:]:
            deltas = []
            for idx, (bv, kv) in enumerate(zip(basis.data, kb.data)):
                raw_diff = kv.co - bv.co
                diff = (mw3 @ raw_diff) if use_world else raw_diff
                if diff.length > EPSILON:
                    dx, dy, dz = to_three(diff)
                    deltas.append([idx, dx, dy, dz])
            if deltas:
                morphs[kb.name] = deltas

    result = {
        "sourceObject": obj.name,
        "space": "world" if use_world else "local",
        "verts": base_verts,
        "faces": faces,
        "morphs": morphs,
    }
    if face_uvs is not None:
        result["faceUvs"] = face_uvs
    return result


def export_sockets(parent_prefix="SOCK_"):
    sockets = {}
    for obj in bpy.data.objects:
        if not obj.name.startswith(parent_prefix):
            continue
        key = obj.name[len(parent_prefix):]
        loc = obj.matrix_world.translation
        sc = obj.matrix_world.to_scale()
        radius = float(obj.empty_display_size) * max(abs(sc.x), abs(sc.y), abs(sc.z))
        sockets[key] = {
            "pos": to_three(loc),
            "radius": round(radius, ROUND_DIGITS),
            "morphFollow": str(obj.get("morph_follow", "")),
            "gender": str(obj.get("gender", "both")),
        }
    return sockets


def main():
    out_path = resolve_output_path()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    missing = []
    pack = {
        "version": "chibi_sd_v1",
        "coordSystem": "threejs_y_up" if CONVERT_Z_UP_TO_Y_UP else "blender_z_up",
        "bodies": {},
        "heads": {},
        "hands": {},
        "hairPresets": {},
        "sockets": export_sockets("SOCK_"),
        "missingObjects": missing,
    }

    for section, items in MESH_TARGETS.items():
        for key, (obj_name, use_world) in items.items():
            obj = bpy.data.objects.get(obj_name)
            if obj is None or obj.type != "MESH":
                print(f"[AVISO] Objeto não encontrado ou não é MESH: {obj_name}")
                missing.append(obj_name)
                continue
            pack[section][key] = export_mesh_with_morphs(obj, use_world=use_world)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(pack, f, separators=(",", ":"))

    print(f"[OK] Pack exportado em: {out_path}")
    print(f"[INFO] Sockets exportados: {len(pack['sockets'])} | Ausentes: {len(missing)}")


if __name__ == "__main__":
    main()
