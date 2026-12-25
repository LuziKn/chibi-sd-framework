"""
Extrator de espinhas de cabelo (imagem -> hair.custom.strands JSON) para Chibi SD v1.

Uso:
  python validator/extract_hair_spine.py --front "references/hair_female/Cabelo Gabishin Frente.jpeg" --side "references/hair_female/Cabelo Gabishin Lado.jpeg" --out validator/output/gabishin_strands.json --tips 7
  python validator/extract_hair_spine.py --front "references/hair_female/Mariana Kary Cabelo Frente.jpeg" --out validator/output/mariana_strands.json --tips 5

Dependência: Pillow (`pip install pillow`). Não instala automaticamente.
"""

import argparse
import json
import math
from collections import deque
from pathlib import Path
from statistics import median

try:
    from PIL import Image
except ImportError:
    raise SystemExit("Pillow não encontrado. Instale manualmente quando desejar: pip install pillow")


def estimate_bg_rgb(pixels, w, h):
    samples = []
    step_x = max(1, w // 40)
    step_y = max(1, h // 40)
    for x in range(0, w, step_x):
        samples.append(pixels[x, 0][:3])
        samples.append(pixels[x, h - 1][:3])
    for y in range(0, h, step_y):
        samples.append(pixels[0, y][:3])
        samples.append(pixels[w - 1, y][:3])
    return (
        int(median([s[0] for s in samples])),
        int(median([s[1] for s in samples])),
        int(median([s[2] for s in samples])),
    )


def color_dist(c1, c2):
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)


def segment_foreground(img_path, tol=16.0, method="auto"):
    img = Image.open(img_path).convert("RGB")
    w, h = img.size
    px = img.load()
    bg = estimate_bg_rgb(px, w, h)
    bg_lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]

    mask = [[1] * w for _ in range(h)]
    if method == "threshold" or (method == "auto" and bg_lum > 240):
        for y in range(h):
            for x in range(w):
                r, g, b = px[x, y]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                mask[y][x] = 1 if lum < 220 else 0
        return mask, w, h

    # Flood-fill pelas bordas para parar exatamente no contorno wireframe escuro
    visited = [[False] * w for _ in range(h)]
    q = deque()
    for x in range(w):
        q.append((x, 0))
        q.append((x, h - 1))
    for y in range(h):
        q.append((0, y))
        q.append((w - 1, y))

    while q:
        cx, cy = q.popleft()
        if cx < 0 or cy < 0 or cx >= w or cy >= h or visited[cy][cx]:
            continue
        visited[cy][cx] = True
        if color_dist(px[cx, cy], bg) <= tol:
            mask[cy][cx] = 0
            q.append((cx + 1, cy))
            q.append((cx - 1, cy))
            q.append((cx, cy + 1))
            q.append((cx, cy - 1))

    return mask, w, h


def bbox_of_mask(mask, w, h):
    xs, ys = [], []
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if row[x]:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def sample_side_depth(side_mask, sw, sh, side_bb, norm_y, head_depth):
    sx0, sy0, sx1, sy1 = side_bb
    py = int(round(sy0 + norm_y * (sy1 - sy0)))
    py = max(sy0, min(sy1, py))
    row = side_mask[py]
    hits = [x for x in range(sx0, sx1 + 1) if row[x]]
    if not hits:
        return 0.0, 0.045
    cx_norm = ((hits[0] + hits[-1]) * 0.5 - sx0) / max(1, (sx1 - sx0))
    span_norm = (hits[-1] - hits[0]) / max(1, (sx1 - sx0))
    # Frente está à direita na imagem lateral (+Z)
    z = (cx_norm - 0.5) * head_depth
    t = max(0.012, min(0.08, span_norm * head_depth * 0.35))
    return z, t


def extract_strands(front_path, side_path, tips_count, samples_per_strand, head_width, head_height, head_depth, tol, method):
    fmask, fw, fh = segment_foreground(front_path, tol=tol, method=method)
    fbb = bbox_of_mask(fmask, fw, fh)
    if not fbb:
        raise RuntimeError(f"Nenhum cabelo detectado em {front_path}")
    fx0, fy0, fx1, fy1 = fbb
    f_w = max(1, fx1 - fx0)
    f_h = max(1, fy1 - fy0)

    side_data = None
    if side_path:
        smask, sw, sh = segment_foreground(side_path, tol=tol, method=method)
        sbb = bbox_of_mask(smask, sw, sh)
        if sbb:
            side_data = (smask, sw, sh, sbb)

    strands = []
    strip_w = f_w / tips_count

    for s_idx in range(tips_count):
        lx0 = int(round(fx0 + s_idx * strip_w))
        lx1 = int(round(fx0 + (s_idx + 1) * strip_w))
        lx0 = max(fx0, min(fx1, lx0))
        lx1 = max(lx0, min(fx1, lx1))

        # Encontra a altura da ponta mais baixa dentro da faixa vertical
        max_y = fy0
        for y in range(fy1, fy0 - 1, -1):
            if any(fmask[y][x] for x in range(lx0, lx1 + 1)):
                max_y = y
                break

        spine = []
        for k in range(samples_per_strand):
            frac = k / max(1, samples_per_strand - 1)
            py = int(round(fy0 + frac * (max_y - fy0)))
            hits = [x for x in range(lx0, lx1 + 1) if fmask[py][x]]
            if not hits:
                continue

            cx_norm = ((hits[0] + hits[-1]) * 0.5 - fx0) / f_w
            norm_y = (py - fy0) / f_h
            x_val = (cx_norm - 0.5) * head_width
            y_val = (0.5 - norm_y) * head_height
            raw_w = ((hits[-1] - hits[0] + 1) / f_w) * head_width

            if side_data:
                z_val, t_val = sample_side_depth(*side_data, norm_y, head_depth)
            else:
                # Estimativa segura quando falta vista lateral (ex.: Mariana Kary)
                z_val = -0.09 * math.sin(min(1.0, norm_y) * math.pi)
                t_val = max(0.015, raw_w * 0.55)

            is_last = (k == samples_per_strand - 1)
            w_val = min(0.012, raw_w * 0.3) if is_last else max(0.02, raw_w * 0.9)
            if is_last:
                t_val = min(0.012, t_val)

            spine.append({
                "pos": [round(x_val, 4), round(y_val, 4), round(z_val, 4)],
                "w": round(w_val, 4),
                "t": round(t_val, 4),
            })

        if len(spine) >= 2:
            # Garante cumprimento estrito da regra w <= 0.015 na ponta
            spine[-1]["w"] = min(0.012, spine[-1]["w"])
            strands.append({
                "name": f"strand_{s_idx + 1}",
                "anchorSocket": "crown_back",
                "normal": [0.0, 0.0, -1.0 if side_data is None else 1.0],
                "spine": spine,
            })

    return {
        "sourceFront": str(front_path),
        "sourceSide": str(side_path) if side_path else None,
        "sideViewMissing": side_data is None,
        "capOffset": 0.014,
        "hairlineY": 0.48,
        "strands": strands,
        "clips": [],
    }


def main():
    ap = argparse.ArgumentParser(description="Extrai espinhas hair.custom.strands a partir de vistas ortográficas.")
    ap.add_argument("--front", required=True, help="Caminho da imagem frontal")
    ap.add_argument("--side", default=None, help="Caminho da imagem lateral (opcional)")
    ap.add_argument("--out", required=True, help="Arquivo JSON de saída")
    ap.add_argument("--tips", type=int, default=5, help="Quantidade de faixas/pontas traseiras")
    ap.add_argument("--samples", type=int, default=6, help="Pontos por espinha")
    ap.add_argument("--head-width", type=float, default=0.38)
    ap.add_argument("--head-height", type=float, default=0.48)
    ap.add_argument("--head-depth", type=float, default=0.34)
    ap.add_argument("--tol", type=float, default=16.0, help="Tolerância RGB para fundo cinza")
    ap.add_argument("--method", choices=["auto", "floodfill", "threshold"], default="auto")
    args = ap.parse_args()

    result = extract_strands(
        args.front, args.side, args.tips, args.samples,
        args.head_width, args.head_height, args.head_depth, args.tol, args.method
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[OK] {len(result['strands'])} espinhas salvas em: {out}")
    if result["sideViewMissing"]:
        print("[AVISO] Sem vista lateral: profundidade Z estimada por perfil padrão.")


if __name__ == "__main__":
    main()
