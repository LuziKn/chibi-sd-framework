"""
Gerador procedural de pack inicial Chibi SD v1 (Python stdlib — zero dependências).
Objetivo: gerar assets/chibi_sd_pack.json para testar imediatamente o viewer,
morph targets, mãos modulares, presets de cabelo, cabelo por espinha e validador
antes da substituição pela malha final esculpida no Blender (export_chibi_pack.py).

Uso:
  python tools/build_preview_pack.py
"""

import json
import math
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "chibi_sd_pack.json"
ROUND_DIGITS = 5
EPSILON = 1e-5

WRIST_RADIAL = {
    "pancudo": 0.10,
    "forte": 0.20,
    "magrelo": -0.22,
    "gordo_obeso": 0.28,
}


def bump_weight(x, center, width):
    """Envelope em cosseno elevado (1 no centro, 0 fora de +-width)."""
    d = abs(x - center)
    if d >= width:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * d / width))


# Envelopes do morph `forte` no braco: (centro, largura, amplitude) em frac
# (0 = cavidade do ombro, 1 = punho). Calibrados pelos fracs reais dos 8 aneis
# (0.130 / 0.299 / 0.407 / 0.553 / 0.628 / 0.702 / 0.845 / 1.000):
#  - deltoide   (frac 0.04-0.28, pico ~0.13): male +0.44, female +0.29
#  - biceps     (frac 0.30-0.54, pico ~0.41): male +0.41, female +0.29
#  - dip female (frac ~0.30) para o anel 1 cair a ~+0.13
#  - cotovelo   (frac 0.55-0.64): male ~+0.07-0.10, female ~+0.06-0.08
#  - antebraco  (frac ~0.70-0.85): male +0.335/0.260, female +0.268/0.230
# Em frac=1.0 TODOS os envelopes sao 0 (largura <= 0.16 e centro 0.75) e o
# ganho volta exatamente a WRIST_RADIAL['forte'] (costura pulso<->mao travada).
FORTE_ARM_ENVELOPES = {
    True: {
        "delt": (0.15, 0.12, 0.26),
        "bicep": (0.42, 0.115, 0.22),
        "elbow": (0.59, 0.065, 0.335),
        "fore": (0.75, 0.16, 0.17),
        "dip": (0.305, 0.08, 0.0),
        "up_bias": 0.32,
    },
    False: {
        "delt": (0.15, 0.12, 0.10),
        "bicep": (0.42, 0.115, 0.09),
        "elbow": (0.595, 0.065, 0.385),
        "fore": (0.75, 0.16, 0.085),
        "dip": (0.25, 0.08, -0.07),
        "up_bias": 0.32,
    },
}


def forte_env(frac, key, is_male):
    c, w, amp = FORTE_ARM_ENVELOPES[is_male][key]
    return amp * bump_weight(frac, c, w)


def forte_arm_scale(frac, is_male):
    """Ganho radial total do morph forte no braco (frac 0=cavidade, 1=punho)."""
    s = WRIST_RADIAL["forte"]
    for key in ("delt", "bicep", "dip", "fore"):
        s += forte_env(frac, key, is_male)
    s -= forte_env(frac, "elbow", is_male)
    return s


def smoothstep(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def v_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a):
    return math.sqrt(v_dot(a, a))


def v_norm(a, fallback=(0.0, 1.0, 0.0)):
    l = v_len(a)
    if l < 1e-9:
        return fallback
    return (a[0] / l, a[1] / l, a[2] / l)


def v_avg(points):
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


class MeshBuilder:
    def __init__(self, source_name, space="world"):
        self.source_name = source_name
        self.space = space
        self.verts = []
        self.meta = []
        self.faces = []
        self.face_uvs = []
        self.use_uvs = False

    def add_vert(self, x, y, z, meta=None):
        idx = len(self.verts)
        self.verts.append([float(x), float(y), float(z)])
        self.meta.append(meta if meta is not None else {})
        return idx

    def _orient_face(self, idxs, ref_center, uvs=None):
        if ref_center is None or len(idxs) < 3:
            return idxs, uvs
        v0 = self.verts[idxs[0]]
        v1 = self.verts[idxs[1]]
        v2 = self.verts[idxs[2]]
        n = v_cross(v_sub(v1, v0), v_sub(v2, v0))
        if v_len(n) < 1e-10:
            return idxs, uvs
        fc = v_avg([self.verts[i] for i in idxs])
        if v_dot(n, v_sub(fc, ref_center)) < 0.0:
            idxs = list(reversed(idxs))
            if uvs is not None:
                uvs = list(reversed(uvs))
        return idxs, uvs

    def add_face(self, idxs, ref_center=None, uvs=None):
        idxs, uvs = self._orient_face(list(idxs), ref_center, list(uvs) if uvs is not None else None)
        self.faces.append(idxs)
        if uvs is not None:
            self.use_uvs = True
            self.face_uvs.append(uvs)
        elif self.use_uvs:
            self.face_uvs.append([[0.0, 0.0] for _ in idxs])

    def add_ring_tube(self, rings, cap_bottom=False, cap_top=False, uv_fn=None, skip_quad_fn=None):
        for r_i in range(len(rings) - 1):
            r0 = rings[r_i]
            r1 = rings[r_i + 1]
            n = len(r0)
            valid_pts = [self.verts[i] for i in r0 if i is not None] + [self.verts[i] for i in r1 if i is not None]
            ref = v_avg(valid_pts)
            for k in range(n):
                if skip_quad_fn and skip_quad_fn(r_i, k):
                    continue
                kn = (k + 1) % n
                quad = [r0[k], r0[kn], r1[kn], r1[k]]
                uvs = [uv_fn(self.verts[i]) for i in quad] if uv_fn else None
                self.add_face(quad, ref_center=ref, uvs=uvs)

        if cap_bottom and len(rings) >= 2:
            r0 = rings[0]
            c0 = v_avg([self.verts[i] for i in r0])
            c1 = v_avg([self.verts[i] for i in rings[1]])
            ci = self.add_vert(*c0, meta=self.meta[r0[0]].copy())
            n = len(r0)
            for k in range(n):
                kn = (k + 1) % n
                tri = [ci, r0[kn], r0[k]]
                uvs = [uv_fn(self.verts[i]) for i in tri] if uv_fn else None
                self.add_face(tri, ref_center=c1, uvs=uvs)

        if cap_top and len(rings) >= 2:
            rt = rings[-1]
            ct = v_avg([self.verts[i] for i in rt])
            cp = v_avg([self.verts[i] for i in rings[-2]])
            ci = self.add_vert(*ct, meta=self.meta[rt[0]].copy())
            n = len(rt)
            for k in range(n):
                kn = (k + 1) % n
                tri = [ci, rt[k], rt[kn]]
                uvs = [uv_fn(self.verts[i]) for i in tri] if uv_fn else None
                self.add_face(tri, ref_center=cp, uvs=uvs)

    def add_loft(self, spine, pref_normal=(0.0, 0.0, 1.0), sides=4, cap_root=True, tip_point=False, tag=None):
        """Constroi tubo/mecha fechada ao longo de uma lista [(pos, w, t), ...]."""
        if len(spine) < 2:
            return
        n_ref = v_norm(pref_normal, (0.0, 0.0, 1.0))
        pts = [s[0] for s in spine]
        rings = []

        for i, (p, w, t) in enumerate(spine):
            if i == 0:
                tangent = v_sub(pts[1], pts[0])
            elif i == len(pts) - 1:
                tangent = v_sub(pts[-1], pts[-2])
            else:
                tangent = v_sub(pts[i + 1], pts[i - 1])
            tangent = v_norm(tangent, (0.0, -1.0, 0.0))

            fwd = v_sub(n_ref, v_scale(tangent, v_dot(n_ref, tangent)))
            if v_len(fwd) < 1e-5:
                alt = (1.0, 0.0, 0.0) if abs(tangent[0]) < 0.9 else (0.0, 0.0, 1.0)
                fwd = v_sub(alt, v_scale(tangent, v_dot(alt, tangent)))
            fwd = v_norm(fwd)
            right = v_norm(v_cross(fwd, tangent))

            if tip_point and i == len(spine) - 1:
                rings.append([self.add_vert(*p, meta={"part": tag} if tag else {})])
                continue

            ring = []
            for k in range(sides):
                ang = (k / sides) * math.tau
                vx = p[0] + right[0] * (math.cos(ang) * w * 0.5) + fwd[0] * (math.sin(ang) * t * 0.5)
                vy = p[1] + right[1] * (math.cos(ang) * w * 0.5) + fwd[1] * (math.sin(ang) * t * 0.5)
                vz = p[2] + right[2] * (math.cos(ang) * w * 0.5) + fwd[2] * (math.sin(ang) * t * 0.5)
                ring.append(self.add_vert(vx, vy, vz, meta={"part": tag} if tag else {}))
            rings.append(ring)

        if cap_root and len(rings[0]) >= 3:
            r0 = rings[0]
            c0 = v_avg([self.verts[i] for i in r0])
            c1 = v_avg([self.verts[i] for i in rings[1]])
            ci = self.add_vert(*c0, meta={"part": tag} if tag else {})
            for k in range(len(r0)):
                self.add_face([ci, r0[(k + 1) % len(r0)], r0[k]], ref_center=c1)

        for i in range(len(rings) - 1):
            r0 = rings[i]
            r1 = rings[i + 1]
            if len(r1) == 1:
                tip = r1[0]
                c0 = v_avg([self.verts[idx] for idx in r0])
                for k in range(len(r0)):
                    self.add_face([r0[k], r0[(k + 1) % len(r0)], tip], ref_center=c0)
            else:
                ref = v_avg([v_avg([self.verts[idx] for idx in r0]), v_avg([self.verts[idx] for idx in r1])])
                for k in range(len(r0)):
                    kn = (k + 1) % len(r0)
                    self.add_face([r0[k], r0[kn], r1[kn], r1[k]], ref_center=ref)

        if len(rings[-1]) >= 3:
            rl = rings[-1]
            cl = v_avg([self.verts[i] for i in rl])
            cp = v_avg([self.verts[i] for i in rings[-2]])
            ci = self.add_vert(*cl, meta={"part": tag} if tag else {})
            for k in range(len(rl)):
                self.add_face([ci, rl[k], rl[(k + 1) % len(rl)]], ref_center=cp)

    def add_box_oriented(self, center, u, v, w, hu, hv, hw):
        corners = []
        for su in (-1, 1):
            for sv in (-1, 1):
                for sw in (-1, 1):
                    p = (
                        center[0] + u[0] * hu * su + v[0] * hv * sv + w[0] * hw * sw,
                        center[1] + u[1] * hu * su + v[1] * hv * sv + w[1] * hw * sw,
                        center[2] + u[2] * hu * su + v[2] * hv * sv + w[2] * hw * sw,
                    )
                    corners.append(self.add_vert(*p))
        quads = [
            [0, 1, 3, 2],
            [4, 6, 7, 5],
            [0, 2, 6, 4],
            [1, 5, 7, 3],
            [0, 4, 5, 1],
            [2, 3, 7, 6],
        ]
        for q in quads:
            self.add_face([corners[i] for i in q], ref_center=center)

    def to_dict(self, morphs=None):
        data = {
            "sourceObject": self.source_name,
            "space": self.space,
            "verts": [[round(c, ROUND_DIGITS) for c in v] for v in self.verts],
            "faces": self.faces,
            "morphs": morphs if morphs is not None else {},
        }
        if self.use_uvs:
            data["faceUvs"] = [
                [[round(u, ROUND_DIGITS), round(v, ROUND_DIGITS)] for (u, v) in fuv]
                for fuv in self.face_uvs
            ]
        return data


def add_sole_cap(mb, ring, foot_cx, foot_cz, ref_up, scale=0.55):
    """Fecha a sola com anel interno em quads + leque simétrico curto.

    Cada vértice interno herda o y do externo correspondente, então a
    superfície acompanha o arco feminino e permanece perfeitamente plana
    em y=-0.860 no masculino (sem leque radial grande nem cunha torcida).
    """
    n = len(ring)
    inner = []
    for i in ring:
        x, y, z = mb.verts[i]
        inner.append(mb.add_vert(
            foot_cx + (x - foot_cx) * scale, y, foot_cz + (z - foot_cz) * scale,
            meta=mb.meta[i].copy()))
    for k in range(n):
        kn = (k + 1) % n
        mb.add_face([ring[k], inner[k], inner[kn], ring[kn]], ref_center=ref_up)
    c = v_avg([mb.verts[i] for i in inner])
    ci = mb.add_vert(c[0], c[1], c[2], meta=mb.meta[inner[0]].copy())
    for k in range(n):
        kn = (k + 1) % n
        mb.add_face([ci, inner[kn], inner[k]], ref_center=ref_up)


def build_body(gender):
    is_male = gender == "male"
    mb = MeshBuilder(f"BODY_{'MALE' if is_male else 'FEMALE'}_MASTER", space="world")

    # 1. Tronco + quadril + pescoço contínuos (ombros com progressão convexa sem prateleira)
    # (y, rx, rz_front, rz_back, cz, bust_push)
    if is_male:
        torso_levels = [
            (-0.548, 0.126, 0.078, 0.084, 0.000, 0.000),  # li=0: base da pelve (soldada nas pernas)
            (-0.522, 0.130, 0.082, 0.088, 0.000, 0.000),  # li=1: quadril baixo
            (-0.506, 0.128, 0.081, 0.086, 0.000, 0.000),  # NOVO: curva inferior do glúteo (sem prateleira)
            (-0.486, 0.126, 0.080, 0.084, 0.000, 0.000),  # li=2: quadril médio
            (-0.448, 0.120, 0.078, 0.080, 0.000, 0.000),  # li=3: transição quadril-cintura
            (-0.424, 0.119, 0.079, 0.078, 0.001, 0.000),  # NOVO: abdômen/lombar
            (-0.400, 0.118, 0.080, 0.076, 0.002, 0.000),  # li=4: cintura
            (-0.377, 0.119, 0.082, 0.077, 0.003, 0.000),  # NOVO: meio do abdômen
            (-0.356, 0.120, 0.084, 0.078, 0.004, 0.000),  # li=5: base da axila
            (-0.312, 0.126, 0.084, 0.078, 0.004, 0.000),  # meio do ombro (furo 2x2)
            (-0.265, 0.118, 0.080, 0.074, 0.002, 0.000),  # topo da cavidade do ombro (hole_li+1)
            (-0.254, 0.102, 0.073, 0.069, 0.001, 0.000),  # topo do ombro (arco trapézio->cavidade)
            (-0.244, 0.086, 0.064, 0.064, 0.000, 0.000),  # trapézio
            (-0.230, 0.056, 0.054, 0.054, 0.000, 0.000),  # base do pescoço
            (-0.180, 0.056, 0.054, 0.054, 0.000, 0.000),  # li=10: topo pescoço (travado)
        ]
    else:
        torso_levels = [
            (-0.556, 0.122, 0.074, 0.078, -0.002, 0.000), # li=0: base da pelve (soldada nas pernas)
            (-0.526, 0.126, 0.076, 0.083, -0.002, 0.000), # li=1: quadril mais largo (arredondado)
            (-0.507, 0.123, 0.075, 0.082, -0.001, 0.000), # NOVO: curva inferior do glúteo
            (-0.488, 0.120, 0.073, 0.080,  0.000, 0.000), # li=2: curva média do quadril
            (-0.448, 0.104, 0.068, 0.072,  0.003, 0.000), # li=3: transição suave cintura-quadril
            (-0.424, 0.096, 0.067, 0.069,  0.005, 0.000), # NOVO: abdômen/lombar
            (-0.400, 0.088, 0.066, 0.066,  0.006, 0.000), # li=4: cintura
            (-0.377, 0.096, 0.070, 0.066,  0.007, 0.007), # NOVO: meio do abdômen
            (-0.354, 0.104, 0.074, 0.066,  0.007, 0.014), # li=5: base da axila
            (-0.333, 0.106, 0.075, 0.066,  0.006, 0.018), # abaixo do busto (vinco suave)
            (-0.312, 0.104, 0.074, 0.066,  0.005, 0.020), # meio do ombro / busto (furo 2x2)
            (-0.260, 0.098, 0.070, 0.064,  0.002, 0.004), # topo da cavidade do ombro (hole_li+1)
            (-0.252, 0.085, 0.063, 0.058,  0.001, 0.000), # topo do ombro (arco trapézio->cavidade)
            (-0.243, 0.072, 0.054, 0.054,  0.000, 0.000), # trapézio
            (-0.230, 0.044, 0.044, 0.044,  0.000, 0.000), # li=9: base do pescoço
            (-0.180, 0.044, 0.044, 0.044,  0.000, 0.000), # li=10: topo pescoço (travado)
        ]

    n_seg = 16
    # Furo 2x2 do ombro na linha y=-0.312; vizinhos com estreitamento suave
    # (0.94/0.97/0.95 nas colunas 4 e 12) para reduzir o vinco diagonal
    # no peitoral e na escápula em volta do furo.
    hole_li = next(i for i, lv in enumerate(torso_levels) if abs(lv[0] + 0.312) < 1e-9)
    torso_rings = []
    for li, (y, rx, rzf, rzb, cz, bust) in enumerate(torso_levels):
        ring = []
        locked = li == len(torso_levels) - 1
        for k in range(n_seg):
            if li == hole_li and k in (4, 12):
                ring.append(None)
                continue
            ang = (k / n_seg) * math.tau
            sx = math.sin(ang)
            ca = math.cos(ang)
            narrow = 1.0
            if k in (3, 5, 11, 13):
                # arredonda os cantos frente/tras da cavidade para dentro em X
                # (0.92-0.94 na regiao da cavidade); k=4 nao e mais estreitado
                # para o topo da cavidade nunca ficar mais estreito que a axila
                if li == hole_li - 1:
                    narrow = 0.965
                elif li == hole_li:
                    narrow = 0.92
                elif li == hole_li + 1:
                    narrow = 0.92
                elif li == hole_li + 2:
                    narrow = 0.94
            rx_v = rx * narrow
            x = sx * rx_v
            rz = rzf if ca >= 0 else rzb
            z = cz + ca * rz
            if bust > 0 and ca > 0.20:
                cup = math.exp(-((abs(sx) - 0.35) / 0.32) ** 2)
                z += bust * ca * (0.45 + 0.55 * cup)
            ring.append(mb.add_vert(x, y, z, meta={
                "part": "torso",
                "sx": sx,
                "ca": ca,
                "y": y,
                "cz": cz,
                "locked": locked,
            }))
        torso_rings.append(ring)

    skip_shoulder = lambda r_i, k: r_i in (hole_li - 1, hole_li) and k in (3, 4, 11, 12)
    mb.add_ring_tube(torso_rings, cap_bottom=False, cap_top=True, skip_quad_fn=skip_shoulder)

    # 2. Pelve (entrepernas em 8 quads) + Pernas SOLDADAS em furos de 10 vértices + calçados
    if is_male:
        yc_fb, yc_m = -0.568, -0.570
        cz_pelv, z_cf, z_cb = 0.000, 0.044, -0.046
        ix_fb, ix_m = 0.018, 0.014
        cx_hip = 0.078
    else:
        yc_fb, yc_m = -0.568, -0.570
        cz_pelv, z_cf, z_cb = -0.002, 0.042, -0.046
        ix_fb, ix_m = 0.016, 0.012
        cx_hip = 0.067

    c_f = mb.add_vert(0.0, yc_fb, z_cf, meta={"part": "crotch", "side": 0, "sx": 0.0, "ca": 0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})
    c_m = mb.add_vert(0.0, yc_m, cz_pelv, meta={"part": "crotch", "side": 0, "sx": 0.0, "ca": 0.0, "y": yc_m, "cx_hip": cx_hip, "locked": False})
    c_b = mb.add_vert(0.0, yc_fb, z_cb, meta={"part": "crotch", "side": 0, "sx": 0.0, "ca": -0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})

    # Ponto médio da linha do entrepernas nas costas (cleft), puxado 6 mm
    # para trás: arredonda o encontro em V das coxas em vez de linha reta.
    m_c = mb.add_vert(0.0, (yc_m + yc_fb) * 0.5, (cz_pelv + z_cb) * 0.5 - 0.006, meta={"part": "crotch", "side": 0, "sx": 0.0, "ca": -0.35, "y": (yc_m + yc_fb) * 0.5, "cx_hip": cx_hip, "locked": False})

    i_fL = mb.add_vert(ix_fb, yc_fb, z_cf, meta={"part": "crotch", "side": 1, "sx": 0.15, "ca": 0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})
    i_mL = mb.add_vert(ix_m, yc_m, cz_pelv, meta={"part": "crotch", "side": 1, "sx": 0.12, "ca": 0.0, "y": yc_m, "cx_hip": cx_hip, "locked": False})
    i_bL = mb.add_vert(ix_fb, yc_fb, z_cb, meta={"part": "crotch", "side": 1, "sx": 0.15, "ca": -0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})

    i_fR = mb.add_vert(-ix_fb, yc_fb, z_cf, meta={"part": "crotch", "side": -1, "sx": -0.15, "ca": 0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})
    i_mR = mb.add_vert(-ix_m, yc_m, cz_pelv, meta={"part": "crotch", "side": -1, "sx": -0.12, "ca": 0.0, "y": yc_m, "cx_hip": cx_hip, "locked": False})
    i_bR = mb.add_vert(-ix_fb, yc_fb, z_cb, meta={"part": "crotch", "side": -1, "sx": -0.15, "ca": -0.7, "y": yc_fb, "cx_hip": cx_hip, "locked": False})

    r0 = torso_rings[0]
    crotch_ref = (0.0, -0.45, 0.0)
    crotch_quads = [
        # Esquerda (+X)
        [r0[0], c_f, i_fL, r0[1]],
        [c_f, c_m, i_mL, i_fL],
        # Direita (-X)
        [r0[0], r0[15], i_fR, c_f],
        [c_f, i_fR, i_mR, c_m],
        # Costas (fora do V, que é dividido por m_c abaixo)
        [c_b, r0[8], r0[7], i_bL],
        [c_b, i_bR, r0[9], r0[8]],
    ]
    for q in crotch_quads:
        mb.add_face(q, ref_center=crotch_ref)
    # Encontro em V das costas arredondado por m_c (tri + quad por lado,
    # triangulação EXATAMENTE espelhada: lado -X = espelho do lado +X)
    mb.add_face([c_m, m_c, i_mL], ref_center=crotch_ref)
    mb.add_face([m_c, c_b, i_bL, i_mL], ref_center=crotch_ref)
    mb.add_face([c_m, m_c, i_mR], ref_center=crotch_ref)
    mb.add_face([m_c, c_b, i_bR, i_mR], ref_center=crotch_ref)

    for side in (1, -1):
        tag_leg = "leg_L" if side == 1 else "leg_R"
        if side == 1:
            leg_hole = [r0[1], r0[2], r0[3], r0[4], r0[5], r0[6], r0[7], i_bL, i_mL, i_fL]
        else:
            leg_hole = [r0[15], r0[14], r0[13], r0[12], r0[11], r0[10], r0[9], i_bR, i_mR, i_fR]

        if is_male:
            leg_levels = [
                (-0.615, 0.078 * side, 0.004, 0.054, 0.060, tag_leg),   # coxa
                (-0.650, 0.083 * side, 0.007, 0.053, 0.056, tag_leg),   # acima do joelho
                (-0.675, 0.087 * side, 0.009, 0.051, 0.053, tag_leg),   # centro do joelho
                (-0.698, 0.089 * side, 0.008, 0.053, 0.055, tag_leg),   # abaixo do joelho
                # panturrilha afunilando de forma continua ate o tornozelo
                # (sem cano/colarinho de bota: base lisa igual ao female)
                (-0.716, 0.090 * side, 0.007, 0.054, 0.055, tag_leg),   # panturrilha
                (-0.734, 0.091 * side, 0.008, 0.051, 0.050, tag_leg),   # afinando para o tornozelo
                (-0.744, 0.092 * side, 0.009, 0.049, 0.047, tag_leg),   # transicao do tornozelo
            ]
            # Pe/bota: fatias horizontais (Y constante), superelipse suave.
            # cx do tornozelo atual = 0.094; cz real do tornozelo = 0.010
            # (a tabela do pe e relativa a cz=0, entao z_back/z_front somam +0.010).
            foot_cx = 0.094
            foot_cz_off = 0.010
            foot_slices = [
                # (y, rx, z_back, z_front, shape_pow)
                (-0.750, 0.048, -0.042, 0.044, 0.90),  # tornozelo
                (-0.790, 0.052, -0.048, 0.072, 0.82),  # inicio do peito do pe
                (-0.812, 0.056, -0.051, 0.100, 0.78),  # dorso medio
                (-0.828, 0.058, -0.052, 0.120, 0.76),  # topo da biqueira
                (-0.844, 0.060, -0.054, 0.128, 0.74),  # topo da borda da sola (welt)
                (-0.860, 0.060, -0.054, 0.128, 0.74),  # base da sola
            ]
        else:
            leg_levels = [
                (-0.586, 0.067 * side, -0.004, 0.052, 0.064, tag_leg),  # coxa
                (-0.622, 0.069 * side,  0.004, 0.047, 0.052, tag_leg),
                (-0.652, 0.071 * side,  0.010, 0.044, 0.048, tag_leg),  # acima do joelho
                (-0.676, 0.072 * side,  0.013, 0.042, 0.046, tag_leg),  # centro do joelho
                (-0.700, 0.073 * side,  0.013, 0.041, 0.045, tag_leg),  # abaixo do joelho
                (-0.732, 0.074 * side,  0.007, 0.038, 0.042, tag_leg),  # panturrilha
            ]
            # cx do tornozelo atual = 0.074; cz real do tornozelo = 0.000.
            foot_cx = 0.074
            foot_cz_off = 0.000
            foot_slices = [
                # (y, rx, z_back, z_front, shape_pow)
                (-0.760, 0.036, -0.036, 0.038, 0.90),  # tornozelo
                (-0.796, 0.039, -0.040, 0.064, 0.82),  # inicio do peito do pe
                (-0.816, 0.042, -0.042, 0.088, 0.78),  # dorso medio
                (-0.832, 0.044, -0.043, 0.102, 0.76),  # topo da biqueira
                (-0.848, 0.045, -0.044, 0.108, 0.74),  # topo da borda da sola (welt)
                (-0.860, 0.045, -0.044, 0.108, 0.74),  # base da sola
            ]

        leg_rings = [leg_hole]
        for y, cx, cz, rx, rz, part in leg_levels:
            ring = []
            for k in range(10):
                # Defasagem -18° alinha cada vértice ao furo da pelve sem torção
                ang = (k / 10 - 0.05) * math.tau
                sx = math.sin(ang) * side
                ca = math.cos(ang)
                ring.append(mb.add_vert(cx + sx * rx, y, cz + ca * rz, meta={
                    "part": part,
                    "side": side,
                    "cx": cx,
                    "cz": cz,
                    "sx": sx,
                    "ca": ca,
                    "y": y,
                }))
            leg_rings.append(ring)

        # Pe/bota reconstruido SO com fatias horizontais (Y constante):
        # nenhum anel eh rotacionado para +Z e nao existe tampa/anel circular
        # virado para +Z. Cada fatia usa superelipse suave (biqueira larga e
        # arredondada, calcanhar cheio) e o mesmo alinhamento de angulo da perna.
        for y, rx, z_back, z_front, shape_pow in foot_slices:
            zb = z_back + foot_cz_off
            zf = z_front + foot_cz_off
            ring = []
            for k in range(10):
                ang = (k / 10 - 0.05) * math.tau
                sx = math.sin(ang) * side
                ca = math.cos(ang)
                u_x = math.copysign(abs(sx) ** shape_pow, sx)
                u_z = math.copysign(abs(ca) ** shape_pow, ca)
                x = foot_cx * side + u_x * rx
                t = 0.5 * (u_z + 1.0)
                z = zb + t * (zf - zb)
                ring.append(mb.add_vert(x, y, z, meta={
                    "part": "boot",
                    "side": side,
                    "cx": foot_cx * side,
                    "cz": 0.5 * (zb + zf),
                    "sx": u_x,
                    "ca": u_z,
                    "y": y,
                }))
            leg_rings.append(ring)

        mb.add_ring_tube(leg_rings, cap_bottom=False, cap_top=False)
        # Sola fechada plana em y = -0.860: quads simetricos + leque horizontal
        # no proprio anel da base (sem caixa/bloco solto, variacao Y = 0).
        base_zb = foot_slices[-1][2] + foot_cz_off
        base_zf = foot_slices[-1][3] + foot_cz_off
        add_sole_cap(
            mb, leg_rings[-1], foot_cx * side, 0.5 * (base_zb + base_zf),
            (foot_cx * side, -0.82, 0.5 * (base_zb + base_zf)), scale=0.55,
        )

    # 3. Braços SOLDADOS com deltoide convexo contínuo (-38° -> -49°)
    wrist_target = (0.30, -0.50, 0.01)
    # Eixo `down` da mão (build_hand): o antebraço termina paralelo a ele para que
    # a costura punho<->palma seja exata, sem rotação nem degrau.
    arm_down = v_norm((0.62, -0.77, 0.12))
    forearm_mid = (
        wrist_target[0] - arm_down[0] * 0.042,
        wrist_target[1] - arm_down[1] * 0.042,
        wrist_target[2] - arm_down[2] * 0.042,
    )
    hole_center_ys = []
    t_follow_root = None
    for side in (1, -1):
        tag_arm = "arm_L" if side == 1 else "arm_R"
        h1 = torso_rings[hole_li + 1]  # linha acima do furo
        h0 = torso_rings[hole_li]      # linha do furo (2 verts ausentes)
        hm = torso_rings[hole_li - 1]  # linha abaixo do furo
        if side == 1:
            hole_ring = [
                h1[4],
                h1[3],
                h0[3],
                hm[3],
                hm[4],
                hm[5],
                h0[5],
                h1[5],
            ]
        else:
            hole_ring = [
                h1[12],
                h1[13],
                h0[13],
                hm[13],
                hm[12],
                hm[11],
                h0[11],
                h1[11],
            ]

        hole_center = v_avg([mb.verts[i] for i in hole_ring])
        hole_center_ys.append(hole_center[1])

        if is_male:
            # 8 anéis após a raiz (furo do ombro): deltoide convexo (arm[0] ~25°)
            # -> deltoide médio -> meio do braço/bíceps -> acima do cotovelo ->
            # reforço do cotovelo -> cotovelo -> meio do antebraço -> punho (exato).
            path = [
                ((0.133 * side, -0.336,  0.005), 0.0420, 0.0410),  # arm[0] deltoide
                ((0.1675 * side, -0.366,  0.002), 0.0400, 0.0385),  # deltoide médio
                ((0.191 * side, -0.383,  0.000), 0.0385, 0.0375),  # meio do braço / bíceps
                ((0.219 * side, -0.411, -0.001), 0.0375, 0.0365),  # acima do cotovelo
                ((0.233 * side, -0.4255, 0.000), 0.0370, 0.0360),  # reforço/divisão do cotovelo
                ((0.247 * side, -0.440,  0.001), 0.0365, 0.0355),  # cotovelo
                ((forearm_mid[0] * side, forearm_mid[1], forearm_mid[2]), 0.0355, 0.0350),  # meio do antebraço
                ((wrist_target[0] * side, wrist_target[1], wrist_target[2]), 0.0325, 0.0325),  # punho: cintura -8.4%/-7.1% vs arm[-2]
            ]
        else:
            path = [
                ((0.121 * side, -0.325,  0.005), 0.0345, 0.0335),  # arm[0] deltoide
                ((0.1445 * side, -0.348,  0.002), 0.0330, 0.0320),  # deltoide médio
                ((0.179 * side, -0.380,  0.001), 0.0320, 0.0310),  # meio do braço / bíceps
                ((0.211 * side, -0.409, -0.001), 0.0305, 0.0295),  # acima do cotovelo
                ((0.227 * side, -0.424,  0.000), 0.0298, 0.0290),  # reforço/divisão do cotovelo
                ((0.242 * side, -0.439,  0.001), 0.0290, 0.0285),  # cotovelo
                ((forearm_mid[0] * side, forearm_mid[1], forearm_mid[2]), 0.0280, 0.0275),  # meio do antebraço
                ((wrist_target[0] * side, wrist_target[1], wrist_target[2]), 0.0257, 0.0257),  # punho: cintura -8.2%/-6.5% vs arm[-2]
            ]

        pts_with_root = [hole_center] + [p[0] for p in path]
        arm_rings = [hole_ring]

        # frac por comprimento de arco real (raiz -> punho): os 8 anéis recebem peso
        # progressivo (incluindo o reforço do cotovelo) sem degraus e o último fica
        # com frac == 1.0 exato, igualando o morph do braço ao da raiz da mão
        # (sem afundamento/sobra na costura).
        arc = [0.0]
        for i in range(1, len(pts_with_root)):
            arc.append(arc[-1] + v_len(v_sub(pts_with_root[i], pts_with_root[i - 1])))
        arc_total = arc[-1] if arc[-1] > EPSILON else 1.0
        if t_follow_root is None:
            t_follow_root = 1.0 - (arc[1] / arc_total)

        for idx, (pt, r_up, r_fwd) in enumerate(path):
            j = idx + 1
            if idx == 0:
                # arm[0] segue a direcao raiz->anel (inclinacao suave ~25°)
                tang = v_sub(pts_with_root[1], pts_with_root[0])
            elif idx < len(path) - 1:
                tang = v_sub(pts_with_root[j + 1], pts_with_root[j - 1])
            else:
                tang = v_sub(pts_with_root[j], pts_with_root[j - 1])
            tang = v_norm(tang)
            fwd = v_norm(v_sub((0, 0, 1), v_scale(tang, v_dot((0, 0, 1), tang))), (0, 0, 1))
            up_axis = v_norm(v_cross(fwd, tang))
            if up_axis[1] < 0.0:
                up_axis = v_scale(up_axis, -1.0)

            frac = arc[j] / arc_total
            if j == len(pts_with_root) - 1:
                frac = 1.0  # costura do punho travada
            ring = []
            for k in range(8):
                ang = (k / 8) * math.tau
                vx = pt[0] + up_axis[0] * math.cos(ang) * r_up + fwd[0] * math.sin(ang) * r_fwd
                vy = pt[1] + up_axis[1] * math.cos(ang) * r_up + fwd[1] * math.sin(ang) * r_fwd
                vz = pt[2] + up_axis[2] * math.cos(ang) * r_up + fwd[2] * math.sin(ang) * r_fwd
                ring.append(mb.add_vert(vx, vy, vz, meta={
                    "part": tag_arm,
                    "side": side,
                    "center": pt,
                    "frac": frac,
                    "fwd": fwd,
                    "up": up_axis,
                    "locked": False,
                }))
            arm_rings.append(ring)

        # Tubo do braco com winding CONSISTENTE em todo o tubo: a banda da raiz
        # (dobra da axila) herda o sentido das bandas seguintes em vez de usar
        # ref_center local (que invertia a face k=3 da raiz). Punho continua
        # aberto (sem cap) para encostar direto na palma da mao.
        start_f = len(mb.faces)
        for r_i in range(len(arm_rings) - 1):
            ra = arm_rings[r_i]
            rb = arm_rings[r_i + 1]
            n = len(ra)
            for k in range(n):
                kn = (k + 1) % n
                mb.faces.append([ra[k], ra[kn], rb[kn], rb[k]])
        ring_centers = [v_avg([mb.verts[i] for i in r]) for r in arm_rings]
        orient_score = 0.0
        for r_i in range(1, len(arm_rings) - 1):
            base_f = start_f + r_i * 8
            band_c = v_scale(v_add(ring_centers[r_i], ring_centers[r_i + 1]), 0.5)
            for k in range(8):
                f = mb.faces[base_f + k]
                p0, p1, p2 = mb.verts[f[0]], mb.verts[f[1]], mb.verts[f[2]]
                fn = v_cross(v_sub(p1, p0), v_sub(p2, p0))
                fc = v_avg([mb.verts[i] for i in f])
                orient_score += v_dot(fn, v_sub(fc, band_c))
        if orient_score < 0.0:
            for fi in range(start_f, len(mb.faces)):
                mb.faces[fi] = list(reversed(mb.faces[fi]))

    # 4. Morph targets sincronizados (ombro -> braço -> punho -> mão)
    morphs = {k: [] for k in ("pancudo", "forte", "magrelo", "gordo_obeso")}

    def push_delta(name, idx, dx, dy, dz):
        if math.sqrt(dx * dx + dy * dy + dz * dz) > EPSILON:
            morphs[name].append([idx, round(dx, ROUND_DIGITS), round(dy, ROUND_DIGITS), round(dz, ROUND_DIGITS)])

    # Centro real da cavidade 2x2 (media dos aneis-raiz dos dois bracos)
    yc_hole = sum(hole_center_ys) / len(hole_center_ys) if hole_center_ys else -0.312
    y_ax = torso_levels[hole_li - 1][0]      # base da axila
    y_h1 = torso_levels[hole_li + 1][0]      # topo da cavidade
    y_trap = torso_levels[hole_li + 3][0]    # trapezio
    y_neck = torso_levels[hole_li + 4][0]    # base do pescoco
    ankle_y = -0.750 if is_male else -0.760
    # sh_shift = (dx lateral, dy no topo da cavidade, dy no trapezio)
    sh_shift = {
        "pancudo":     ( 0.003 if is_male else  0.002,  0.001 if is_male else  0.001,  0.001 if is_male else  0.001),
        "forte":       ( 0.006 if is_male else  0.004,  0.001 if is_male else  0.001,  0.001 if is_male else  0.001),
        "magrelo":     (-0.004 if is_male else -0.003, -0.002 if is_male else -0.0015, 0.001),
        "gordo_obeso": ( 0.007 if is_male else  0.005,  0.001 if is_male else  0.001,  0.001 if is_male else  0.001),
    }
    # dy proprio dos aneis do braco (pequeno: nao levanta a crista do deltoide)
    arm_sh_dy = {
        "pancudo": 0.000,
        "forte": 0.000,
        "magrelo": -0.0005,
        "gordo_obeso": 0.000,
    }

    arm_extra = {
        "pancudo":     0.02 if is_male else 0.02,
        "forte":       0.06 if is_male else 0.04,
        # magrelo: deltoide encolhe pouco (o punho continua em WRIST_RADIAL -0.22)
        "magrelo":     0.24 if is_male else 0.20,
        "gordo_obeso": 0.06 if is_male else 0.05,
    }
    # Fator radial da cavidade do tronco sincronizado com arm[0]
    t_root = t_follow_root if t_follow_root is not None else 1.0
    rad_root = {
        name: WRIST_RADIAL[name] + arm_extra[name] * t_root
        for name in ("pancudo", "forte", "magrelo", "gordo_obeso")
    }
    # forte: a cavidade do tronco acompanha exatamente o anel arm[0] do braco
    aux_root_frac = max(0.0, min(1.0, 1.0 - t_root))
    rad_root["forte"] = forte_arm_scale(aux_root_frac, is_male)

    leg_scale = {
        "pancudo":     0.10,
        "forte":       0.24 if is_male else 0.18,
        "magrelo":    -0.28,
        "gordo_obeso": 0.32,
    }

    for idx, v in enumerate(mb.verts):
        m = mb.meta[idx]
        part = m.get("part", "")
        if m.get("locked"):
            continue
        x, y, z = v

        # --- TORSO (cavidade do ombro escala junto com o braço via w_lat = sx^2) ---
        if part == "torso" and y < -0.232:
            sx, ca = m["sx"], m["ca"]
            cz = m.get("cz", 0.0)
            side_sh = 1.0 if sx > 0 else (-1.0 if sx < 0 else 0.0)
            # pesos verticais da regiao do ombro (cavidade abaixo do topo,
            # topo da cavidade e trapezio) para nenhum morph criar aba/prateleira
            w_low = smoothstep(y_ax - 0.02, yc_hole, y)
            w_top = w_low * smoothstep(yc_hole, y_h1, y) * (1.0 - smoothstep(y_h1, y_trap, y))
            w_tr = smoothstep(y_h1, y_trap, y) * (1.0 - smoothstep(y_trap, y_neck + 0.001, y))
            w_cav = max(0.0, w_low - w_top - w_tr)
            # dx lateral: cavidade cheia, topo da cavidade reduzido (0.30) e
            # trapezio moderado (0.55) — forte nao reabre a ombreira
            w_sh = w_cav + 0.30 * w_top + 0.55 * w_tr
            # expansao radial so abaixo do topo da cavidade (nao levanta a crista)
            w_sh_y = smoothstep(y_ax - 0.01, yc_hole, y) * (1.0 - smoothstep(yc_hole, y_h1, y))
            w_lat = sx * sx
            hy = y - yc_hole
            hip_w = 1.0 - smoothstep(-0.556, -0.450, y)

            # Pancudo
            g_pan = math.exp(-((y + 0.455) / 0.088) ** 2)
            r_pan = rad_root["pancudo"] * w_sh_y * w_lat
            dx_p = sx * (0.018 if is_male else 0.014) * g_pan + side_sh * sh_shift["pancudo"][0] * w_sh * t_root
            dy_p = (sh_shift["pancudo"][1] * w_top + sh_shift["pancudo"][2] * w_tr) * t_root + hy * r_pan
            dz_p = (0.072 if is_male else 0.056) * g_pan * max(0.0, ca + 0.10) + (z - cz) * r_pan
            push_delta("pancudo", idx, dx_p, dy_p, dz_p)

            # Gordo_obeso
            g_ob = math.exp(-((y + 0.465) / 0.095) ** 2)
            r_ob = rad_root["gordo_obeso"] * w_sh_y * w_lat
            dx_ob = sx * ((0.044 if is_male else 0.040) * g_ob + 0.004 * hip_w) + side_sh * sh_shift["gordo_obeso"][0] * w_sh * t_root
            dy_ob = -0.022 * g_ob * max(0.0, ca) + (sh_shift["gordo_obeso"][1] * w_top + sh_shift["gordo_obeso"][2] * w_tr) * t_root + hy * r_ob
            dz_ob = (0.122 if is_male else 0.100) * g_ob * max(0.0, ca + 0.06) + (z - cz) * r_ob
            if ca < -0.3 and -0.52 < y < -0.43:
                dz_ob -= 0.014 * abs(ca) * g_ob
            push_delta("gordo_obeso", idx, dx_ob, dy_ob, dz_ob)

            # Forte
            w_chest = math.exp(-((y + 0.330) / 0.055) ** 2)
            r_f = rad_root["forte"] * w_sh_y * w_lat
            dx_f = sx * (0.013 if is_male else 0.010) * hip_w + side_sh * sh_shift["forte"][0] * w_sh * t_root
            dy_f = (sh_shift["forte"][1] * w_top + sh_shift["forte"][2] * w_tr) * t_root + hy * r_f
            dz_f = (z - cz) * r_f
            if ca > 0.20:
                dz_f += (0.028 if is_male else 0.013) * w_chest * ca
            elif ca < -0.20:
                dz_f -= (0.024 if is_male else 0.014) * w_chest * abs(ca)
            # apoio sutil do trapezio no novo deltoide (sem mexer na silhueta XY)
            dz_f += (0.005 if is_male else 0.004) * w_tr * max(0.0, ca)
            if -0.50 <= y < -0.36 and ca > 0.35:
                ab_fade = smoothstep(-0.50, -0.45, y) * (1.0 - smoothstep(-0.40, -0.36, y))
                ab_wave = 0.5 + 0.5 * math.sin((y + 0.50) * 55.0)
                dz_f += (0.012 if is_male else 0.006) * ab_fade * ab_wave * ca
            push_delta("forte", idx, dx_f, dy_f, dz_f)

            # Magrelo
            slim = math.exp(-((y + 0.435) / 0.095) ** 2)
            r_m = rad_root["magrelo"] * w_sh_y * w_lat
            dx_m = sx * (-(0.010 if is_male else 0.008) * slim - (0.010 if is_male else 0.014) * hip_w) + side_sh * sh_shift["magrelo"][0] * w_sh * t_root
            dy_m = (sh_shift["magrelo"][1] * w_top + sh_shift["magrelo"][2] * w_tr) * t_root + hy * r_m
            dz_m = -z * (0.14 * slim + 0.08 * hip_w) + (z - cz) * r_m
            if -0.39 <= y <= -0.32 and ca > 0.30:
                dz_m += 0.010 * ca * math.exp(-((y + 0.355) / 0.032) ** 2)
            if -0.35 <= y <= -0.28 and ca < -0.30:
                dz_m -= 0.012 * abs(ca) * math.exp(-((y + 0.315) / 0.032) ** 2)
            push_delta("magrelo", idx, dx_m, dy_m, dz_m)

        # --- BRAÇOS (sincronizados com a cavidade 2x2 e WRIST_RADIAL) ---
        # `frac` vem do comprimento de arco dos 8 anéis (raiz -> punho), então
        # t_follow decai de forma contínua até 0.0 no punho: mesmo escalonamento
        # da raiz da mão, sem degraus entre anéis (inclusive no reforço do cotovelo)
        # nem afundamento na costura.
        elif part in ("arm_L", "arm_R"):
            frac = m["frac"]
            t_follow = 1.0 - frac
            side = m["side"]
            cx, cy, cz = m["center"]
            rx, ry, rz = x - cx, y - cy, z - cz
            fwd_l = m.get("fwd", (0.0, 0.0, 1.0))
            off_len = math.sqrt(rx * rx + ry * ry + rz * rz)
            fdot = ((rx * fwd_l[0] + ry * fwd_l[1] + rz * fwd_l[2]) / off_len) if off_len > 1e-9 else 0.0
            for name in ("pancudo", "forte", "magrelo", "gordo_obeso"):
                shx = sh_shift[name][0]
                shy = arm_sh_dy[name]
                if name == "forte":
                    rad_s = forte_arm_scale(frac, is_male)
                    up_l = m.get("up", (0.0, 1.0, 0.0))
                    udot = ((rx * up_l[0] + ry * up_l[1] + rz * up_l[2]) / off_len) if off_len > 1e-9 else 0.0
                    d_env = forte_env(frac, "delt", is_male)
                    # cupula do deltoide em +up (e menos na axila, udot < 0),
                    # levemente tambem em +-fwd
                    rad_s += d_env * (FORTE_ARM_ENVELOPES[is_male]["up_bias"] * udot + 0.05 * abs(fdot))
                    # vies sutil: biceps em +fwd, triceps em -fwd (7 e 5% do envelope)
                    b_env = forte_env(frac, "bicep", is_male)
                    rad_s += b_env * (0.07 * max(0.0, fdot) + 0.05 * max(0.0, -fdot))
                else:
                    rad_s = WRIST_RADIAL[name] + arm_extra[name] * t_follow
                push_delta(
                    name,
                    idx,
                    rx * rad_s + shx * side * t_follow,
                    ry * rad_s + shy * t_follow,
                    rz * rad_s,
                )

        # --- ENTREPERNAS (acompanha quadril/coxa sem cruzar a linha X=0) ---
        elif part == "crotch":
            side = m["side"]
            ca = m["ca"]
            for name in ("pancudo", "forte", "magrelo", "gordo_obeso"):
                s = leg_scale[name]
                dx_c = 0.0
                if side != 0:
                    rx_c = x - m["cx_hip"] * side
                    dx_c = rx_c * s * (0.20 if s > 0.0 else 0.35)
                dz_c = z * s * 0.25
                if name == "gordo_obeso" and ca > 0.0:
                    dz_c += 0.022 * ca
                push_delta(name, idx, dx_c, 0.0, dz_c)

        # --- PERNAS + BOTA (crescimento interno suavizado para nunca atravessar X=0) ---
        # Inclui cano (boot_cuff) e bota (boot) para os morphs interpolarem
        # sem degrau sobre TODOS os anéis novos (joelho, tornozelo, biqueira).
        elif part in ("leg_L", "leg_R", "boot_cuff_L", "boot_cuff_R", "boot"):
            cx, cz = m["cx"], m["cz"]
            side = m["side"]
            rx, rz = x - cx, z - cz
            is_inner = (rx * side) < 0.0
            # atenua o fator radial gradualmente ate o tornozelo (pe/bota sem torcao)
            atten = 1.0 - smoothstep(-0.70, ankle_y, y)
            if atten <= 1e-6:
                continue
            for name in ("pancudo", "forte", "magrelo", "gordo_obeso"):
                s = leg_scale[name] * atten
                sx_leg = s * 0.45 if (is_inner and s > 0.0) else s
                push_delta(name, idx, rx * sx_leg, 0.0, rz * s)

    return mb.to_dict(morphs=morphs)


def build_footwear(gender):
    """Calcado OPCIONAL separado do corpo base (nao soldado), exportado em pack.footwear.

    - male: bota com cano/colarinho em volta da canela (folga 0.005-0.012 m),
      parede de 0.006-0.008 m, pe em fatias horizontais com 0.011 m de margem e
      sola plana em y=-0.860.
    - female: sapato baixo com bocal em volta do peito do pe (folga 0.005 m) e
      sola plana em y=-0.860.
    Os aneis do cano usam a mesma tag `leg_L/leg_R` e o mesmo centro (cx, cz, y)
    da perna, entao os morphs (magrelo/forte/gordo_obeso) escalam calcado e
    perna juntos e a folga nunca fecha nem atravessa a pele.
    """
    is_male = gender == "male"
    mb = MeshBuilder(f"FOOTWEAR_{'BOTA_MALE' if is_male else 'SAPATO_FEMALE'}", space="world")
    clearance = 0.005
    if is_male:
        foot_cx = 0.094
        foot_cz_off = 0.010
        # (y, cx, cz, rx, rz) do cano externo (pele + folga + parede)
        cuff_outer = [
            (-0.688, 0.0885, 0.0085, 0.0640, 0.0660),
            (-0.716, 0.0900, 0.0070, 0.0655, 0.0665),
            (-0.734, 0.0910, 0.0080, 0.0625, 0.0615),
        ]
        # interior do colarinho: anel superior + parede interna curta
        cuff_inner = [
            (-0.688, 0.0885, 0.0085, 0.0574, 0.0594),
            (-0.700, 0.0891, 0.0079, 0.0581, 0.0600),
        ]
        # pe externo (y, rx, z_back, z_front, pow) = fatia base + 0.011 m
        foot_outer = [
            (-0.750, 0.059, -0.053, 0.055, 0.90),
            (-0.790, 0.063, -0.059, 0.083, 0.82),
            (-0.812, 0.067, -0.062, 0.111, 0.78),
            (-0.828, 0.069, -0.063, 0.131, 0.76),
            (-0.844, 0.071, -0.065, 0.139, 0.74),
            (-0.860, 0.071, -0.065, 0.139, 0.74),
        ]
        ankle_y = -0.750
    else:
        foot_cx = 0.074
        foot_cz_off = 0.000
        cuff_outer = [
            (-0.798, 0.0740, 0.0129, 0.0502, 0.0636),
        ]
        cuff_inner = [
            (-0.798, 0.0740, 0.0129, 0.0442, 0.0577),
            (-0.808, 0.0740, 0.0186, 0.0458, 0.0648),
        ]
        foot_outer = [
            (-0.816, 0.053, -0.053, 0.099, 0.78),
            (-0.832, 0.055, -0.054, 0.113, 0.76),
            (-0.848, 0.056, -0.055, 0.119, 0.74),
            (-0.860, 0.056, -0.055, 0.119, 0.74),
        ]
        ankle_y = -0.760

    for side in (1, -1):
        tag_leg = "leg_L" if side == 1 else "leg_R"
        rings = []
        for y, cx, cz, rx, rz in cuff_outer:
            ring = []
            for k in range(10):
                ang = (k / 10 - 0.05) * math.tau
                sx = math.sin(ang) * side
                ca = math.cos(ang)
                ring.append(mb.add_vert(cx * side + sx * rx, y, cz + ca * rz, meta={
                    "part": tag_leg, "side": side, "cx": cx * side, "cz": cz,
                    "sx": sx, "ca": ca, "y": y,
                }))
            rings.append(ring)
        for y, rx, z_back, z_front, shape_pow in foot_outer:
            zb = z_back + foot_cz_off
            zf = z_front + foot_cz_off
            ring = []
            for k in range(10):
                ang = (k / 10 - 0.05) * math.tau
                sx = math.sin(ang) * side
                ca = math.cos(ang)
                u_x = math.copysign(abs(sx) ** shape_pow, sx)
                u_z = math.copysign(abs(ca) ** shape_pow, ca)
                x = foot_cx * side + u_x * rx
                z = zb + 0.5 * (u_z + 1.0) * (zf - zb)
                ring.append(mb.add_vert(x, y, z, meta={
                    "part": tag_leg, "side": side, "cx": foot_cx * side,
                    "cz": 0.5 * (zb + zf), "sx": u_x, "ca": u_z, "y": y,
                }))
            rings.append(ring)
        # parede externa do calcado
        mb.add_ring_tube(rings, cap_bottom=False, cap_top=False)

        # colarinho/bocal: anel de topo (para cima) + parede interna descendo
        # (deixa o bocal aberto sobre a pele, sem tampa atravessando a perna)
        inner_rings = []
        for y, cx, cz, rx, rz in cuff_inner:
            ring = []
            for k in range(10):
                ang = (k / 10 - 0.05) * math.tau
                sx = math.sin(ang) * side
                ca = math.cos(ang)
                ring.append(mb.add_vert(cx * side + sx * rx, y, cz + ca * rz, meta={
                    "part": tag_leg, "side": side, "cx": cx * side, "cz": cz,
                    "sx": sx, "ca": ca, "y": y,
                }))
            inner_rings.append(ring)
        top_out = rings[0]
        top_in = inner_rings[0]
        y_top = cuff_outer[0][0]
        cx0, cz0 = cuff_outer[0][1] * side, cuff_outer[0][2]
        ref_up = (cx0, y_top + 0.25, cz0)
        for k in range(10):
            kn = (k + 1) % 10
            mb.add_face([top_out[k], top_out[kn], top_in[kn], top_in[k]], ref_center=ref_up)
        for k in range(10):
            kn = (k + 1) % 10
            mb.add_face([inner_rings[0][k], inner_rings[0][kn], inner_rings[1][kn], inner_rings[1][k]],
                        ref_center=(cx0, 0.5 * (cuff_inner[0][0] + cuff_inner[1][0]), cz0))
        # sola plana em y = -0.860 (mesma cota do corpo, variacao 0)
        base_zb = foot_outer[-1][2] + foot_cz_off
        base_zf = foot_outer[-1][3] + foot_cz_off
        base_cz = 0.5 * (base_zb + base_zf)
        add_sole_cap(
            mb, rings[-1], foot_cx * side, base_cz,
            (foot_cx * side, -0.80, base_cz), scale=0.55,
        )

    # Morphs: mesmo fator radial das pernas, atenuado ate o tornozelo (pé fixo)
    morphs = {k: [] for k in ("pancudo", "forte", "magrelo", "gordo_obeso")}
    leg_scale = {
        "pancudo":     0.10,
        "forte":       0.24 if is_male else 0.18,
        "magrelo":    -0.28,
        "gordo_obeso": 0.32,
    }
    for idx, v in enumerate(mb.verts):
        m = mb.meta[idx]
        cx, cz = m["cx"], m["cz"]
        side = m["side"]
        y = v[1]
        rx, rz = v[0] - cx, v[2] - cz
        is_inner = (rx * side) < 0.0
        atten = 1.0 - smoothstep(-0.70, ankle_y, y)
        if atten <= 1e-6:
            continue
        for name in ("pancudo", "forte", "magrelo", "gordo_obeso"):
            s = leg_scale[name] * atten
            sx_leg = s * 0.45 if (is_inner and s > 0.0) else s
            dx, dz = rx * sx_leg, rz * s
            if math.sqrt(dx * dx + dz * dz) > EPSILON:
                morphs[name].append([idx, round(dx, ROUND_DIGITS), 0.0, round(dz, ROUND_DIGITS)])
    return mb.to_dict(morphs=morphs)


def build_head(gender):
    is_male = gender == "male"
    mb = MeshBuilder(f"HEAD_{'MALE' if is_male else 'FEMALE'}", space="world")

    uv_fn = lambda v: [
        max(0.0, min(1.0, (v[0] + 0.19) / 0.38)),
        max(0.0, min(1.0, (v[1] + 0.20) / 0.44)),
    ]

    # 1. Crânio + mandíbula (12 lados alinhados à casca add_hair_cap_dome, sem clipping/serrilhado)
    #    16 níveis com curvatura contínua (queixo -> bochecha -> têmpora -> coroa):
    #    topo e base convergem para quase-ponto, sem platôs horizontais.
    # (y, rx, rz_front, rz_back)
    # Perfil (T15): profundidade traseira +22..30% (coroa -> nuca) e frontal
    # +6..10% (testa/bochechas) para max_depth/head_h ~0.85; a nuca arredonda em
    # curva contínua da coroa até o pescoço (sem parede reta). Base levels[0]
    # preservada exatamente (raio/altura do encaixe no pescoço do tronco).
    # Anéis exatos nas alturas faciais: y_eye (linha dos olhos/início do nariz),
    # y_eye+0.048 (sobraancelha) e y_eye-0.052 (base do nariz/bochechas).
    y_eye = -0.004 if is_male else -0.014  # alinhado a n_y_top do nariz
    if is_male:
        # Têmporas e mandíbula firmes; queixo curto levemente reto/chanfrado.
        levels = [
            (-0.212, 0.064, 0.086, 0.053),  # base (inalterada)
            (-0.199, 0.090, 0.110, 0.083),
            (-0.183, 0.118, 0.133, 0.110),
            (-0.163, 0.143, 0.153, 0.134),
            (-0.137, 0.161, 0.164, 0.160),
            (-0.097, 0.174, 0.171, 0.183),
            (-0.056, 0.179, 0.173, 0.196),  # base do nariz/bochechas (y_eye - 0.052)
            (-0.030, 0.180, 0.174, 0.201),  # NOVO: anel intermediário (suaviza a faixa dos olhos)
            (-0.004, 0.181, 0.174, 0.205),  # linha dos olhos (y_eye)
            ( 0.020, 0.180, 0.174, 0.209),  # NOVO: anel intermediário (sobrancelha -> olhos)
            ( 0.044, 0.179, 0.174, 0.213),  # sobrancelha (y_eye + 0.048)
            ( 0.109, 0.172, 0.167, 0.208),
            ( 0.174, 0.155, 0.150, 0.190),
            ( 0.205, 0.128, 0.125, 0.155),
            ( 0.223, 0.098, 0.095, 0.118),
            ( 0.234, 0.060, 0.058, 0.072),
            ( 0.239, 0.026, 0.024, 0.031),
            ( 0.242, 0.010, 0.009, 0.012),
        ]
    else:
        # Bochechas suaves afinando em curva/V delicado até um queixo menor.
        levels = [
            (-0.210, 0.054, 0.080, 0.045),  # base (inalterada)
            (-0.197, 0.076, 0.099, 0.066),
            (-0.181, 0.102, 0.123, 0.094),
            (-0.161, 0.129, 0.144, 0.120),
            (-0.137, 0.149, 0.159, 0.146),
            (-0.097, 0.166, 0.167, 0.175),
            (-0.066, 0.174, 0.171, 0.191),  # y_eye - 0.052
            (-0.040, 0.175, 0.172, 0.197),  # NOVO: anel intermediário (suaviza a faixa dos olhos)
            (-0.014, 0.176, 0.172, 0.202),  # y_eye
            ( 0.010, 0.175, 0.172, 0.206),  # NOVO: anel intermediário (sobrancelha -> olhos)
            ( 0.034, 0.174, 0.171, 0.210),  # y_eye + 0.048
            ( 0.110, 0.167, 0.165, 0.207),
            ( 0.174, 0.150, 0.148, 0.188),
            ( 0.205, 0.123, 0.121, 0.150),
            ( 0.223, 0.090, 0.087, 0.108),
            ( 0.234, 0.056, 0.054, 0.066),
            ( 0.239, 0.024, 0.022, 0.030),
            ( 0.242, 0.010, 0.009, 0.012),
        ]

    # Curva suave da frente do rosto (sem parede reta nem achatamento plano):
    # só age na frente (ca > 0.30) com decaimento suave nas laterais, somando
    # projeção na sobrancelha, recuo na linha dos olhos (gauss LARGA 0.038 —
    # T16 alarga as três gaussians + anéis intermediários para eliminar a
    # faixa horizontal escura/dura na frente do rosto) e retorno nas bochechas
    # descendo em cauda contínua até o queixo.
    # O MESMO helper é chamado em skull_z_at para a raiz do nariz seguir exatamente
    # o anel do crânio (sem flutuar nem abrir fresta).
    if is_male:
        brow_amt, eye_amt, cheek_amt = 0.008, -0.011, 0.004
    else:
        brow_amt, eye_amt, cheek_amt = 0.006, -0.009, 0.004

    def front_z_offset(y_q, ca):
        if ca <= 0.30:
            return 0.0
        t = max(0.0, (ca - 0.30) / 0.70) ** 1.6
        g_brow = math.exp(-((y_q - (y_eye + 0.048)) / 0.036) ** 2)
        g_eye = math.exp(-((y_q - y_eye) / 0.038) ** 2)
        g_cheek = math.exp(-((y_q - (y_eye - 0.052)) / 0.040) ** 2)
        return (brow_amt * g_brow + eye_amt * g_eye + cheek_amt * g_cheek) * t

    # Base da mandíbula em diagonal: queda frontal MENOR (T18: ponta do queixo
    # menos afiada) + recuo frontal da base + nuca recolhida abrem o ângulo
    # inferior (sem bico) e arredondam o submento até a entrada do pescoço,
    # mantendo a base compatível com o encaixe no pescoço.
    chin_drop = 0.0065 if is_male else 0.006
    chin_recede = 0.006 if is_male else 0.005  # recua a base frontal (z) da mandíbula
    nape_tuck = 0.009
    n_seg = 12
    rings = []
    for li, (y, rx, rzf, rzb) in enumerate(levels):
        ring = []
        for k in range(n_seg):
            ang = (k / n_seg) * math.tau
            x = math.sin(ang) * rx
            ca = math.cos(ang)
            z = ca * (rzf if ca >= 0 else rzb)
            # Recuo/projeção suaves apenas na frente do rosto (ver helper acima).
            z += front_z_offset(y, ca)
            vy = y
            if li == 0:
                # Base arredondada: o queixo desce um pouco menos na frente, a
                # base frontal recua (submento arredondado, sem ponta fina) e a
                # nuca recolhe para o pescoço — elimina o degrau horizontal do
                # antigo disco inferior.
                vy = y - chin_drop * max(0.0, ca) + nape_tuck * max(0.0, -ca)
                z -= chin_recede * max(0.0, ca)
            ring.append(mb.add_vert(x, vy, z))
        rings.append(ring)
    mb.add_ring_tube(rings, cap_bottom=True, cap_top=True, uv_fn=uv_fn)

    # Pescoço inclinado integrado na cabeça masculina (sobrepõe topo do tronco sem estrangular)
    if is_male:
        neck_rings = []
        for y, cz, rad in [(-0.255, 0.008, 0.057), (-0.185, -0.004, 0.060)]:
            r = []
            for k in range(8):
                ang = (k / 8) * math.tau
                r.append(mb.add_vert(math.sin(ang) * rad, y, cz + math.cos(ang) * rad))
            neck_rings.append(r)
        mb.add_ring_tube(neck_rings, cap_bottom=True, cap_top=True, uv_fn=uv_fn)

    # Helpers para colar nariz e orelhas exatamente na superfície real do crânio.
    # `levels` tem 4 valores (y, rx, rzf, rzb) e o anel do crânio NÃO aplica
    # achatamento frontal em Z (só ajusta y na base: chin_drop/nape_tuck), então
    # cz = 0.0 e skull_z_at devolve o raio frontal exato do anel.
    def interp_level(y_q):
        if y_q <= levels[0][0]:
            return levels[0][1:]
        if y_q >= levels[-1][0]:
            return levels[-1][1:]
        for i in range(len(levels) - 1):
            y0, *p0 = levels[i]
            y1, *p1 = levels[i + 1]
            if y0 <= y_q <= y1:
                t = (y_q - y0) / (y1 - y0)
                return tuple(p0[j] + (p1[j] - p0[j]) * t for j in range(len(p0)))
        return levels[-1][1:]

    def skull_x_at(y_q, z_q):
        rx, rzf, rzb = interp_level(y_q)
        cz = 0.0
        rz = rzf if (z_q - cz) >= 0 else rzb
        ratio = (z_q - cz) / max(rz, 1e-5)
        return rx * math.sqrt(max(0.05, 1.0 - min(0.95, ratio * ratio)))

    def skull_z_at(y_q, x_q):
        rx, rzf, rzb = interp_level(y_q)
        cz = 0.0
        ratio = x_q / max(rx, 1e-5)
        ca = math.sqrt(max(0.0, 1.0 - min(0.95, ratio * ratio)))
        z_val = cz + rzf * ca
        # IMPORTANTE: repete exatamente o ajuste do loop de `rings` (mesmo
        # front_z_offset) para a raiz do nariz nascer da curva sem fresta.
        z_val += front_z_offset(y_q, ca)
        return z_val

    # 2. Nariz em cunha triangular low-poly (proporcional às referências)
    #    Abaixado (T15): n_y_top = y_eye (a ponte nasce do recuo da linha dos
    #    olhos), base acima do queixo e PONTA levemente ABAIXO da base (sem efeito
    #    arrebitado), com n_proj reduzido.
    if is_male:
        n_hw, n_y_top, n_y_tip, n_y_base, n_proj = 0.027, -0.004, -0.067, -0.064, 0.028
    else:
        n_hw, n_y_top, n_y_tip, n_y_base, n_proj = 0.022, -0.014, -0.066, -0.063, 0.022

    z_embed = 0.008  # raiz embutida no rosto para não sobrar fresta
    v_top = mb.add_vert(0.0,   n_y_top,  skull_z_at(n_y_top,  0.0)   - z_embed)
    v_L   = mb.add_vert( n_hw, n_y_base, skull_z_at(n_y_base,  n_hw) - z_embed)
    v_R   = mb.add_vert(-n_hw, n_y_base, skull_z_at(n_y_base, -n_hw) - z_embed)
    v_bot = mb.add_vert(0.0,   n_y_base, skull_z_at(n_y_base, 0.0)   - z_embed)
    v_tip = mb.add_vert(0.0,   n_y_tip,  skull_z_at(n_y_tip,  0.0)   + n_proj)

    nose_ref = (0.0, n_y_tip, skull_z_at(n_y_tip, 0.0) - 0.06)
    # add_face aceita triângulos (3 vértices) e _orient_face aponta a normal
    # para longe de ref_center (para fora do rosto) — sem faces invertidas.
    mb.add_face([v_top, v_tip, v_L], ref_center=nose_ref)
    mb.add_face([v_top, v_R, v_tip], ref_center=nose_ref)
    mb.add_face([v_tip, v_bot, v_L], ref_center=nose_ref)
    mb.add_face([v_tip, v_R, v_bot], ref_center=nose_ref)

    # 3. Orelhas verticais em concha (base MAIS LARGA que a borda externa -> zero efeito Shrek)
    es = 1.0 if is_male else 0.85
    ear_y = -0.022 if is_male else -0.028
    ear_z = -0.015
    # Perfil vertical de 7 pontos (dy, dz) em sentido horário visto do lado +X (frente = +dz, topo = +dy)
    ear_profile = [
        ( 0.056, -0.022),  # topo traseiro (hélice)
        ( 0.046,  0.020),  # topo frontal (raiz na têmpora)
        ( 0.008,  0.024),  # meio frontal (trágus)
        (-0.036,  0.016),  # base frontal junto ao maxilar
        (-0.052, -0.002),  # lóbulo inferior
        (-0.032, -0.028),  # curva traseira inferior
        ( 0.018, -0.034),  # borda traseira média
    ]
    n_ep = len(ear_profile)
    for side in (1, -1):
        r_root, r_outer, r_inner, r_concha = [], [], [], []
        avg_xs = 0.0
        for dy, dz in ear_profile:
            # Fator de abertura: frente rente à cabeça (~0.006), traseira projetada (~0.032 * es)
            t_front = max(0.0, min(1.0, (0.024 - dz) / 0.058))
            t_vert  = max(0.0, min(1.0, (dy + 0.052) / 0.108))
            out_x = (0.006 + 0.026 * t_front * (0.68 + 0.32 * t_vert)) * es

            # Raiz embutida e ligeiramente MAIOR (1.05) -> impossível formar talo fino
            yr = ear_y + dy * 1.05 * es
            zr = ear_z + dz * 1.05 * es
            xs_r = skull_x_at(yr, zr)
            r_root.append(mb.add_vert((xs_r - 0.016) * side, yr, zr))

            # Borda externa (hélice)
            yo = ear_y + dy * 1.00 * es
            zo = ear_z + dz * 1.00 * es
            xs_o = skull_x_at(yo, zo)
            avg_xs += xs_o
            r_outer.append(mb.add_vert((xs_o + out_x) * side, yo, zo))

            # Quina interna da borda (deslocada um pouco para frente -> borda traseira mais grossa)
            yi = ear_y + dy * 0.66 * es
            zi = ear_z + (dz * 0.66 + 0.004) * es
            xs_i = skull_x_at(yi, zi)
            r_inner.append(mb.add_vert((xs_i + max(0.006 * es, out_x * 0.90)) * side, yi, zi))

            # Fundo da concha rebaixado (sem atravessar o crânio)
            yc = ear_y + dy * 0.44 * es
            zc = ear_z + (dz * 0.44 + 0.003) * es
            xs_c = skull_x_at(yc, zc)
            r_concha.append(mb.add_vert((xs_c + 0.002 * es) * side, yc, zc))

        avg_xs /= n_ep
        v_center = mb.add_vert((avg_xs + 0.001 * es) * side, ear_y, ear_z + 0.002 * es)

        side_ref = ((avg_xs + 0.006 * es) * side, ear_y, ear_z)
        face_ref = ((avg_xs - 0.050) * side, ear_y, ear_z)

        for k in range(n_ep):
            kn = (k + 1) % n_ep
            # Parede lateral (crânio -> borda externa)
            mb.add_face([r_root[k], r_root[kn], r_outer[kn], r_outer[k]], ref_center=side_ref)
            # Chanfro da borda externa (hélice)
            mb.add_face([r_outer[k], r_outer[kn], r_inner[kn], r_inner[k]], ref_center=face_ref)
            # Parede descendo para a cavidade da concha
            mb.add_face([r_inner[k], r_inner[kn], r_concha[kn], r_concha[k]], ref_center=face_ref)
            # Fundo da concha
            mb.add_face([r_concha[k], r_concha[kn], v_center], ref_center=face_ref)

    return mb.to_dict()


def add_rect_loft(mb, frames, cap_root=True, cap_tip=True, round_root=False):
    """
    frames: lista de (center, width_axis, thick_axis, w, t)
    Quando round_root=True, o primeiro anel usa seção circular de 8 vértices
    (casando exatamente com o anel aberto do braço) e transita suavemente para
    o perfil octogonal retangular da palma.
    """
    # Perfil octogonal da palma na MESMA ordem angular do circle_profile:
    # k=0 parte de +ta (topo) e gira para +wa (fwd), sem espelhar nem torcer.
    rect_profile = [
        ( 0.22,  0.50),
        ( 0.50,  0.22),
        ( 0.50, -0.22),
        ( 0.22, -0.50),
        (-0.22, -0.50),
        (-0.50, -0.22),
        (-0.50,  0.22),
        (-0.22,  0.50),
    ]
    # Perfil circular casado EXATAMENTE com o anel final do braço: vértice k =
    # up*cos(a) + fwd*sin(a) com a = k*45° (sem a defasagem de 22.5° antiga
    # `tau/16`, que girava a palma em relação ao punho e abria a costura).
    circle_profile = [
        (0.50 * math.sin((k / 8) * math.tau),
         0.50 * math.cos((k / 8) * math.tau))
        for k in range(8)
    ]
    rings = []
    for f_idx, frame in enumerate(frames):
        c, wa, ta, w, t = frame[:5]
        # mix 1.0 = círculo puro, 0.5 = 50% círculo + 50% octógono, 0.0 = octógono.
        # mix pode ser (mix_u, mix_v) para largura e espessura terem pesos
        # próprios (o mesmo perfil cai exatamente na reta entre dois anéis).
        mix = frame[5] if len(frame) > 5 else (1.0 if (round_root and f_idx == 0) else 0.0)
        if isinstance(mix, (tuple, list)):
            mix_u, mix_v = mix[0], mix[1]
        else:
            mix_u = mix_v = mix
        wa = v_norm(wa)
        ta = v_norm(ta)
        ring = []
        for k in range(8):
            ru, rv = rect_profile[k]
            cu, cv = circle_profile[k]
            u = ru * (1.0 - mix_u) + cu * mix_u
            v = rv * (1.0 - mix_v) + cv * mix_v
            px = c[0] + wa[0] * (u * w) + ta[0] * (v * t)
            py = c[1] + wa[1] * (u * w) + ta[1] * (v * t)
            pz = c[2] + wa[2] * (u * w) + ta[2] * (v * t)
            ring.append(mb.add_vert(px, py, pz))
        rings.append(ring)
    mb.add_ring_tube(rings, cap_bottom=cap_root, cap_top=cap_tip)


def build_hand(variant):
    """Mão modular em espaço local (pivô 0,0,0 no socket wrist_L; espelhada em wrist_R).
    O primeiro anel da palma coincide com os 8 vértices abertos do punho (sem tampa interna),
    criando transição contínua com o braço em ambos os modos (c_grip e articulated).
    """
    is_art = variant in ("articulated", "articulated_female")
    is_fem = variant in ("c_grip_female", "articulated_female")
    mb = MeshBuilder(f"HAND_{variant.upper()}", space="local")

    down = v_norm((0.62, -0.77, 0.12))
    inward_raw = (-0.77, -0.62, 0.0)
    inward = v_norm(v_sub(inward_raw, v_scale(down, v_dot(inward_raw, down))))
    fwd = v_norm(v_cross(inward, down))  # +Z (lado do polegar e do indicador)

    def pt(d, i, f):
        return (
            down[0] * d + inward[0] * i + fwd[0] * f,
            down[1] * d + inward[1] * i + fwd[1] * f,
            down[2] * d + inward[2] * i + fwd[2] * f,
        )

    def build_frames(path_pts, fixed_tang=None):
        frames = []
        for idx, entry in enumerate(path_pts):
            p, w, t = entry[:3]
            mix = entry[3] if len(entry) > 3 else 0.0
            if fixed_tang is not None:
                # Eixo fixo: todos os anéis ficam paralelos ao primeiro (sem
                # inclinar o plano logo após o punho nem criar "barriga").
                tang = fixed_tang
            elif idx == 0:
                # Raiz perpendicular ao eixo REAL do punho (down): o primeiro
                # anel herda exatamente a base (up, fwd) do braço — o leve
                # inclino do caminho da palma (~2.6°) desalinhava a costura.
                tang = down
            elif idx == len(path_pts) - 1:
                tang = v_sub(path_pts[-1][0], path_pts[-2][0])
            else:
                tang = v_sub(path_pts[idx + 1][0], path_pts[idx - 1][0])
            tang = v_norm(tang, down)
            wa = fwd  # largura sempre travada em +Z
            ta = v_norm(v_cross(wa, tang), inward)
            frames.append((p, wa, ta, w, t, mix))
        return frames

    sc = 0.86 if is_fem else 1.0
    # Raio exato do NOVO ultimo anel do braco (cintura do pulso): male 0.0325
    # (-8.4% vs arm[-2] 0.0355) e female 0.0257 (-8.2% vs 0.0280), com o anel
    # raiz da palma (palm[0]) no MESMO raio -> encaixe 0.000000 em todos os morphs.
    r_wrist = 0.0257 if is_fem else 0.0325

    # Fileira de nós no fim da palma (face distal): largura total = palma inteira
    # (0.076) e espessura dorsal/palmar = a MESMA espessura da raiz dos dedos
    # (0.023). A face é TAMPADA (crista de nós contínua) e as raízes dos dedos
    # nascem embutidas 0.006*sc dentro dela (penetração na faixa 0.004..0.008):
    # nenhum anel solto, zero fresta em 360°, só o anel do punho fica aberto.
    knuckle_w = 0.076 * sc
    knuckle_t = 0.023 * sc
    knuckle_d = 0.060
    root_d = knuckle_d - 0.006  # penetração das raízes = 0.006*sc
    finger_thick = (0.023, 0.021, 0.018, 0.015)

    def make_path(f_off, length, widths, thicks):
        return [
            (pt((root_d + length * 0.00) * sc, 0.006 * sc, f_off * sc), widths[0] * sc, thicks[0] * sc),
            (pt((knuckle_d + length * 0.42) * sc, 0.014 * sc, f_off * sc), widths[1] * sc, thicks[1] * sc),
            (pt((knuckle_d + length * 0.78) * sc, 0.028 * sc, f_off * sc), widths[2] * sc, thicks[2] * sc),
            (pt((knuckle_d + length * 1.00) * sc, 0.044 * sc, f_off * sc), widths[3] * sc, thicks[3] * sc),
        ]

    def _connect_loops(loop_a, loop_b):
        pts = [mb.verts[i] for i in loop_a] + [mb.verts[i] for i in loop_b]
        ref = v_avg(pts)
        n = len(loop_a)
        for k in range(n):
            kn = (k + 1) % n
            mb.add_face([loop_a[k], loop_a[kn], loop_b[kn], loop_b[k]], ref_center=ref)

    def _cap_tip(ring, prev_ring):
        c = v_avg([mb.verts[i] for i in ring])
        ci = mb.add_vert(*c)
        ref = v_avg([mb.verts[i] for i in prev_ring])
        n = len(ring)
        for k in range(n):
            mb.add_face([ci, ring[k], ring[(k + 1) % n]], ref_center=ref)

    palm_d1 = 0.027 * sc
    palm_d2 = 0.060 * sc
    palm_w0 = r_wrist * 2.0
    palm_t0 = r_wrist * 2.0
    palm_i2 = 0.006 * sc
    palm_f1 = palm_d1 / palm_d2  # 0.45: mesma fração em comprimento e espessura
    palm_w1 = palm_w0 + (knuckle_w - palm_w0) * (palm_f1 ** 1.6)  # abertura convexa
    palm_t1 = (1.0 - palm_f1) * palm_t0 + palm_f1 * knuckle_t
    palm_mix_u = (1.0 - palm_f1) * palm_w0 / palm_w1
    palm_mix_v = (1.0 - palm_f1) * palm_t0 / palm_t1
    if not is_art:
        # --- c_grip: malha única soldada (palma + polegar + dedos), sem tampas internas ---
        wa_p = fwd
        ta_p = v_norm(v_cross(wa_p, down), inward)
        rect_profile = [
            (0.22, 0.50), (0.50, 0.22), (0.50, -0.22), (0.22, -0.50),
            (-0.22, -0.50), (-0.50, -0.22), (-0.50, 0.22), (-0.22, 0.50),
        ]
        circ_profile = [
            (0.50 * math.sin((k / 8) * math.tau), 0.50 * math.cos((k / 8) * math.tau))
            for k in range(8)
        ]

        def _ring8(center, w, t, mix):
            mu, mv = mix if isinstance(mix, (tuple, list)) else (mix, mix)
            ring = []
            for k in range(8):
                ru, rv = rect_profile[k]
                cu, cv = circ_profile[k]
                u = ru * (1.0 - mu) + cu * mu
                v = rv * (1.0 - mv) + cv * mv
                p = v_add(center, v_add(v_scale(wa_p, u * w), v_scale(ta_p, v * t)))
                ring.append(mb.add_vert(*p))
            return ring

        palm_rings = [
            _ring8(pt(0.0, 0.0, 0.0), palm_w0, palm_t0, 1.0),
            _ring8(pt(palm_d1, palm_i2 * palm_f1, 0.0), palm_w1, palm_t1, (palm_mix_u, palm_mix_v)),
            _ring8(pt(palm_d2, palm_i2, 0.0), knuckle_w, knuckle_t, 0.0),
        ]
        r0, r1, r2 = palm_rings
        _connect_loops(r0, r1)
        # janela lateral-palmar no lado +fwd entre palm[1] e palm[2] (k=1 -> k=2)
        for k in range(8):
            if k == 1:
                continue
            kn = (k + 1) % 8
            ref = v_avg([mb.verts[i] for i in r1] + [mb.verts[i] for i in r2])
            mb.add_face([r1[k], r1[kn], r2[kn], r2[k]], ref_center=ref)

        # Polegar: raiz = borda da janela [r1[1], r1[2], r2[2], r2[1]]
        th_root = [r1[1], r1[2], r2[2], r2[1]]
        th_c0 = v_avg([mb.verts[i] for i in th_root])

        def _thumb_ring(c, a, b):
            # perfil fixo no plano (ta_p, down), mesma ordem da janela
            prof = [(1.0, -1.0), (-1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)]
            ring = []
            for u, v in prof:
                p = v_add(c, v_add(v_scale(ta_p, u * a), v_scale(down, v * b)))
                ring.append(mb.add_vert(*p))
            return ring

        th_r1 = _thumb_ring(v_add(th_c0, v_add(v_scale(fwd, 0.008 * sc), v_add(v_scale(inward, 0.012 * sc), v_scale(down, 0.014 * sc)))), 0.011 * sc, 0.011 * sc)
        th_r2 = _thumb_ring(v_add(th_c0, v_add(v_scale(fwd, 0.016 * sc), v_add(v_scale(inward, 0.024 * sc), v_scale(down, 0.028 * sc)))), 0.008 * sc, 0.008 * sc)
        th_r3 = _thumb_ring(v_add(th_c0, v_add(v_scale(fwd, 0.024 * sc), v_add(v_scale(inward, 0.032 * sc), v_scale(down, 0.040 * sc)))), 0.005 * sc, 0.004 * sc)
        _connect_loops(th_root, th_r1)
        _connect_loops(th_r1, th_r2)
        _connect_loops(th_r2, th_r3)
        _cap_tip(th_r3, th_r2)

        # Dedos em C soldados à borda distal r2: indicador [k0..k3], bloco [k0,k3,k4..k7]
        idx_root = [r2[0], r2[1], r2[2], r2[3]]
        blk_root = [r2[0], r2[3], r2[4], r2[5], r2[6], r2[7]]
        idx_prof = [(-1.0, 1.0), (1.0, 0.44), (1.0, -0.44), (-1.0, -1.0)]
        blk_prof = [(1.0, 1.0), (1.0, -1.0), (-0.15, -1.0), (-1.0, -0.45), (-1.0, 0.45), (-0.15, 1.0)]

        def _make_finger(root_loop, prof, f_off, length, halfw, halft):
            c0 = v_avg([mb.verts[i] for i in root_loop])
            centers = [c0]
            for frac, ic in ((0.36, 0.016), (0.72, 0.030), (1.00, 0.046)):
                centers.append(pt((knuckle_d + length * frac) * sc, ic * sc, f_off * sc))
            prev = root_loop
            prev_ring2 = root_loop
            for j in range(1, 4):
                c = centers[j]
                tang = v_norm(v_sub(c, centers[j - 1]), down) if j == 3 else v_norm(v_sub(centers[j + 1], centers[j - 1]), down)
                ta_f = v_norm(v_cross(wa_p, tang), inward)
                a, b = halfw[j - 1] * sc, halft[j - 1] * sc
                ring = []
                for u, v in prof:
                    p = v_add(c, v_add(v_scale(wa_p, u * a), v_scale(ta_f, v * b)))
                    ring.append(mb.add_vert(*p))
                _connect_loops(prev, ring)
                prev_ring2 = prev
                prev = ring
            _cap_tip(prev, prev_ring2)

        _make_finger(idx_root, idx_prof, 0.36 * knuckle_w, 0.056, (0.0085, 0.0080, 0.0060), (0.0105, 0.0090, 0.0070))
        _make_finger(blk_root, blk_prof, -0.1667 * knuckle_w, 0.058, (0.0270, 0.0250, 0.0225), (0.0105, 0.0090, 0.0075))
    else:
        # --- articulated: malha única soldada (palma + polegar + 4 dedos com webbing) ---
        wa_p = fwd
        ta_p = v_norm(v_cross(wa_p, down), inward)
        rect_profile_a = [
            (0.30, 0.50), (0.50, 0.30), (0.50, -0.30), (0.30, -0.50),
            (-0.30, -0.50), (-0.50, -0.30), (-0.50, 0.30), (-0.30, 0.50),
        ]
        circ_profile_a = [
            (0.50 * math.sin((k / 8) * math.tau), 0.50 * math.cos((k / 8) * math.tau))
            for k in range(8)
        ]

        def _ring8_a(center, w, t, mix):
            mu, mv = mix if isinstance(mix, (tuple, list)) else (mix, mix)
            ring = []
            for k in range(8):
                ru, rv = rect_profile_a[k]
                cu, cv = circ_profile_a[k]
                u = ru * (1.0 - mu) + cu * mu
                v = rv * (1.0 - mv) + cv * mv
                p = v_add(center, v_add(v_scale(wa_p, u * w), v_scale(ta_p, v * t)))
                ring.append(mb.add_vert(*p))
            return ring

        W_a = 0.079 * sc
        T_a = 0.032 * sc
        palm_f1_a = palm_d1 / palm_d2
        palm_w1_a = palm_w0 + (W_a - palm_w0) * (palm_f1_a ** 1.35)
        palm_t1_a = (1.0 - palm_f1_a) * palm_t0 + palm_f1_a * T_a
        palm_mix_u_a = (1.0 - palm_f1_a) * palm_w0 / palm_w1_a
        palm_mix_v_a = (1.0 - palm_f1_a) * palm_t0 / palm_t1_a
        palm_rings = [
            _ring8_a(pt(0.0, 0.0, 0.0), palm_w0, palm_t0, 1.0),
            _ring8_a(pt(palm_d1, palm_i2 * palm_f1_a, 0.0), palm_w1_a, palm_t1_a, (palm_mix_u_a, palm_mix_v_a)),
            _ring8_a(pt(palm_d2, palm_i2, 0.0), W_a, T_a, 0.0),
        ]
        r0, r1, r2 = palm_rings
        _connect_loops(r0, r1)
        # janela lateral-palmar ampla (2 quads, k=1..2) entre palm[1] e palm[2]
        for k in range(8):
            if k in (1, 2):
                continue
            kn = (k + 1) % 8
            ref = v_avg([mb.verts[i] for i in r1] + [mb.verts[i] for i in r2])
            mb.add_face([r1[k], r1[kn], r2[kn], r2[k]], ref_center=ref)

        # Polegar arredondado (6 lados) integrado à janela lateral-palmar.
        th_root = [r1[1], r1[2], r1[3], r2[3], r2[2], r2[1]]
        th_c0 = v_avg([mb.verts[i] for i in th_root])
        th_prof = [(0.55, -1.0), (-0.35, -1.0), (-1.0, -0.6), (-1.0, 0.6), (-0.35, 1.0), (0.55, 1.0)]

        def _thumb_ring_a(c, a, b):
            ring = []
            for u, v in th_prof:
                p = v_add(c, v_add(v_scale(ta_p, u * a), v_scale(down, v * b)))
                ring.append(mb.add_vert(*p))
            return ring

        th_c1 = v_add(th_c0, v_add(v_scale(fwd, 0.012 * sc), v_add(v_scale(inward, 0.005 * sc), v_scale(down, 0.014 * sc))))
        th_c2 = v_add(th_c0, v_add(v_scale(fwd, 0.024 * sc), v_add(v_scale(inward, 0.014 * sc), v_scale(down, 0.028 * sc))))
        th_c3 = v_add(th_c0, v_add(v_scale(fwd, 0.036 * sc), v_add(v_scale(inward, 0.024 * sc), v_scale(down, 0.040 * sc))))
        th_r1 = _thumb_ring_a(th_c1, 0.015 * sc, 0.015 * sc)
        th_r2 = _thumb_ring_a(th_c2, 0.011 * sc, 0.010 * sc)
        th_r3 = _thumb_ring_a(th_c3, 0.007 * sc, 0.006 * sc)
        def _connect_thumb(a_loop, b_loop):
            n = len(a_loop)
            for k in range(n):
                kn = (k + 1) % n
                mb.add_face([a_loop[k], a_loop[kn], b_loop[kn], b_loop[k]])
        _connect_thumb(th_root, th_r1)
        _connect_thumb(th_r1, th_r2)
        _connect_thumb(th_r2, th_r3)
        th_tip_c = v_add(th_c3, v_scale(v_norm(v_sub(th_c3, th_c2), down), 0.0025 * sc))
        th_ci = mb.add_vert(*th_tip_c)
        for k in range(6):
            mb.add_face([th_ci, th_r3[k], th_r3[(k + 1) % 6]])

        # Borda distal encaixada em bisel suave: raízes avançadas 0.004*sc e mais espessas.
        d_root = palm_d2 + 0.004 * sc
        c2 = pt(d_root, palm_i2, 0.0)
        W = W_a
        T = T_a

        def _vbound(au):
            flat = 0.30 * W
            edge = 0.5 * W
            if au <= flat:
                return 0.5 * T
            if au >= edge:
                return 0.30 * T
            t = (au - flat) / (edge - flat)
            return (0.5 - 0.20 * t) * T

        specs = [
            # f_off, length, root_hw, halfwidths (3 anéis), halfthicks (3 anéis)
            (0.0273, 0.056, 0.0085, (0.0090, 0.0080, 0.0060), (0.0105, 0.0090, 0.0065)),  # indicador
            (0.0076, 0.060, 0.0080, (0.0085, 0.0075, 0.0055), (0.0105, 0.0090, 0.0065)),  # médio
            (-0.0111, 0.056, 0.0075, (0.0080, 0.0070, 0.0055), (0.0100, 0.0085, 0.0065)),  # anelar
            (-0.0288, 0.048, 0.0070, (0.0075, 0.0065, 0.0055), (0.0100, 0.0080, 0.0060)),  # mínimo
        ]
        roots = []
        for f_off, length, root_hw, hws, hts in specs:
            cu = f_off * sc
            hw = root_hw * sc
            au = max(abs(cu - hw), abs(cu + hw))
            b = min(0.0105 * sc, max(0.004 * sc, _vbound(au) - 0.0004 * sc))
            tl = mb.add_vert(*v_add(c2, v_add(v_scale(wa_p, cu - hw), v_scale(ta_p, b))))
            tr = mb.add_vert(*v_add(c2, v_add(v_scale(wa_p, cu + hw), v_scale(ta_p, b))))
            br = mb.add_vert(*v_add(c2, v_add(v_scale(wa_p, cu + hw), v_scale(ta_p, -b))))
            bl = mb.add_vert(*v_add(c2, v_add(v_scale(wa_p, cu - hw), v_scale(ta_p, -b))))
            roots.append({"f_off": f_off, "length": length, "hw": root_hw, "hws": hws, "hts": hts,
                          "loop": [tl, tr, br, bl], "TL": tl, "TR": tr, "BR": br, "BL": bl})

        c2_in = v_add(c2, v_scale(down, -0.02 * sc))

        def _strip(q_chain, p_chain):
            i = j = 0
            nq, np_ = len(q_chain), len(p_chain)
            while i < nq - 1 or j < np_ - 1:
                if i == nq - 1:
                    mb.add_face([q_chain[i], p_chain[j + 1], p_chain[j]], ref_center=c2_in)
                    j += 1
                elif j == np_ - 1:
                    mb.add_face([q_chain[i], q_chain[i + 1], p_chain[j]], ref_center=c2_in)
                    i += 1
                else:
                    uq = v_dot(v_sub(mb.verts[q_chain[i + 1]], c2), wa_p)
                    up = v_dot(v_sub(mb.verts[p_chain[j + 1]], c2), wa_p)
                    if uq <= up:
                        mb.add_face([q_chain[i], q_chain[i + 1], p_chain[j]], ref_center=c2_in)
                        i += 1
                    else:
                        mb.add_face([q_chain[i], p_chain[j + 1], p_chain[j]], ref_center=c2_in)
                        j += 1

        order_lr = [roots[3], roots[2], roots[1], roots[0]]  # mínimo -> anelar -> médio -> indicador
        top_inner = []
        bot_inner = []
        for rt in order_lr:
            top_inner.extend([rt["TL"], rt["TR"]])
            bot_inner.extend([rt["BL"], rt["BR"]])
        _strip([r2[6], r2[7], r2[0], r2[1]], top_inner)
        _strip([r2[5], r2[4], r2[3], r2[2]], bot_inner)
        # leques interdigitais (webbing) e laterais
        for a, b_rt in zip(order_lr, order_lr[1:]):
            mb.add_face([a["TR"], b_rt["TL"], b_rt["BL"], a["BR"]], ref_center=c2_in)
        mb.add_face([r2[6], order_lr[0]["TL"], order_lr[0]["BL"], r2[5]], ref_center=c2_in)
        mb.add_face([order_lr[-1]["TR"], r2[1], r2[2], order_lr[-1]["BR"]], ref_center=c2_in)

        # 4 dedos individuais em C, 3 anéis de articulação, tampa só na ponta.
        prof4 = [(-1.0, 1.0), (1.0, 1.0), (1.0, -1.0), (-1.0, -1.0)]
        for rt in roots:
            f_off = rt["f_off"]
            length = rt["length"]
            c0 = v_avg([mb.verts[i] for i in rt["loop"]])
            centers = [
                c0,
                pt((knuckle_d + length * 0.42) * sc, 0.014 * sc, f_off * sc),
                pt((knuckle_d + length * 0.78) * sc, 0.028 * sc, f_off * sc),
                pt((knuckle_d + length * 1.00) * sc, 0.044 * sc, f_off * sc),
            ]
            prev = rt["loop"]
            prev_prev = rt["loop"]
            for j in range(1, 4):
                c = centers[j]
                if j == 1:
                    tang = v_norm(v_sub(centers[2], centers[0]), down)
                elif j == 2:
                    tang = v_norm(v_sub(centers[3], centers[1]), down)
                else:
                    tang = v_norm(v_sub(centers[3], centers[2]), down)
                ta_f = v_norm(v_cross(wa_p, tang), inward)
                a = rt["hws"][j - 1] * sc
                b = rt["hts"][j - 1] * sc
                ring = []
                for u, v in prof4:
                    p = v_add(c, v_add(v_scale(wa_p, u * a), v_scale(ta_f, v * b)))
                    ring.append(mb.add_vert(*p))
                _connect_loops(prev, ring)
                prev_prev = prev
                prev = ring
            last_tang = tang
            tip_c = v_add(v_avg([mb.verts[i] for i in prev]), v_scale(last_tang, 0.0035 * sc))
            tip_ci = mb.add_vert(*tip_c)
            tip_ref = v_avg([mb.verts[i] for i in prev_prev])
            for k in range(4):
                mb.add_face([tip_ci, prev[k], prev[(k + 1) % 4]], ref_center=tip_ref)

    # Morph targets sincronizados com WRIST_RADIAL (costura do punho sempre vedada)
    morphs = {k: [] for k in ("pancudo", "forte", "magrelo", "gordo_obeso")}
    hand_extra = {
        "pancudo":     0.02,
        "forte":       0.06,
        "magrelo":    -0.02,
        "gordo_obeso": 0.08,
    }
    hand_len = {
        "pancudo":     0.01,
        "forte":       0.04,
        "magrelo":    -0.01,
        "gordo_obeso": 0.03,
    }
    for idx, v in enumerate(mb.verts):
        d_proj = v_dot(v, down)
        v_along = v_scale(down, d_proj)
        v_perp = v_sub(v, v_along)
        ramp = smoothstep(0.0, 0.065 * sc, d_proj)
        for name in ("pancudo", "forte", "magrelo", "gordo_obeso"):
            s_rad = WRIST_RADIAL[name] + hand_extra[name] * ramp
            s_len = hand_len[name] * ramp
            dx = v_perp[0] * s_rad + v_along[0] * s_len
            dy = v_perp[1] * s_rad + v_along[1] * s_len
            dz = v_perp[2] * s_rad + v_along[2] * s_len
            if math.sqrt(dx * dx + dy * dy + dz * dz) > EPSILON:
                morphs[name].append([idx, round(dx, ROUND_DIGITS), round(dy, ROUND_DIGITS), round(dz, ROUND_DIGITS)])

    return mb.to_dict(morphs=morphs)


_HAIR_HEAD_TRIS_CACHE = None
_HAIR_RAY_ORIGIN = (0.0, 0.02, 0.0)


def _hair_get_head_tris():
    global _HAIR_HEAD_TRIS_CACHE
    if _HAIR_HEAD_TRIS_CACHE is not None:
        return _HAIR_HEAD_TRIS_CACHE
    tris = []
    for gender in ("male", "female"):
        h = build_head(gender)
        vs = h["verts"]
        for f in h["faces"]:
            for i in range(1, len(f) - 1):
                tris.append((vs[f[0]], vs[f[i]], vs[f[i + 1]]))
    _HAIR_HEAD_TRIS_CACHE = tris
    return tris


def _hair_ray_far_hit(origin, direction, tris):
    ox, oy, oz = origin
    dx, dy, dz = direction
    best = None
    for a, b, c in tris:
        e1x, e1y, e1z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        e2x, e2y, e2z = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        hx = dy * e2z - dz * e2y
        hy = dz * e2x - dx * e2z
        hz = dx * e2y - dy * e2x
        det = e1x * hx + e1y * hy + e1z * hz
        if abs(det) < 1e-12:
            continue
        inv = 1.0 / det
        sx, sy, sz = ox - a[0], oy - a[1], oz - a[2]
        u = inv * (sx * hx + sy * hy + sz * hz)
        if u < -1e-7 or u > 1.0 + 1e-7:
            continue
        qx = sy * e1z - sz * e1y
        qy = sz * e1x - sx * e1z
        qz = sx * e1y - sy * e1x
        v = inv * (dx * qx + dy * qy + dz * qz)
        if v < -1e-7 or u + v > 1.0 + 1e-7:
            continue
        t = inv * (e2x * qx + e2y * qy + e2z * qz)
        if t > 1e-6 and (best is None or t > best):
            best = t
    return best


def _hair_project_point(p, tris, clearance, exact=False, origin=_HAIR_RAY_ORIGIN):
    dx, dy, dz = p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist < 1e-8:
        return p
    ux, uy, uz = dx / dist, dy / dist, dz / dist
    far = _hair_ray_far_hit(origin, (ux, uy, uz), tris)
    if far is None:
        return p
    target = far + clearance
    if exact or dist < target:
        d = target
        return [origin[0] + ux * d, origin[1] + uy * d, origin[2] + uz * d]
    return p


def add_hair_cap_dome(mb, cap_offset=0.013):
    """Casca craniana conectada ao crânio: borda colada + topo/massa estufados."""
    tris = _hair_get_head_tris()
    n_phi, n_rows = 32, 10
    edge_clear = 0.0045  # folga mínima junto à linha capilar (sem vão visível por baixo)
    rim_clear = 0.0046   # aba/bisel final encostando na superfície da cabeça
    top_dir = (0.0, 1.0, 0.0)
    top_far = _hair_ray_far_hit(_HAIR_RAY_ORIGIN, top_dir, tris) or 0.225
    top_puff = 0.008 + 0.016
    top_v = mb.add_vert(
        _HAIR_RAY_ORIGIN[0],
        _HAIR_RAY_ORIGIN[1] + top_far + cap_offset + top_puff,
        _HAIR_RAY_ORIGIN[2],
    )
    bottom_dirs = []
    theta_bs = []
    for k in range(n_phi):
        phi = (k / n_phi) * math.tau
        s, c = math.sin(phi), math.cos(phi)
        # Linha capilar curva: arco frontal suave descendo nas têmporas e nuca.
        # Arco frontal mais alto e recuado: a borda da calota fica sob a franja/risca.
        front = max(0.0, c)
        back = max(0.0, -c)
        yb = 0.070 + 0.085 * (front ** 2.0) - 0.012 * (s * s) - 0.168 * (back ** 1.25)
        vx = 0.205 * s * (1.0 - 0.06 * front)
        vz = (0.188 if c >= 0.0 else 0.238) * c
        vy = yb - _HAIR_RAY_ORIGIN[1]
        vl = math.sqrt(vx * vx + vy * vy + vz * vz)
        bd = (vx / vl, vy / vl, vz / vl)
        bottom_dirs.append(bd)
        theta_bs.append(math.acos(max(-1.0, min(1.0, bd[1]))))
    grid_dirs = []
    grid_dist = []
    grid_fars = []
    for row in range(1, n_rows + 1):
        t = row / n_rows
        # Mistura borda->coroa: 0 na linha capilar, 1 a partir de ~55% da altura.
        u = max(0.0, min(1.0, (1.0 - t) / 0.55))
        blend = u * u * (3.0 - 2.0 * u)
        row_dirs = []
        row_dist = []
        row_fars = []
        for k in range(n_phi):
            theta_b = theta_bs[k]
            theta = theta_b * t
            phi = (k / n_phi) * math.tau
            st = math.sin(theta)
            d = (st * math.sin(phi), math.cos(theta), st * math.cos(phi))
            far = _hair_ray_far_hit(_HAIR_RAY_ORIGIN, d, tris)
            if far is None:
                far = top_far * 0.95
            # Volume só no topo/massa: perto do crânio a folga cai para edge_clear.
            puff = 0.008 + 0.016 * (max(0.0, d[1]) ** 1.8)
            clear = edge_clear + (cap_offset + puff - edge_clear) * blend
            row_dirs.append(d)
            row_fars.append(far)
            row_dist.append(far + clear)
        grid_dirs.append(row_dirs)
        grid_dist.append(row_dist)
        grid_fars.append(row_fars)
    # Saliências abruptas (orelhas): folga extra local para nenhuma aresta cortar o crânio.
    for r_i in range(n_rows):
        for k in range(n_phi):
            f = grid_fars[r_i][k]
            near_f = [
                grid_fars[rr][(k + dk) % n_phi]
                for rr in range(max(0, r_i - 1), min(n_rows, r_i + 2))
                for dk in (-2, -1, 1, 2)
            ]
            mn = min(near_f) if near_f else f
            if f - mn > 0.004:
                grid_dist[r_i][k] += min(0.012, 0.6 * (f - mn))
    # Dilata o raio pelos vizinhos angulares: nenhuma aresta da calota corta a orelha.
    rings = []
    bottom_ring_dist = [0.0] * n_phi
    for row in range(n_rows):
        ring = []
        for k in range(n_phi):
            dist = grid_dist[row][k]
            # A linha capilar não herda o puff das linhas superiores (mantém a borda colada).
            rr_lo = row if row == n_rows - 1 else max(0, row - 1)
            rr_hi = min(n_rows - 1, row + 1) if row < n_rows - 1 else row
            for rr in range(rr_lo, rr_hi + 1):
                for dk in (-2, -1, 0, 1, 2):
                    dist = max(dist, grid_dist[rr][(k + dk) % n_phi])
            if row == n_rows - 1:
                bottom_ring_dist[k] = dist
            d = grid_dirs[row][k]
            ring.append(mb.add_vert(
                _HAIR_RAY_ORIGIN[0] + d[0] * dist,
                _HAIR_RAY_ORIGIN[1] + d[1] * dist,
                _HAIR_RAY_ORIGIN[2] + d[2] * dist,
            ))
        rings.append(ring)
    # Aba/bisel inferior descendo um pouco mais do que a linha capilar e colada na cabeça.
    rim_step = 0.11
    rim_fars = []
    rim_dirs = []
    for k in range(n_phi):
        theta = min(math.pi - 0.08, theta_bs[k] + rim_step)
        phi = (k / n_phi) * math.tau
        st = math.sin(theta)
        d = (st * math.sin(phi), math.cos(theta), st * math.cos(phi))
        far = _hair_ray_far_hit(_HAIR_RAY_ORIGIN, d, tris)
        if far is None:
            far = top_far * 0.95
        rim_dirs.append(d)
        rim_fars.append(far)
    rim_data = []
    for k in range(n_phi):
        far = rim_fars[k]
        near = [rim_fars[(k + dk) % n_phi] for dk in (-2, -1, 1, 2)]
        # Saliências abruptas (orelhas): leve folga extra só na aba para a dobra não cortar.
        ear_pad = min(0.008, 0.5 * max(0.0, far - min(near))) if near else 0.0
        dist = max(far + rim_clear + ear_pad, bottom_ring_dist[k])
        rim_data.append((rim_dirs[k], dist))
    rim_ring = []
    for k in range(n_phi):
        d, dist = rim_data[k]
        # Mantém a aba segura sobre saliências (orelhas) sem inflar a borda toda.
        for dk in (-2, -1, 1, 2):
            dist = max(dist, rim_data[(k + dk) % n_phi][1])
        rim_ring.append(mb.add_vert(
            _HAIR_RAY_ORIGIN[0] + d[0] * dist,
            _HAIR_RAY_ORIGIN[1] + d[1] * dist,
            _HAIR_RAY_ORIGIN[2] + d[2] * dist,
        ))
    rings.append(rim_ring)
    for k in range(n_phi):
        kn = (k + 1) % n_phi
        mb.add_face([top_v, rings[0][k], rings[0][kn]])
    for r_i in range(len(rings) - 1):
        r0, r1 = rings[r_i], rings[r_i + 1]
        for k in range(n_phi):
            kn = (k + 1) % n_phi
            mb.add_face([r0[k], r1[k], r1[kn], r0[kn]])


def _add_hair_strand(mb, controls, pref_normal, layer, base_clearance=0.013, sub=3, sides=6, layer_spacing=0.008):
    """Mecha/volume facetado de seção hexagonal: preserva espessura real em vez de achatar na casca."""
    tris = _hair_get_head_tris()
    max_w = max(max(0.001, c[1]) for c in controls)
    sag_pad = min(0.010, 0.002 + 0.04 * max_w)
    min_clear = base_clearance + layer_spacing * layer + sag_pad
    samples = []
    for i in range(len(controls) - 1):
        p0, w0, t0 = controls[i]
        p1, w1, t1 = controls[i + 1]
        for j in range(sub):
            u = j / sub
            samples.append((
                [p0[k] + (p1[k] - p0[k]) * u for k in range(3)],
                w0 + (w1 - w0) * u,
                t0 + (t1 - t0) * u,
            ))
    pn, wn, tn = controls[-1]
    samples.append((list(pn), wn, tn))

    # 1) Projeta apenas a linha central (empurra para fora só o necessário),
    #    reservando espaço para a meia-espessura do bloco.
    #    A raiz é afunilada e encostada no crânio para nascer dentro da calota,
    #    em vez de espetar acima da curvatura do topo como bloco solto.
    root_clear = max(0.007, min(0.014, min_clear * 0.5))
    def sample_clear(i):
        if i == 0:
            return root_clear
        if i == 1:
            return min_clear * 0.75
        return min_clear
    def sample_taper(i):
        if i == 0:
            return 0.52
        if i == 1:
            return 0.80
        return 1.0
    centers = []
    for i, (p, _w, t) in enumerate(samples):
        clear_i = sample_clear(i)
        taper_i = sample_taper(i)
        core_clear = clear_i + 0.35 * max(0.001, t * taper_i) + 0.003
        centers.append(_hair_project_point(p, tris, core_clear))

    nref = (pref_normal[0], pref_normal[1], pref_normal[2])
    nl = math.sqrt(sum(c * c for c in nref))
    nref = tuple(c / nl for c in nref) if nl > 1e-8 else (0.0, 0.0, 1.0)
    rings = []
    for i, (_p, w, t) in enumerate(samples):
        p = centers[i]
        if i == 0:
            tang = [centers[1][k] - p[k] for k in range(3)]
        elif i == len(centers) - 1:
            tang = [p[k] - centers[i - 1][k] for k in range(3)]
        else:
            tang = [centers[i + 1][k] - centers[i - 1][k] for k in range(3)]
        tl = math.sqrt(sum(c * c for c in tang))
        tang = [c / tl for c in tang] if tl > 1e-8 else [0.0, -1.0, 0.0]
        dot = sum(nref[k] * tang[k] for k in range(3))
        fwd = [nref[k] - tang[k] * dot for k in range(3)]
        fl = math.sqrt(sum(c * c for c in fwd))
        if fl < 1e-4:
            alt = (1.0, 0.0, 0.0) if abs(tang[0]) < 0.9 else (0.0, 0.0, 1.0)
            dot = sum(alt[k] * tang[k] for k in range(3))
            fwd = [alt[k] - tang[k] * dot for k in range(3)]
            fl = math.sqrt(sum(c * c for c in fwd))
        fwd = [c / fl for c in fwd]
        right = [
            fwd[1] * tang[2] - fwd[2] * tang[1],
            fwd[2] * tang[0] - fwd[0] * tang[2],
            fwd[0] * tang[1] - fwd[1] * tang[0],
        ]
        rl = math.sqrt(sum(c * c for c in right))
        right = [c / rl for c in right] if rl > 1e-8 else (1.0, 0.0, 0.0)
        clear_i = sample_clear(i)
        taper_i = sample_taper(i)
        w = max(0.001, w * taper_i)
        t = max(0.001, t * taper_i)
        is_tip = i == len(samples) - 1 and w <= 0.016
        if is_tip:
            pp = _hair_project_point(p, tris, min_clear + 0.003)
            rings.append([mb.add_vert(*pp)])
            continue
        ring = []
        for k in range(sides):
            ang = (k / sides) * math.tau
            cw = math.cos(ang) * w * 0.5
            st = math.sin(ang) * t * 0.5
            q = [p[j] + right[j] * cw + fwd[j] * st for j in range(3)]
            qp = _hair_project_point(q, tris, clear_i)
            ring.append(mb.add_vert(*qp))
        rings.append(ring)

    # Tampa da raiz (voltada para trás, apoiada no anel seguinte)
    if len(rings[0]) >= 3:
        r0 = rings[0]
        c0 = v_avg([mb.verts[i] for i in r0])
        c0 = _hair_project_point(c0, tris, root_clear)
        ci = mb.add_vert(*c0)
        for k in range(len(r0)):
            mb.add_face([ci, r0[(k + 1) % len(r0)], r0[k]])

    # Corpo e ponta (winding manual pela ordem anel→centro, sempre consistente)
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        if len(r1) == 1:
            tip = r1[0]
            for k in range(len(r0)):
                mb.add_face([r0[k], r0[(k + 1) % len(r0)], tip])
        else:
            for k in range(len(r0)):
                kn = (k + 1) % len(r0)
                mb.add_face([r0[k], r0[kn], r1[kn], r1[k]])

    # Tampa final apenas quando a ponta não foi fechada em bico
    if len(rings[-1]) >= 3:
        rl = rings[-1]
        cl = v_avg([mb.verts[i] for i in rl])
        cl = _hair_project_point(cl, tris, min_clear)
        ci = mb.add_vert(*cl)
        for k in range(len(rl)):
            mb.add_face([ci, rl[k], rl[(k + 1) % len(rl)]])


def build_hair_preset(name):
    """Silhuetas chibi/anime em blocos grossos: calota estufada + mechas orgânicas sobrepostas."""
    mb = MeshBuilder(f"HAIR_{name.upper()}", space="local")
    add_hair_cap_dome(mb)

    def strand(ctrl, normal, layer, sub=3):
        # Presets abraçam o crânio: folga base/layer menor que o custom (casca já colada).
        _add_hair_strand(mb, ctrl, normal, layer, base_clearance=0.006, sub=sub, layer_spacing=0.006)

    if name == "adriana_normal":
        # Franja grande varrendo de +X para -X, larga e com volume (layer 2)
        strand([
            ((0.085, 0.220, 0.085), 0.110, 0.048),
            ((0.055, 0.196, 0.156), 0.160, 0.054),
            ((-0.020, 0.155, 0.198), 0.155, 0.052),
            ((-0.100, 0.095, 0.190), 0.125, 0.048),
            ((-0.160, 0.040, 0.165), 0.085, 0.038),
            ((-0.182, -0.020, 0.148), 0.013, 0.013),
        ], (-0.15, 0.10, 1.0), 2)
        # Mecha lateral da franja no lado +X, abrindo a testa
        strand([
            ((0.125, 0.212, 0.060), 0.105, 0.044),
            ((0.175, 0.166, 0.115), 0.115, 0.050),
            ((0.198, 0.085, 0.133), 0.100, 0.048),
            ((0.185, -0.010, 0.123), 0.070, 0.038),
            ((0.165, -0.075, 0.116), 0.013, 0.013),
        ], (0.55, 0.10, 1.0), 2)
        for side in (1, -1):
            # Bloco lateral grosso emoldurando o rosto (layer 1)
            strand([
                ((0.095 * side, 0.186, 0.060), 0.115, 0.048),
                ((0.175 * side, 0.122, 0.080), 0.130, 0.056),
                ((0.200 * side, 0.000, 0.086), 0.125, 0.056),
                ((0.188 * side, -0.130, 0.082), 0.105, 0.050),
                ((0.160 * side, -0.235, 0.086), 0.070, 0.038),
                ((0.135 * side, -0.300, 0.092), 0.013, 0.013),
            ], (side * 1.0, 0.0, 0.25), 1)
            # Volume lateral traseiro ligando as laterais ao rabo (segue o crânio)
            strand([
                ((0.118 * side, 0.184, -0.018), 0.114, 0.046),
                ((0.180 * side, 0.104, -0.042), 0.135, 0.052),
                ((0.194 * side, -0.035, -0.064), 0.140, 0.054),
                ((0.170 * side, -0.185, -0.080), 0.112, 0.048),
                ((0.148 * side, -0.278, -0.092), 0.013, 0.013),
            ], (side * 1.0, 0.0, -0.15), 1)
        # Rabo de cavalo: arco suave sobre a coroa, volume traseiro contido e queda vertical
        for i, u in enumerate((-1.0, -0.5, 0.0, 0.5, 1.0)):
            tip_y = -0.380 + abs(u) * 0.080
            strand([
                ((u * 0.062, 0.204, -0.092), 0.095, 0.044),
                ((u * 0.090, 0.232, -0.132), 0.122, 0.050),
                ((u * 0.124, 0.148, -0.172), 0.138, 0.054),
                ((u * 0.142, -0.012, -0.180), 0.134, 0.052),
                ((u * 0.140, -0.165, -0.168), 0.104, 0.044),
                ((u * 0.128, tip_y, -0.152), 0.013, 0.013),
            ], (u * 0.30, 0.10, -1.0), 2 if i == 2 else 1)

    elif name == "gabishin":
        # Franja em 4 blocos largos com pontas irregulares (layer 2) - contorno frontal mantido
        bangs = (
            (-0.105, 0.035), (-0.035, 0.002), (0.040, 0.040), (0.112, 0.008),
        )
        for xo, yo in bangs:
            strand([
                ((xo * 0.90, 0.224, 0.058), 0.105, 0.046),
                ((xo * 0.98, 0.202, 0.140), 0.115, 0.052),
                ((xo * 1.04, 0.108, 0.185), 0.105, 0.048),
                ((xo * 1.08, yo, 0.178), 0.013, 0.013),
            ], (xo * 1.6, 0.10, 1.0), 2)
        for side in (1, -1):
            # Bloco lateral frontal reto/cheio (layer 1)
            strand([
                ((0.100 * side, 0.208, 0.045), 0.115, 0.052),
                ((0.188 * side, 0.138, 0.070), 0.135, 0.060),
                ((0.210 * side, -0.010, 0.080), 0.140, 0.062),
                ((0.200 * side, -0.160, 0.080), 0.120, 0.056),
                ((0.176 * side, -0.275, 0.088), 0.075, 0.040),
                ((0.156 * side, -0.330, 0.094), 0.013, 0.013),
            ], (side * 1.0, 0.0, 0.22), 1)
            # Volume lateral/traseiro (layer 1) - arco próximo ao crânio
            strand([
                ((0.118 * side, 0.200, -0.026), 0.120, 0.048),
                ((0.182 * side, 0.114, -0.046), 0.138, 0.054),
                ((0.196 * side, -0.040, -0.064), 0.142, 0.056),
                ((0.178 * side, -0.200, -0.078), 0.120, 0.050),
                ((0.158 * side, -0.312, -0.090), 0.013, 0.013),
            ], (side * 1.0, 0.0, -0.12), 1)
        # Manto traseiro em 7 blocos/pontas: occipital contido e queda vertical até os ombros
        for i in range(7):
            u = (i / 6) * 2.0 - 1.0
            tip_y = -0.370 + abs(u) * 0.070
            strand([
                ((u * 0.090, 0.218, -0.102), 0.116, 0.048),
                ((u * 0.132, 0.162, -0.152), 0.138, 0.052),
                ((u * 0.148, 0.048, -0.170), 0.142, 0.054),
                ((u * 0.152, -0.085, -0.160), 0.130, 0.050),
                ((u * 0.146, -0.218, -0.145), 0.104, 0.044),
                ((u * 0.136, tip_y, -0.142), 0.013, 0.013),
            ], (u * 0.25, 0.08, -1.0), 1)

    elif name == "mariana_kary":
        for side in (1, -1):
            # Mecha frontal/swept da risca até a têmpora: cobre a borda da calota na testa
            strand([
                ((0.012 * side, 0.224, 0.075), 0.095, 0.042),
                ((0.055 * side, 0.200, 0.132), 0.110, 0.048),
                ((0.090 * side, 0.160, 0.154), 0.105, 0.048),
                ((0.106 * side, 0.105, 0.158), 0.095, 0.044),
                ((0.092 * side, 0.052, 0.148), 0.062, 0.036),
                ((0.074 * side, 0.020, 0.140), 0.013, 0.013),
            ], (side * 0.5, 0.12, 1.0), 2)
            # Cortina lateral em zigue-zague com ponta virada (layer 2)
            strand([
                ((0.032 * side, 0.224, 0.090), 0.105, 0.046),
                ((0.125 * side, 0.194, 0.136), 0.130, 0.052),
                ((0.190 * side, 0.113, 0.122), 0.125, 0.050),
                ((0.158 * side, -0.005, 0.122), 0.105, 0.046),
                ((0.212 * side, -0.115, 0.092), 0.110, 0.048),
                ((0.180 * side, -0.225, 0.086), 0.085, 0.040),
                ((0.235 * side, -0.290, 0.078), 0.013, 0.013),
            ], (side * 0.85, 0.05, 0.65), 2)
            # Bloco lateral/traseiro ondulado (layer 1)
            strand([
                ((0.112 * side, 0.204, 0.018), 0.116, 0.046),
                ((0.186 * side, 0.136, -0.020), 0.134, 0.052),
                ((0.166 * side, 0.010, -0.040), 0.130, 0.052),
                ((0.206 * side, -0.112, -0.050), 0.130, 0.052),
                ((0.182 * side, -0.230, -0.062), 0.102, 0.044),
                ((0.222 * side, -0.318, -0.076), 0.013, 0.013),
            ], (side * 0.95, 0.0, 0.10), 1)
        # Camada superior de placas onduladas sobre as costas (layer 2) - arco nivelado/contido
        for u in (-1.0, -0.5, 0.0, 0.5, 1.0):
            au = abs(u)
            strand([
                ((u * 0.082, 0.220 - au * 0.014, -0.098), 0.116, 0.046),
                ((u * 0.134, 0.164 - au * 0.010, -0.148), 0.138, 0.050),
                ((u * 0.126, 0.046, -0.166), 0.134, 0.052),
                ((u * 0.152, -0.064, -0.150), 0.108, 0.046),
                ((u * 0.144, -0.152 + au * 0.026, -0.132), 0.013, 0.013),
            ], (u * 0.25, 0.08, -1.0), 2)
        # Camada inferior em 7 blocos/pontas: nuca contida e queda vertical até os ombros
        for i in range(7):
            u = (i / 6) * 2.0 - 1.0
            tip_y = -0.382 + abs(u) * 0.074
            strand([
                ((u * 0.085, 0.214, -0.100), 0.120, 0.046),
                ((u * 0.128, 0.133, -0.150), 0.142, 0.052),
                ((u * 0.112, 0.004, -0.168), 0.148, 0.054),
                ((u * 0.155, -0.120, -0.160), 0.138, 0.050),
                ((u * 0.146, -0.245, -0.145), 0.106, 0.044),
                ((u * 0.134, tip_y, -0.140), 0.013, 0.013),
            ], (u * 0.25, 0.05, -1.0), 1)

    return mb.to_dict()


def build_sockets():
    return {
        "neck_top":       {"pos": [0.0,   -0.18,  0.0],   "radius": 0.056, "radiusByGender": {"male": 0.056, "female": 0.044}, "axis": [0, 1, 0], "morphFollow": "", "gender": "both"},
        "neck_mid":       {"pos": [0.0,   -0.23,  0.0],   "radius": 0.058, "radiusByGender": {"male": 0.058, "female": 0.046}, "axis": [0, 1, 0], "morphFollow": "", "gender": "both"},
        "wrist_L":        {"pos": [0.30,  -0.50,  0.01],  "radius": 0.036, "radiusByGender": {"male": 0.036, "female": 0.028}, "axis": [0.61, -0.78, 0.12], "morphFollow": "", "gender": "both"},
        "wrist_R":        {"pos": [-0.30, -0.50,  0.01],  "radius": 0.036, "radiusByGender": {"male": 0.036, "female": 0.028}, "axis": [-0.61, -0.78, 0.12], "morphFollow": "", "gender": "both"},
        "hairline_front": {"pos": [0.0,    0.14,  0.155], "radius": 0.040, "morphFollow": "", "gender": "both"},
        "temple_L":       {"pos": [0.135,  0.12,  0.12],  "radius": 0.020, "morphFollow": "", "gender": "both"},
        "temple_R":       {"pos": [-0.135, 0.12,  0.12],  "radius": 0.020, "morphFollow": "", "gender": "both"},
        "crown_back":     {"pos": [0.0,    0.14, -0.155], "radius": 0.050, "morphFollow": "", "gender": "both"},
        "boot_cuff_L":    {"pos": [0.092, -0.72,  0.005], "radius": 0.068, "morphFollow": "", "gender": "male"},
        "boot_cuff_R":    {"pos": [-0.092,-0.72,  0.005], "radius": 0.068, "morphFollow": "", "gender": "male"},
    }


def main():
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    pack = {
        "version": "chibi_sd_v1",
        "packKind": "procedural_dev_preview",
        "coordSystem": "threejs_y_up",
        "bodies": {
            "male": build_body("male"),
            "female": build_body("female"),
        },
        "heads": {
            "male": build_head("male"),
            "female": build_head("female"),
        },
        "hands": {
            "c_grip_male": build_hand("c_grip_male"),
            "c_grip_female": build_hand("c_grip_female"),
            "articulated": build_hand("articulated"),
            "articulated_female": build_hand("articulated_female"),
        },
        "footwear": {
            "bota_male": build_footwear("male"),
            "sapato_female": build_footwear("female"),
        },
        "hairPresets": {
            "adriana_normal": build_hair_preset("adriana_normal"),
            "gabishin": build_hair_preset("gabishin"),
            "mariana_kary": build_hair_preset("mariana_kary"),
        },
        "sockets": build_sockets(),
    }

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(pack, f, separators=(",", ":"))

    kb = OUT_PATH.stat().st_size / 1024
    print(f"[OK] Pack de preview gerado: {OUT_PATH} ({kb:.1f} KB)")
    print("[INFO] Corpos:", list(pack["bodies"].keys()), "| Cabelos:", list(pack["hairPresets"].keys()))


if __name__ == "__main__":
    main()
