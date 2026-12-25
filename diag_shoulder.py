"""Diagnostico temporario T17: silhueta superior REAL dos ombros."""
import importlib.util
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("bpp", ROOT / "tools" / "build_preview_pack.py")
bpp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bpp)


def build_with_meta(gender):
    captured = {}

    class MB(bpp.MeshBuilder):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            captured["mb"] = self

    orig = bpp.MeshBuilder
    bpp.MeshBuilder = MB
    try:
        data = bpp.build_body(gender)
    finally:
        bpp.MeshBuilder = orig
    return data, captured["mb"]


def apply_morphs(data, weights):
    verts = [list(v) for v in data["verts"]]
    for name, w in weights.items():
        if abs(w) < 1e-9:
            continue
        for idx, dx, dy, dz in data["morphs"].get(name, []):
            verts[idx][0] += dx * w
            verts[idx][1] += dy * w
            verts[idx][2] += dz * w
    return verts


def ang(p, q):
    return math.degrees(math.atan2(-(q[1] - p[1]), q[0] - p[0]))


POSES = [
    ("neutro", {}),
    ("viewer(.25,.45)", {"pancudo": 0.25, "forte": 0.45}),
    ("forte=1.0", {"forte": 1.0}),
    ("magrelo=1.0", {"magrelo": 1.0}),
    ("gordo_obeso=1.0", {"gordo_obeso": 1.0}),
]

TARGETS = {
    "neck->trap": (20.0, 28.0),
    "trap->top_cav": (28.0, 36.0),
    "top_cav->arm0": (34.0, 44.0),
    "arm0->arm1": (42.0, 50.0),
}


def run():
    out = {}
    for gender in ("male", "female"):
        data, mb = build_with_meta(gender)
        verts0 = data["verts"]
        meta = mb.meta
        # vertices do tronco no plano lateral XZ (k=4: sx=1, ca=0)
        side_v = [
            i for i, m in enumerate(meta)
            if m.get("part") == "torso" and abs(m.get("sx", 0) - 1.0) < 1e-6
            and abs(m.get("ca", 1.0)) < 1e-6
        ]
        side_v.sort(key=lambda i: -verts0[i][1])
        neck, trap, top_ombro, top_cav = side_v[1], side_v[2], side_v[3], side_v[4]

        arm_ids = [i for i, m in enumerate(meta) if m.get("part") == "arm_L"]
        rings = {}
        for i in arm_ids:
            key = (round(meta[i]["center"][0], 4), round(meta[i]["center"][1], 4),
                   round(meta[i]["center"][2], 4))
            rings.setdefault(key, []).append(i)
        ring_keys = sorted(rings.keys(), key=lambda k: min(meta[i]["frac"] for i in rings[k]))
        arm0_ids = rings[ring_keys[0]]
        arm1_ids = rings[ring_keys[1]]

        def top_of(ids, v):
            return max(ids, key=lambda i: v[i][1])

        base = apply_morphs(data, {})
        a0 = top_of(arm0_ids, base)
        a1 = top_of(arm1_ids, base)

        out[gender] = {"landmarks": {}, "poses": {}}
        out[gender]["landmarks"] = {
            "ys": [round(verts0[i][1], 4) for i in side_v],
            "xs_base": [round(verts0[i][0], 4) for i in
                        (neck, trap, top_ombro, top_cav, side_v[5])],
            "neck": base[neck], "trap": base[trap], "top_ombro": base[top_ombro],
            "top_cav": base[top_cav], "arm0_top": base[a0], "arm1_top": base[a1],
        }
        for label, weights in POSES:
            v = apply_morphs(data, weights)
            p_neck, p_trap, p_cav = v[neck], v[trap], v[top_cav]
            p_om = v[top_ombro]
            p_arm0, p_arm1 = v[a0], v[a1]
            out[gender]["poses"][label] = {
                "pts": {
                    "neck": p_neck, "trap": p_trap, "top_ombro": p_om,
                    "top_cav": p_cav, "arm0_top": p_arm0, "arm1_top": p_arm1,
                },
                "neck->trap": ang(p_neck, p_trap),
                "trap->top_cav": ang(p_trap, p_cav),
                "top_cav->arm0": ang(p_cav, p_arm0),
                "arm0->arm1": ang(p_arm0, p_arm1),
                "trap->top_ombro": ang(p_trap, p_om),
                "top_ombro->top_cav": ang(p_om, p_cav),
                "arm0_y-hole_y": p_arm0[1] - p_cav[1],
                "arm0_y-arm1_y": p_arm0[1] - p_arm1[1],
            }
    return out


if __name__ == "__main__":
    res = run()
    for gender in ("male", "female"):
        print(f"=== {gender.upper()} ===")
        lm = res[gender]["landmarks"]
        print("  ys k=4:", lm["ys"])
        print("  x k=4 (neck, trap, topo_ombro, top_cav, axilla):", lm["xs_base"])
        for k in ("neck", "trap", "top_ombro", "top_cav", "arm0_top", "arm1_top"):
            p = lm[k]
            print(f"  {k:10s} x={p[0]:.4f} y={p[1]:+.4f} z={p[2]:+.4f}")
        for label, d in res[gender]["poses"].items():
            print(f"  -- {label}")
            pts = d["pts"]
            for k in ("neck", "trap", "top_cav", "arm0_top", "arm1_top"):
                p = pts[k]
                print(f"     {k:10s} x={p[0]:.4f} y={p[1]:+.4f}")
            line = f"     angles: n->t={d['neck->trap']:.1f}  t->cav={d['trap->top_cav']:.1f}" \
                   f"  cav->a0={d['top_cav->arm0']:.1f}  a0->a1={d['arm0->arm1']:.1f}"
            flags = []
            for key, rng in TARGETS.items():
                if not (rng[0] <= d[key] <= rng[1]):
                    flags.append(f"{key} FORA ({rng[0]:.0f}-{rng[1]:.0f})")
            if d["arm0_y-hole_y"] >= 0:
                flags.append("arm0_acima_hole_top")
            if d["arm0_y-arm1_y"] <= 0:
                flags.append("arm0_abaixo_arm1")
            print(line + ("  [" + ", ".join(flags) + "]" if flags else "  [OK]"))
            print(f"     aux: trap->ombro={d['trap->top_ombro']:.1f} ombro->cav={d['top_ombro->top_cav']:.1f}"
                  f"  a0_y-cav_y={d['arm0_y-hole_y']:+.4f} a0_y-a1_y={d['arm0_y-arm1_y']:+.4f}")
