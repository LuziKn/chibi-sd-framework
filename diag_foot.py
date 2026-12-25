"""Diagnostico temporario T17: metricas do pe/bota no perfil (lado)."""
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


ANKLE_Y = {"male": -0.750, "female": -0.760}


def analyze(gender):
    data, mb = build_with_meta(gender)
    verts = data["verts"]
    meta = mb.meta
    ankle_y = ANKLE_Y[gender]
    # regiao do pe: tudo abaixo (ou no) anel do tornozelo, lado +X (simetria conferida)
    ids_pos = []
    ids_neg = []
    for i, v in enumerate(verts):
        if v[1] <= ankle_y + 1e-4:
            if v[0] > 0:
                ids_pos.append(i)
            elif v[0] < 0:
                ids_neg.append(i)
    # anel do tornozelo (para centro Z e largura)
    ank = [i for i in range(len(verts))
           if abs(verts[i][1] - ankle_y) < 2e-3 and verts[i][0] > 0]
    ankle_z = sum(verts[i][2] for i in ank) / len(ank) if ank else float("nan")
    xs = [verts[i][0] for i in ids_pos]
    ys = [verts[i][1] for i in ids_pos]
    zs = [verts[i][2] for i in ids_pos]
    z_min, z_max = min(zs), max(zs)
    y_min, y_max = min(ys), max(ys)
    length = z_max - z_min
    height = y_max - y_min
    # biqueira: faixa frontal de 0.025 m
    toe_ids = [i for i in ids_pos if verts[i][2] >= z_max - 0.025]
    toe_y = [verts[i][1] for i in toe_ids]
    toe_h = max(toe_y) - min(toe_y) if toe_ids else 0.0
    # parede vertical da biqueira: verts no z mais frontal (z >= z_max - 1e-4)
    wall_ids = [i for i in ids_pos if verts[i][2] >= z_max - 1e-4]
    wall_y = [verts[i][1] for i in wall_ids]
    toe_wall_h = max(wall_y) - min(wall_y) if wall_y else 0.0
    # calcanhar: faixa traseira de 0.020 m
    heel_ids = [i for i in ids_pos if verts[i][2] <= z_min + 0.020]
    heel_y = [verts[i][1] for i in heel_ids]
    heel_wall_ids = [i for i in ids_pos if verts[i][2] <= z_min + 1e-4]
    heel_wall_y = [verts[i][1] for i in heel_wall_ids]
    heel_wall_h = max(heel_wall_y) - min(heel_wall_y) if heel_wall_y else 0.0
    # sola: verts de faces voltadas para baixo no pe (+X)
    gy = min(ys)
    sole_ids = set()
    for f in data["faces"]:
        if not all(verts[i][0] >= -1e-6 for i in f):
            continue
        if any(verts[i][1] > ankle_y + 1e-4 for i in f):
            continue
        p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
        u = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        w = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        ny = u[2] * w[0] - u[0] * w[2]
        nlen = math.sqrt((u[1] * w[2] - u[2] * w[1]) ** 2 + ny ** 2 + (u[0] * w[1] - u[1] * w[0]) ** 2)
        if nlen > 1e-12 and ny / nlen < -0.9995:
            cy = sum(verts[i][1] for i in f) / len(f)
            if cy < gy + 0.0005:
                sole_ids.update(f)
    sole_y = [verts[i][1] for i in sole_ids] or [gy]
    sole_var = max(sole_y) - min(sole_y)
    # faixa da borda da sola: verts com y <= gy + 0.02 (espessura/altura de borda)
    # simetria
    sym_err = 0.0
    pos_set = {tuple(round(c, 5) for c in verts[i]) for i in ids_pos}
    for i in ids_neg:
        x, y, z = verts[i]
        key = (round(-x, 5), round(y, 5), round(z, 5))
        if key not in pos_set:
            # procura mais proxima
            d = min(math.dist((-x, y, z), verts[j]) for j in ids_pos)
            sym_err = max(sym_err, d)
    # perfil: para faixas de z, topo e base
    prof = []
    nb = 12
    for b in range(nb):
        z0 = z_min + (z_max - z_min) * b / nb
        z1 = z_min + (z_max - z_min) * (b + 1) / nb
        sel = [verts[i] for i in ids_pos if z0 <= verts[i][2] <= z1]
        if sel:
            prof.append((0.5 * (z0 + z1), min(p[1] for p in sel), max(p[1] for p in sel)))
    # arestas/faces do pe -> degenerados
    return {
        "ankle_z": ankle_z,
        "z_min": z_min, "z_max": z_max, "length": length,
        "heel_setback": ankle_z - z_min,
        "front_advance": z_max - ankle_z,
        "toe_height": toe_h, "toe_h_band25": toe_h,
        "toe_wall_h": toe_wall_h, "heel_wall_h": heel_wall_h,
        "total_height": height,
        "aspect": length / height if height > 0 else 0,
        "sole_y_min": min(sole_y), "sole_y_max": max(sole_y), "sole_var": sole_var,
        "heel_y_range": (min(heel_y), max(heel_y)) if heel_y else (0, 0),
        "sym_err": sym_err,
        "width": max(xs) - min(xs),
        "n_verts": len(ids_pos),
        "profile": prof,
    }


if __name__ == "__main__":
    for gender in ("male", "female"):
        r = analyze(gender)
        print(f"=== {gender.upper()} ===")
        print(f"  comprimento Z   : {r['length']:.4f}  (z {r['z_min']:+.4f} .. {r['z_max']:+.4f})")
        print(f"  recuo calcanhar : {r['heel_setback']:.4f}  (ankle_z={r['ankle_z']:+.4f})")
        print(f"  avanco frontal  : {r['front_advance']:.4f}")
        print(f"  altura biqueira : {r['toe_height']:.4f}  parede biqueira={r['toe_wall_h']:.4f}  parede calcanhar={r['heel_wall_h']:.4f}")
        print(f"  altura total    : {r['total_height']:.4f}  largura X={r['width']:.4f}")
        print(f"  aspect lateral  : {r['aspect']:.3f}")
        print(f"  sola y          : {r['sole_y_min']:.5f} .. {r['sole_y_max']:.5f}  var={r['sole_var']:.5f}")
        print(f"  simetria +X/-X  : {r['sym_err']:.6f}")
        print(f"  verts pe (+X)   : {r['n_verts']}")
        print("  perfil (z: y_min..y_max):")
        for zc, ylo, yhi in r["profile"]:
            print(f"    z={zc:+.4f}  y {ylo:+.4f} .. {yhi:+.4f}  h={yhi - ylo:.4f}")
