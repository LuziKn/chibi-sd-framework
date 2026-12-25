"""
Utilitário de referência ortográfica para Chibi SD v1:
- Gera overlay com grade normalizada Y = 0.0 (chão/sola) até Y = 1.0 (topo).
- Separa folhas de 3 vistas (frente, lado, costas) e salva máscaras PNG pretas/brancas
  prontas para `validator/check_silhouette.js --ref ...`.

Uso:
  python tools/reference_grid.py --input "references/bodies/male/Masculino.jpeg" --out validator/output/masculino --views 3
  python tools/reference_grid.py --input "references/hair_female/Cabelo Gabishin Frente.jpeg" --out validator/output/gabishin_frente --views 1

Dependência: Pillow (`pip install pillow`). Não instala automaticamente.
"""

import argparse
import math
from collections import deque
from pathlib import Path
from statistics import median

try:
    from PIL import Image, ImageDraw
except ImportError:
    raise SystemExit("Pillow não encontrado. Instale manualmente quando desejar: pip install pillow")


def estimate_bg(px, w, h):
    samples = []
    for x in range(0, w, max(1, w // 40)):
        samples.append(px[x, 0][:3])
        samples.append(px[x, h - 1][:3])
    for y in range(0, h, max(1, h // 40)):
        samples.append(px[0, y][:3])
        samples.append(px[w - 1, y][:3])
    return tuple(int(median([s[i] for s in samples])) for i in range(3))


def build_mask(img, tol=16.0):
    w, h = img.size
    px = img.load()
    bg = estimate_bg(px, w, h)
    mask = [[1] * w for _ in range(h)]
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
        r, g, b = px[cx, cy]
        dist = math.sqrt((r - bg[0]) ** 2 + (g - bg[1]) ** 2 + (b - bg[2]) ** 2)
        if dist <= tol:
            mask[cy][cx] = 0
            q.append((cx + 1, cy))
            q.append((cx - 1, cy))
            q.append((cx, cy + 1))
            q.append((cx, cy - 1))
    return mask


def find_horizontal_runs(mask, w, h, min_width=16):
    col_has = [any(mask[y][x] for y in range(h)) for x in range(w)]
    runs = []
    start = None
    for x, has in enumerate(col_has):
        if has and start is None:
            start = x
        elif not has and start is not None:
            if x - start >= min_width:
                runs.append((start, x - 1))
            start = None
    if start is not None and w - start >= min_width:
        runs.append((start, w - 1))
    return runs


def bbox_in_x(mask, h, x0, x1):
    min_y, max_y = h, -1
    min_x, max_x = x1 + 1, x0 - 1
    for y in range(h):
        row = mask[y]
        for x in range(x0, x1 + 1):
            if row[x]:
                if y < min_y: min_y = y
                if y > max_y: max_y = y
                if x < min_x: min_x = x
                if x > max_x: max_x = x
    if max_y < min_y:
        return None
    return min_x, min_y, max_x, max_y


def save_square_mask(mask, bb, out_path, size=512, pad_ratio=0.06):
    x0, y0, x1, y1 = bb
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    crop = Image.new("RGB", (bw, bh), (255, 255, 255))
    cp = crop.load()
    for y in range(bh):
        for x in range(bw):
            if mask[y0 + y][x0 + x]:
                cp[x, y] = (0, 0, 0)

    usable = size * (1.0 - pad_ratio * 2.0)
    scale = usable / max(bw, bh)
    nw, nh = max(1, int(round(bw * scale))), max(1, int(round(bh * scale)))
    resized = crop.resize((nw, nh), Image.NEAREST)

    canvas = Image.new("RGB", (size, size), (255, 255, 255))
    canvas.paste(resized, ((size - nw) // 2, (size - nh) // 2))
    canvas.save(out_path, "PNG")


def draw_grid_overlay(img, runs_bbs, out_path):
    overlay = img.copy().convert("RGBA")
    draw = ImageDraw.Draw(overlay, "RGBA")

    global_y0 = min(bb[1] for bb in runs_bbs)
    global_y1 = max(bb[3] for bb in runs_bbs)
    total_h = max(1, global_y1 - global_y0)

    for step in range(11):
        frac = step / 10.0  # 0.0 chão -> 1.0 topo
        y = int(round(global_y1 - frac * total_h))
        is_major = step in (0, 5, 10)
        color = (0, 220, 255, 190 if is_major else 110)
        draw.line([(0, y), (overlay.width, y)], fill=color, width=2 if is_major else 1)
        draw.text((8, max(2, y - 13)), f"Y={frac:.1f}", fill=(255, 240, 120, 240))

    for idx, (x0, y0, x1, y1) in enumerate(runs_bbs):
        mid_x = (x0 + x1) // 2
        draw.line([(mid_x, y0), (mid_x, y1)], fill=(255, 120, 120, 160), width=1)
        draw.rectangle([x0, y0, x1, y1], outline=(120, 255, 120, 170), width=2)
        draw.text((x0 + 4, max(2, y0 - 16)), f"V{idx + 1}", fill=(120, 255, 120, 240))

    overlay.convert("RGB").save(out_path, "PNG")


def main():
    ap = argparse.ArgumentParser(description="Gera grade Y=0..1 e máscaras PNG para validação.")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True, help="Prefixo de saída (ex.: validator/output/masculino)")
    ap.add_argument("--views", type=int, default=3, choices=[1, 3])
    ap.add_argument("--tol", type=float, default=16.0)
    ap.add_argument("--size", type=int, default=512)
    args = ap.parse_args()

    img = Image.open(args.input).convert("RGB")
    w, h = img.size
    mask = build_mask(img, tol=args.tol)

    out_prefix = Path(args.out)
    out_prefix.parent.mkdir(parents=True, exist_ok=True)

    runs = find_horizontal_runs(mask, w, h)
    if args.views == 1 or len(runs) < 3:
        bb = bbox_in_x(mask, h, 0, w - 1)
        if not bb:
            raise RuntimeError("Nenhuma silhueta encontrada na imagem.")
        runs_bbs = [bb]
        view_names = ["single"]
    else:
        # Seleciona os 3 maiores blocos (frente, lado, costas) em ordem esquerda->direita
        top3 = sorted(runs, key=lambda r: r[1] - r[0], reverse=True)[:3]
        top3.sort(key=lambda r: r[0])
        runs_bbs = [bbox_in_x(mask, h, r[0], r[1]) for r in top3]
        view_names = ["front", "side", "back"]

    grid_path = out_prefix.parent / f"{out_prefix.name}_grid.png"
    draw_grid_overlay(img, runs_bbs, grid_path)
    print(f"[OK] Grade salva em: {grid_path}")

    for vname, bb in zip(view_names, runs_bbs):
        mp = out_prefix.parent / f"{out_prefix.name}_mask_{vname}.png"
        save_square_mask(mask, bb, mp, size=args.size)
        print(f"[OK] Máscara {vname}: {mp}")


if __name__ == "__main__":
    main()
