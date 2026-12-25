"""Diagnostico temporario T17: auditoria de malha, pulso<->mao e normais."""
import math
from pathlib import Path
from collections import defaultdict

PACK = Path(__file__).resolve().parent / "assets" / "chibi_sd_pack.json"
import json

WRIST_RADIAL = {"pancudo": 0.10, "forte": 0.20, "magrelo": -0.22, "gordo_obeso": 0.28}
HAND_KEY = {
    ("male", "c_grip"): "c_grip_male",
    ("male", "articulated"): "articulated",
    ("female", "c_grip"): "c_grip_female",
    ("female", "articulated"): "articulated_female",
}


def apply_morphs(entry, weights):
    verts = [list(v) for v in entry["verts"]]
    for name, w in weights.items():
        if abs(w) < 1e-9:
            continue
        for idx, dx, dy, dz in entry.get("morphs", {}).get(name, []):
            verts[idx][0] += dx * w
            verts[idx][1] += dy * w
            verts[idx][2] += dz * w
    return verts


def triangulate(face):
    return [(face[0], face[i], face[i + 1]) for i in range(1, len(face) - 1)]


def audit(entry):
    verts = entry["verts"]
    faces = entry["faces"]
    # union-find por faces (vertices ligados por aresta de face)
    parent = list(range(len(verts)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    edge_faces = defaultdict(list)
    dir_edges = defaultdict(int)
    degenerate = 0
    signed_vol = 0.0
    for fi, f in enumerate(faces):
        for a, b in zip(f, f[1:] + f[:1]):
            edge_faces[tuple(sorted((a, b)))].append(fi)
            dir_edges[(a, b)] += 1
            union(a, b)
        for tri in triangulate(f):
            p0, p1, p2 = (verts[tri[0]], verts[tri[1]], verts[tri[2]])
            ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
            cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            area2 = math.sqrt(cx * cx + cy * cy + cz * cz)
            if area2 < 1e-10:
                degenerate += 1
            # volume assinado (tetraedro com origem)
            signed_vol += (p0[0] * (p1[1] * p2[2] - p1[2] * p2[1])
                           - p0[1] * (p1[0] * p2[2] - p1[2] * p2[0])
                           + p0[2] * (p1[0] * p2[1] - p1[1] * p2[0])) / 6.0
    comps = len({find(i) for i in range(len(verts)) if any(i in f for f in [])} or set())
    # agiliza: so vertices usados
    used = set()
    for f in faces:
        used.update(f)
    comps = len({find(i) for i in used})
    boundary = sum(1 for e, fs in edge_faces.items() if len(fs) == 1)
    nonmanifold = sum(1 for e, fs in edge_faces.items() if len(fs) > 2)
    # winding consistente: cada aresta interna deve ter uma face em cada sentido
    winding_conflict = 0
    for (a, b), fs in edge_faces.items():
        if len(fs) == 2:
            n_ab = dir_edges.get((a, b), 0)
            n_ba = dir_edges.get((b, a), 0)
            if not (n_ab == 1 and n_ba == 1):
                winding_conflict += 1
    return {
        "verts": len(verts), "faces": len(faces), "tris": sum(len(f) - 2 for f in faces),
        "components": comps, "boundary_edges": boundary, "nonmanifold": nonmanifold,
        "degenerate": degenerate, "winding_conflict": winding_conflict,
        "signed_volume": signed_vol,
    }


def ring_ids_hand(entry):
    # anel raiz da palma: verts com projecao ~0 no eixo `down` local
    down = (0.62, -0.77, 0.12)
    l = math.sqrt(sum(c * c for c in down))
    down = tuple(c / l for c in down)
    ids = []
    for i, v in enumerate(entry["verts"]):
        d = v[0] * down[0] + v[1] * down[1] + v[2] * down[2]
        if abs(d) < 1e-4:
            ids.append(i)
    return ids


def wrist_error(body, hand, side, weights):
    bv = apply_morphs(body, weights)
    hv = apply_morphs(hand, weights)
    # ultimo anel do braco: x extremo no lado, frac=1 (vertices mais distantes na direcao do punho)
    wpos = (0.30 * side, -0.50, 0.01)
    # corpo: verts do lado com x mais proximo da ponta do punho (a 8 mais proximos do alvo)
    cands = sorted(
        (i for i, v in enumerate(bv) if v[0] * side > 0.20 and v[1] < -0.40),
        key=lambda i: math.dist(bv[i], wpos),
    )[:8]
    root = ring_ids_hand(hand)
    hpts = []
    for i in root:
        v = hv[i]
        x = -v[0] if side < 0 else v[0]
        hpts.append((wpos[0] + x, wpos[1] + v[1], wpos[2] + v[2]))
    bpts = [tuple(bv[i]) for i in cands]
    max_err = 0.0
    for p in bpts:
        d = min(math.dist(p, q) for q in hpts)
        max_err = max(max_err, d)
    for q in hpts:
        d = min(math.dist(q, p) for p in bpts)
        max_err = max(max_err, d)
    return max_err


if __name__ == "__main__":
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    print("=== AUDITORIA DE MALHA (corpos) ===")
    for gender in ("male", "female"):
        a = audit(pack["bodies"][gender])
        print(f"  body_{gender}: v={a['verts']} f={a['faces']} tri={a['tris']} comps={a['components']} "
              f"boundary={a['boundary_edges']} nonmanifold={a['nonmanifold']} "
              f"degenerate={a['degenerate']} winding_conflict={a['winding_conflict']} "
              f"vol={a['signed_volume']:+.6f}")
    print("=== PULSO <-> MAO (erro max, alvo < 0.001) ===")
    worst = 0.0
    for gender in ("male", "female"):
        body = pack["bodies"][gender]
        for mode in ("c_grip", "articulated"):
            hand = pack["hands"][HAND_KEY[(gender, mode)]]
            combos = [("base", {})]
            for n in ("pancudo", "forte", "magrelo", "gordo_obeso"):
                combos.append((n, {n: 1.0}))
            combos.append(("combo", {n: 1.0 for n in ("pancudo", "forte", "magrelo", "gordo_obeso")}))
            line = []
            for label, w in combos:
                e = max(wrist_error(body, hand, 1, w), wrist_error(body, hand, -1, w))
                worst = max(worst, e)
                line.append(f"{label}={e:.6f}")
            print(f"  {gender}/{mode}: " + " ".join(line))
    print(f"  PIOR erro pulso<->mao: {worst:.6f}")
