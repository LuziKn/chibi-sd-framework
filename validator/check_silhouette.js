/**
 * Validador Chibi SD v1 (Node.js puro — zero dependências npm externas).
 *
 * Modos de uso:
 * 1) Validar spec (e opcionalmente o pack compilado):
 *    node validator/check_silhouette.js --spec presets/examples/male_chibi_demo.json [--pack assets/chibi_sd_pack.json]
 *
 * 2) Comparar silhueta preta gerada contra máscara de referência PNG (IoU + diff PNG):
 *    node validator/check_silhouette.js --ref tools/out/masculino_mask_front.png --gen render_front.png --diff validator/output/diff_front.png --normalize-bbox --threshold 0.92
 */

import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

const PNG_SIG = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const FORBIDDEN_KEYS = ['SphereGeometry', 'BoxGeometry', 'CylinderGeometry', 'LatheGeometry'];
const ALLOWED_WEIGHTS = ['pancudo', 'forte', 'magrelo', 'gordo_obeso'];

const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i++) {
  let c = i;
  for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
  CRC_TABLE[i] = c >>> 0;
}

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = CRC_TABLE[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function paeth(a, b, c) {
  const p = a + b - c;
  const pa = Math.abs(p - a);
  const pb = Math.abs(p - b);
  const pc = Math.abs(p - c);
  if (pa <= pb && pa <= pc) return a;
  if (pb <= pc) return b;
  return c;
}

function decodePng(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.length < 8 || !buf.subarray(0, 8).equals(PNG_SIG)) {
    throw new Error(`Arquivo não é um PNG válido: ${filePath}`);
  }

  let off = 8;
  let width = 0, height = 0, bitDepth = 0, colorType = 0, interlace = 0;
  const idats = [];

  while (off + 8 <= buf.length) {
    const len = buf.readUInt32BE(off);
    const type = buf.subarray(off + 4, off + 8).toString('ascii');
    const data = buf.subarray(off + 8, off + 8 + len);
    off += 12 + len;

    if (type === 'IHDR') {
      width = data.readUInt32BE(0);
      height = data.readUInt32BE(4);
      bitDepth = data[8];
      colorType = data[9];
      interlace = data[12];
    } else if (type === 'IDAT') {
      idats.push(data);
    } else if (type === 'IEND') {
      break;
    }
  }

  if (bitDepth !== 8 || interlace !== 0) {
    throw new Error(`PNG não suportado (exige 8-bit não entrelaçado): ${filePath}`);
  }
  const channelsMap = { 0: 1, 2: 3, 4: 2, 6: 4 };
  const bpp = channelsMap[colorType];
  if (!bpp) {
    throw new Error(`colorType PNG ${colorType} não suportado em ${filePath}. Exporte em RGB, RGBA ou Grayscale.`);
  }

  const inflated = zlib.inflateSync(Buffer.concat(idats));
  const rowBytes = width * bpp;
  const rgba = new Uint8Array(width * height * 4);
  let prev = null;

  for (let y = 0; y < height; y++) {
    const rowStart = y * (rowBytes + 1);
    const filter = inflated[rowStart];
    const curr = new Uint8Array(rowBytes);

    for (let x = 0; x < rowBytes; x++) {
      const raw = inflated[rowStart + 1 + x];
      const a = x >= bpp ? curr[x - bpp] : 0;
      const b = prev ? prev[x] : 0;
      const c = (prev && x >= bpp) ? prev[x - bpp] : 0;

      if (filter === 0) curr[x] = raw;
      else if (filter === 1) curr[x] = (raw + a) & 0xff;
      else if (filter === 2) curr[x] = (raw + b) & 0xff;
      else if (filter === 3) curr[x] = (raw + Math.floor((a + b) / 2)) & 0xff;
      else if (filter === 4) curr[x] = (raw + paeth(a, b, c)) & 0xff;
      else throw new Error(`Filtro PNG desconhecido (${filter}) em ${filePath}`);
    }

    for (let px = 0; px < width; px++) {
      const di = (y * width + px) * 4;
      const si = px * bpp;
      if (colorType === 0) {
        rgba[di] = rgba[di + 1] = rgba[di + 2] = curr[si];
        rgba[di + 3] = 255;
      } else if (colorType === 2) {
        rgba[di] = curr[si];
        rgba[di + 1] = curr[si + 1];
        rgba[di + 2] = curr[si + 2];
        rgba[di + 3] = 255;
      } else if (colorType === 4) {
        rgba[di] = rgba[di + 1] = rgba[di + 2] = curr[si];
        rgba[di + 3] = curr[si + 1];
      } else {
        rgba[di] = curr[si];
        rgba[di + 1] = curr[si + 1];
        rgba[di + 2] = curr[si + 2];
        rgba[di + 3] = curr[si + 3];
      }
    }
    prev = curr;
  }

  return { width, height, rgba };
}

function encodeRgbPng(filePath, width, height, rgb) {
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length, 0);
    const t = Buffer.from(type, 'ascii');
    const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(Buffer.concat([t, data])), 0);
    return Buffer.concat([len, t, data, crc]);
  };

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;

  const stride = width * 3;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 0;
    raw.set(rgb.subarray(y * stride, (y + 1) * stride), y * (stride + 1) + 1);
  }

  const out = Buffer.concat([
    PNG_SIG,
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)),
    chunk('IEND', Buffer.alloc(0)),
  ]);
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  fs.writeFileSync(filePath, out);
}

function toBinaryMask(img, lumThreshold = 128) {
  const mask = new Uint8Array(img.width * img.height);
  for (let i = 0; i < mask.length; i++) {
    const a = img.rgba[i * 4 + 3];
    if (a < 128) { mask[i] = 0; continue; }
    const lum = 0.299 * img.rgba[i * 4] + 0.587 * img.rgba[i * 4 + 1] + 0.114 * img.rgba[i * 4 + 2];
    mask[i] = lum < lumThreshold ? 1 : 0;
  }
  return mask;
}

function normalizeMaskToSquare(mask, w, h, targetSize = 512, padRatio = 0.06) {
  let minX = w, minY = h, maxX = -1, maxY = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (mask[y * w + x]) {
        if (x < minX) minX = x;
        if (x > maxX) maxX = x;
        if (y < minY) minY = y;
        if (y > maxY) maxY = y;
      }
    }
  }
  const out = new Uint8Array(targetSize * targetSize);
  if (maxX < minX || maxY < minY) return out;

  const bw = maxX - minX + 1;
  const bh = maxY - minY + 1;
  const usable = targetSize * (1 - padRatio * 2);
  const scale = usable / Math.max(bw, bh);
  const dstW = Math.max(1, Math.round(bw * scale));
  const dstH = Math.max(1, Math.round(bh * scale));
  const offX = Math.floor((targetSize - dstW) / 2);
  const offY = Math.floor((targetSize - dstH) / 2);

  for (let dy = 0; dy < dstH; dy++) {
    const sy = Math.min(maxY, minY + Math.floor((dy / dstH) * bh));
    for (let dx = 0; dx < dstW; dx++) {
      const sx = Math.min(maxX, minX + Math.floor((dx / dstW) * bw));
      out[(offY + dy) * targetSize + (offX + dx)] = mask[sy * w + sx];
    }
  }
  return out;
}

function resizeMaskNearest(mask, w, h, tw, th) {
  const out = new Uint8Array(tw * th);
  for (let y = 0; y < th; y++) {
    const sy = Math.min(h - 1, Math.floor((y / th) * h));
    for (let x = 0; x < tw; x++) {
      const sx = Math.min(w - 1, Math.floor((x / tw) * w));
      out[y * tw + x] = mask[sy * w + sx];
    }
  }
  return out;
}

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i++) {
    const t = argv[i];
    if (!t.startsWith('--')) continue;
    const key = t.slice(2);
    const next = argv[i + 1];
    if (!next || next.startsWith('--')) {
      args[key] = true;
    } else {
      args[key] = next;
      i++;
    }
  }
  return args;
}

function validateSpecAndPack(specPath, packPath) {
  const errors = [];
  const warnings = [];
  const raw = fs.readFileSync(specPath, 'utf-8');
  for (const fk of FORBIDDEN_KEYS) {
    if (raw.includes(fk)) errors.push(`Termo proibido detectado no spec: ${fk}`);
  }
  const spec = JSON.parse(raw);

  if (spec.rig !== 'chibi_sd_v1') errors.push(`rig inválido: "${spec.rig}"`);
  if (spec.gender !== 'male' && spec.gender !== 'female') errors.push(`gender inválido: "${spec.gender}"`);
  if (spec.handMode && !['c_grip', 'articulated'].includes(spec.handMode)) {
    errors.push(`handMode inválido: "${spec.handMode}"`);
  }

  for (const [k, v] of Object.entries(spec.bodyWeights || {})) {
    if (!ALLOWED_WEIGHTS.includes(k)) warnings.push(`Peso desconhecido em bodyWeights: ${k}`);
    else if (typeof v !== 'number' || v < 0 || v > 1) errors.push(`bodyWeights.${k} fora de [0,1]: ${v}`);
  }

  for (const [sock, items] of Object.entries(spec.sockets || {})) {
    if (!Array.isArray(items)) continue;
    for (const item of items) {
      if (item.clearance !== undefined && (item.clearance < 0.005 || item.clearance > 0.015)) {
        errors.push(`clearance fora de [0.005, 0.015] no socket "${sock}": ${item.clearance}`);
      }
    }
  }

  const custom = spec.hair?.custom;
  if (custom) {
    if (custom.capOffset !== undefined && (custom.capOffset < 0.012 || custom.capOffset > 0.018)) {
      warnings.push(`hair.custom.capOffset (${custom.capOffset}) fora da faixa recomendada [0.012, 0.018].`);
    }
    for (const strand of custom.strands || []) {
      const spine = strand.spine || [];
      if (spine.length < 2) errors.push(`Mecha "${strand.name}" tem menos de 2 pontos.`);
      else {
        const tipW = spine[spine.length - 1].w;
        if (typeof tipW !== 'number' || tipW > 0.015) {
          errors.push(`Mecha "${strand.name}" sem ponta afinada (último w=${tipW}; exige <= 0.015).`);
        }
      }
    }
  }

  if (packPath && fs.existsSync(packPath)) {
    const pack = JSON.parse(fs.readFileSync(packPath, 'utf-8'));
    const body = pack.bodies?.[spec.gender];
    const head = pack.heads?.[spec.gender];

    for (const [label, entry] of [['body', body], ['head', head]]) {
      if (!entry) { warnings.push(`Malha "${label}.${spec.gender}" ausente no pack.`); continue; }
      const vLen = entry.verts.length;
      for (const face of entry.faces) {
        if (face.some((vi) => vi < 0 || vi >= vLen)) {
          errors.push(`Face com índice fora dos vértices em ${label}.${spec.gender}.`);
          break;
        }
      }
      for (const [mName, deltas] of Object.entries(entry.morphs || {})) {
        if (deltas.some(([vi]) => vi < 0 || vi >= vLen)) {
          errors.push(`Morph "${mName}" possui índice inválido em ${label}.${spec.gender}.`);
        }
      }
    }

    if (body && head && body.verts.length && head.verts.length) {
      const bodyMaxY = Math.max(...body.verts.map((v) => v[1]));
      const headMinY = Math.min(...head.verts.map((v) => v[1]));
      const gap = headMinY - bodyMaxY;
      if (gap > 0.02) {
        errors.push(`Possível cabeça flutuando! Vão vertical entre corpo e cabeça = ${gap.toFixed(4)}.`);
      } else {
        console.log(`[OK] Contato corpo-cabeça verificado (gap=${gap.toFixed(4)}).`);
      }
    }
  } else if (packPath) {
    warnings.push(`Pack não encontrado (checagem geométrica ignorada): ${packPath}`);
  }

  return { errors, warnings };
}

function compareSilhouettes(refPath, genPath, diffPath, normalizeBbox, threshold) {
  const refImg = decodePng(refPath);
  const genImg = decodePng(genPath);
  const refRaw = toBinaryMask(refImg);
  const genRaw = toBinaryMask(genImg);

  let w, h, mRef, mGen;
  if (normalizeBbox) {
    w = h = 512;
    mRef = normalizeMaskToSquare(refRaw, refImg.width, refImg.height, 512);
    mGen = normalizeMaskToSquare(genRaw, genImg.width, genImg.height, 512);
  } else {
    w = refImg.width;
    h = refImg.height;
    mRef = refRaw;
    mGen = (genImg.width === w && genImg.height === h)
      ? genRaw
      : resizeMaskNearest(genRaw, genImg.width, genImg.height, w, h);
  }

  let inter = 0, union = 0, missing = 0, extra = 0;
  const diffRgb = diffPath ? new Uint8Array(w * h * 3) : null;

  for (let i = 0; i < w * h; i++) {
    const r = mRef[i], g = mGen[i];
    if (r && g) {
      inter++; union++;
      if (diffRgb) { diffRgb[i * 3] = 55; diffRgb[i * 3 + 1] = 55; diffRgb[i * 3 + 2] = 65; }
    } else if (r && !g) {
      union++; missing++;
      if (diffRgb) { diffRgb[i * 3] = 40; diffRgb[i * 3 + 1] = 130; diffRgb[i * 3 + 2] = 255; } // Azul = falta volume
    } else if (!r && g) {
      union++; extra++;
      if (diffRgb) { diffRgb[i * 3] = 240; diffRgb[i * 3 + 1] = 60; diffRgb[i * 3 + 2] = 60; } // Vermelho = sobra volume
    } else if (diffRgb) {
      diffRgb[i * 3] = 245; diffRgb[i * 3 + 1] = 245; diffRgb[i * 3 + 2] = 245;
    }
  }

  const iou = union > 0 ? inter / union : 0;
  if (diffPath && diffRgb) {
    encodeRgbPng(diffPath, w, h, diffRgb);
    console.log(`[INFO] Diff salvo em: ${diffPath} (azul=falta volume, vermelho=sobra volume)`);
  }

  console.log(`[SILHUETA] IoU = ${iou.toFixed(4)} | meta >= ${threshold.toFixed(2)} | falta=${missing} px | sobra=${extra} px`);
  return iou >= threshold;
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  let exitCode = 0;

  if (args.spec) {
    const res = validateSpecAndPack(args.spec, args.pack || null);
    for (const w of res.warnings) console.warn(`[AVISO] ${w}`);
    for (const e of res.errors) console.error(`[ERRO] ${e}`);
    if (res.errors.length === 0) console.log(`[OK] Spec válido: ${args.spec}`);
    else exitCode = 1;
  }

  if (args.ref && args.gen) {
    const threshold = Number(args.threshold ?? 0.92);
    const ok = compareSilhouettes(args.ref, args.gen, args.diff || null, Boolean(args['normalize-bbox']), threshold);
    if (!ok) {
      console.error('[FALHA] Silhueta abaixo da meta de IoU.');
      exitCode = 1;
    } else {
      console.log('[OK] Silhueta aprovada!');
    }
  }

  if (!args.spec && !(args.ref && args.gen)) {
    console.log('Uso:');
    console.log('  node validator/check_silhouette.js --spec <spec.json> [--pack <chibi_sd_pack.json>]');
    console.log('  node validator/check_silhouette.js --ref <ref_mask.png> --gen <gen_mask.png> [--diff <out.png>] [--normalize-bbox] [--threshold 0.92]');
  }

  process.exit(exitCode);
}

main();
