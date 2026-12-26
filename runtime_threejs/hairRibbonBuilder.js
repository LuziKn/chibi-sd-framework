/**
 * Construtor procedural de cabelos no estilo Chibi SD (low-poly facetado).
 * - Casca craniana oca (cap) projetada na curvatura real do crânio/orelhas
 *   por raios a partir do centro da cabeça, com folga positiva controlada.
 * - Mechas/franjas/rabos subdivididos e projetados ao longo da curvatura da
 *   cabeça (fora de crânio/orelhas e de camadas internas), com ponta em cunha.
 */

import * as THREE from 'three';

const TAU = Math.PI * 2;

/** Extrai os triângulos do geometry da cabeça em coordenadas locais. */
function getHeadTriangles(headMesh) {
  if (!headMesh || !headMesh.geometry) return [];
  const geo = headMesh.geometry;
  const pos = geo.getAttribute('position');
  if (!pos || pos.count < 3) return [];

  const idx = typeof geo.getIndex === 'function' ? geo.getIndex() : null;
  const total = idx ? idx.count : pos.count;
  const tris = [];
  for (let i = 0; i + 2 < total; i += 3) {
    const ia = idx ? idx.getX(i) : i;
    const ib = idx ? idx.getX(i + 1) : i + 1;
    const ic = idx ? idx.getX(i + 2) : i + 2;
    tris.push([
      [pos.getX(ia), pos.getY(ia), pos.getZ(ia)],
      [pos.getX(ib), pos.getY(ib), pos.getZ(ib)],
      [pos.getX(ic), pos.getY(ic), pos.getZ(ic)],
    ]);
  }
  return tris;
}

/** Centro do crânio + bbox + triângulos: base para os raios radiais. */
function getHeadContext(headMesh) {
  const tris = getHeadTriangles(headMesh);
  if (!tris.length) return null;

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < tris.length; i++) {
    const tri = tris[i];
    for (let j = 0; j < 3; j++) {
      const v = tri[j];
      if (v[0] < minX) minX = v[0];
      if (v[0] > maxX) maxX = v[0];
      if (v[1] < minY) minY = v[1];
      if (v[1] > maxY) maxY = v[1];
      if (v[2] < minZ) minZ = v[2];
      if (v[2] > maxZ) maxZ = v[2];
    }
  }

  const spanY = Math.max(1e-5, maxY - minY);
  // Cabeça chibi canônica: centro do crânio ~0.222 abaixo do topo da coroa.
  let cy = maxY - 0.222;
  cy = Math.max(minY + spanY * 0.15, Math.min(maxY - spanY * 0.15, cy));

  return {
    tris,
    center: {
      x: (minX + maxX) * 0.5,
      y: cy,
      z: (minZ + maxZ) * 0.5,
    },
    bb: { minX, maxX, minY, maxY, minZ, maxZ },
  };
}

/** Interseção mais distante (superfície externa) de um raio com os triângulos. */
function rayFarHit(origin, dir, tris) {
  const ox = origin.x ?? origin[0];
  const oy = origin.y ?? origin[1];
  const oz = origin.z ?? origin[2];
  const dx = dir[0], dy = dir[1], dz = dir[2];
  let best = -1;

  for (let ti = 0; ti < tris.length; ti++) {
    const tri = tris[ti];
    const a = tri[0], b = tri[1], c = tri[2];
    const e1x = b[0] - a[0], e1y = b[1] - a[1], e1z = b[2] - a[2];
    const e2x = c[0] - a[0], e2y = c[1] - a[1], e2z = c[2] - a[2];
    const hx = dy * e2z - dz * e2y;
    const hy = dz * e2x - dx * e2z;
    const hz = dx * e2y - dy * e2x;
    const det = e1x * hx + e1y * hy + e1z * hz;
    if (det > -1e-12 && det < 1e-12) continue;
    const inv = 1 / det;
    const sx = ox - a[0], sy = oy - a[1], sz = oz - a[2];
    const u = inv * (sx * hx + sy * hy + sz * hz);
    if (u < -1e-7 || u > 1 + 1e-7) continue;
    const qx = sy * e1z - sz * e1y;
    const qy = sz * e1x - sx * e1z;
    const qz = sx * e1y - sy * e1x;
    const v = inv * (dx * qx + dy * qy + dz * qz);
    if (v < -1e-7 || u + v > 1 + 1e-7) continue;
    const t = inv * (e2x * qx + e2y * qy + e2z * qz);
    if (t > 1e-6 && t > best) best = t;
  }
  return best >= 0 ? best : null;
}

/**
 * Empurra o ponto radialmente para fora da superfície da cabeça/orelhas
 * mantendo exatamente `clearance` de folga (pontos já distantes ficam livres).
 */
function projectPointOutside(p, center, tris, clearance) {
  const dx = p[0] - center.x;
  const dy = p[1] - center.y;
  const dz = p[2] - center.z;
  const dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
  if (dist < 1e-8) return p;
  const ux = dx / dist, uy = dy / dist, uz = dz / dist;
  const far = rayFarHit(center, [ux, uy, uz], tris);
  if (far === null) return p;
  const target = far + clearance;
  if (dist >= target) return [p[0], p[1], p[2]];
  return [
    center.x + ux * target,
    center.y + uy * target,
    center.z + uz * target,
  ];
}

function projectVectorOutside(v, center, tris, clearance) {
  const out = projectPointOutside([v.x, v.y, v.z], center, tris, clearance);
  return new THREE.Vector3(out[0], out[1], out[2]);
}

/**
 * Gera a casca craniana oca seguindo a curvatura real da cabeça/orelhas.
 * Cada anel é obtido por raios radiais do centro do crânio até a superfície
 * externa + folga controlada (evita atravessar ou flutuar longe).
 * @param {THREE.Mesh} headMesh
 * @param {object} options
 * @param {number} [options.capOffset=0.014]       Expansão radial (recomendado: 0.012–0.018)
 * @param {number} [options.hairlineRatio=0.48]    Altura relativa (0..1) da linha frontal da testa
 * @param {number} [options.backMinRatio=0.22]     Altura relativa (0..1) mínima na nuca
 * @param {number} [options.backCutRatio=0.45]     Corte frontal/traseiro no eixo Z (0..1)
 * @param {number|string} [options.color=0x1c1a1e]
 * @param {THREE.Material|null} [options.materialOverride=null]
 * @returns {THREE.Mesh|null}
 */
export function buildHairCap(headMesh, options = {}) {
  if (!headMesh || !headMesh.geometry) return null;

  const {
    capOffset = 0.014,
    hairlineRatio = 0.60,
    backMinRatio = 0.28,
    backCutRatio = 0.36,
    color = 0x2c2a33,
    materialOverride = null,
  } = options;

  const safeOffset = THREE.MathUtils.clamp(capOffset, 0.008, 0.028);
  const ctx = options.__headCtx || getHeadContext(headMesh);
  if (!ctx) return null;
  const { tris, center, bb } = ctx;

  const hairlineY = THREE.MathUtils.lerp(bb.minY, bb.maxY, hairlineRatio);
  const backMinY = THREE.MathUtils.lerp(bb.minY, bb.maxY, backMinRatio);
  const backCutZ = THREE.MathUtils.lerp(bb.minZ, bb.maxZ, backCutRatio);
  const rx = Math.max(0.02, (bb.maxX - bb.minX) * 0.5);
  const rzFront = Math.max(0.02, bb.maxZ - center.z);
  const rzBack = Math.max(0.02, center.z - bb.minZ);
  const cCut = Math.max(-0.85, Math.min(-0.05, (backCutZ - center.z) / rzBack));

  const nPhi = 32;
  const nRows = 10;
  const edgeClear = 0.0045; // folga mínima junto à linha capilar (sem vão por baixo)
  const rimClear = 0.0042;  // aba/bisel final encostando na superfície da cabeça
  const topFar = rayFarHit(center, [0, 1, 0], tris) ?? Math.max(0.05, bb.maxY - center.y);
  const topPuff = 0.010 + 0.022; // coroa estufada além do couro cabeludo
  const top = [center.x, center.y + topFar + safeOffset + topPuff, center.z];

  // Direções da linha do cabelo: arco frontal suave descendo nas têmporas e nuca.
  const bottomDirs = [];
  const thetaBs = [];
  for (let k = 0; k < nPhi; k++) {
    const phi = (k / nPhi) * TAU;
    const sp = Math.sin(phi), cp = Math.cos(phi);
    const front = Math.max(0, cp);
    let yb = hairlineY + 0.030 * Math.pow(front, 1.8) - 0.012 * sp * sp;
    if (cp < cCut) {
      const t = Math.min(1, (cCut - cp) / (cCut + 1));
      const sm = t * t * (3 - 2 * t);
      yb = yb + (backMinY - yb) * sm;
    }
    const hx = rx * sp * (1 - 0.06 * front);
    const hz = (cp >= 0 ? rzFront : rzBack) * cp;
    const vy = yb - center.y;
    const hl = Math.hypot(hx, vy, hz) || 1;
    const bd = [hx / hl, vy / hl, hz / hl];
    bottomDirs.push(bd);
    thetaBs.push(Math.acos(Math.max(-1, Math.min(1, bd[1]))));
  }

  const gridDirs = [];
  const gridDist = [];
  const gridFar = [];
  for (let row = 1; row <= nRows; row++) {
    const t = row / nRows;
    // Mistura borda->coroa: 0 na linha capilar, 1 a partir de ~55% da altura.
    const u = Math.max(0, Math.min(1, (1 - t) / 0.55));
    const blend = u * u * (3 - 2 * u);
    const rowDirs = [];
    const rowDist = [];
    const rowFar = [];
    for (let k = 0; k < nPhi; k++) {
      const phi = (k / nPhi) * TAU;
      const theta = thetaBs[k] * t;
      const st = Math.sin(theta);
      const dir = [st * Math.sin(phi), Math.cos(theta), st * Math.cos(phi)];
      const rawFar = rayFarHit(center, dir, tris);
      const far = rawFar === null ? Math.max(0.05, topFar * 0.95) : rawFar;
      // Volume só no topo/massa: perto do crânio a folga cai para edgeClear.
      const puff = 0.010 + 0.022 * Math.pow(Math.max(0, dir[1]), 1.8);
      const clear = edgeClear + (safeOffset + puff - edgeClear) * blend;
      rowDirs.push(dir);
      rowFar.push(far);
      rowDist.push(far + clear);
    }
    gridDirs.push(rowDirs);
    gridDist.push(rowDist);
    gridFar.push(rowFar);
  }

  // Saliências abruptas (orelhas): folga extra local para nenhuma aresta cortar o crânio.
  for (let r = 0; r < nRows; r++) {
    for (let k = 0; k < nPhi; k++) {
      const f = gridFar[r][k];
      let mn = f;
      for (let rr = Math.max(0, r - 1); rr <= Math.min(nRows - 1, r + 1); rr++) {
        for (const dk of [-2, -1, 1, 2]) {
          mn = Math.min(mn, gridFar[rr][(k + dk + nPhi) % nPhi]);
        }
      }
      if (f - mn > 0.004) {
        gridDist[r][k] += Math.min(0.012, 0.6 * (f - mn));
      }
    }
  }

  // Dilata o raio pelos vizinhos angulares: nenhuma aresta da calota corta a orelha.
  const rings = [];
  const bottomRingDist = new Array(nPhi).fill(0);
  for (let row = 0; row < nRows; row++) {
    const ring = [];
    for (let k = 0; k < nPhi; k++) {
      let dist = gridDist[row][k];
      // A linha capilar não herda o puff das linhas superiores (mantém a borda colada).
      const rrLo = row === nRows - 1 ? row : Math.max(0, row - 1);
      const rrHi = row < nRows - 1 ? row + 1 : row;
      for (let rr = rrLo; rr <= rrHi; rr++) {
        for (const dk of [-2, -1, 0, 1, 2]) {
          dist = Math.max(dist, gridDist[rr][(k + dk + nPhi) % nPhi]);
        }
      }
      if (row === nRows - 1) bottomRingDist[k] = dist;
      const dir = gridDirs[row][k];
      ring.push([
        center.x + dir[0] * dist,
        center.y + dir[1] * dist,
        center.z + dir[2] * dist,
      ]);
    }
    rings.push(ring);
  }

  // Aba/bisel inferior descendo um pouco mais do que a linha capilar e colada na cabeça.
  const rimRing = [];
  const rimStep = 0.11;
  const rimFars = [];
  const rimDirs = [];
  for (let k = 0; k < nPhi; k++) {
    const theta = Math.min(Math.PI - 0.08, thetaBs[k] + rimStep);
    const phi = (k / nPhi) * TAU;
    const st = Math.sin(theta);
    rimDirs.push([st * Math.sin(phi), Math.cos(theta), st * Math.cos(phi)]);
    const far = rayFarHit(center, rimDirs[k], tris);
    rimFars.push(far === null ? Math.max(0.05, topFar * 0.95) : far);
  }
  const rimData = [];
  for (let k = 0; k < nPhi; k++) {
    const far = rimFars[k];
    const near = [-2, -1, 1, 2].map((dk) => rimFars[(k + dk + nPhi) % nPhi]);
    // Saliências abruptas (orelhas): leve folga extra só na aba para a dobra não cortar.
    const earPad = near.length ? Math.min(0.008, 0.5 * Math.max(0, far - Math.min(...near))) : 0;
    // Não recua em relação à borda superior (cobre a orelha sem criar degrau).
    rimData.push({ dir: rimDirs[k], dist: Math.max(far + rimClear + earPad, bottomRingDist[k]) });
  }
  for (let k = 0; k < nPhi; k++) {
    let dist = rimData[k].dist;
    // Mantém a aba segura sobre saliências (orelhas) sem inflar a borda toda.
    for (const dk of [-2, -1, 1, 2]) {
      dist = Math.max(dist, rimData[(k + dk + nPhi) % nPhi].dist);
    }
    const dir = rimData[k].dir;
    rimRing.push([
      center.x + dir[0] * dist,
      center.y + dir[1] * dist,
      center.z + dir[2] * dist,
    ]);
  }
  rings.push(rimRing);

  const positions = [];
  const pushTri = (a, b, c) => {
    positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
  };

  // Topo (leque)
  for (let k = 0; k < nPhi; k++) {
    const kn = (k + 1) % nPhi;
    pushTri(top, rings[0][k], rings[0][kn]);
  }
  // Faixas (sentido horário externo consistente)
  for (let r = 0; r < rings.length - 1; r++) {
    const r0 = rings[r], r1 = rings[r + 1];
    for (let k = 0; k < nPhi; k++) {
      const kn = (k + 1) % nPhi;
      pushTri(r0[k], r1[k], r1[kn]);
      pushTri(r0[k], r1[kn], r0[kn]);
    }
  }

  if (positions.length === 0) {
    console.warn('[hairRibbonBuilder] Nenhuma face da cabeça atendeu aos filtros de cap.');
    return null;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.computeVertexNormals();

  const mat =
    materialOverride ||
    new THREE.MeshStandardMaterial({
      color,
      roughness: 0.78,
      metalness: 0.05,
      flatShading: true,
      side: THREE.DoubleSide,
    });

  const mesh = new THREE.Mesh(geo, mat);
  mesh.name = 'hair_cap_shell';
  return mesh;
}

/**
 * Converte uma espinha de pontos [{ pos: [x,y,z], w, t }] em uma mecha low-poly
 * com seção em losango, tampa na raiz e ponta piramidal afinada (flat shading).
 * Subdivide os segmentos e projeta os anéis fora da cabeça/orelhas quando
 * `projection` fornece o contexto da cabeça.
 * @param {Array<{pos: number[], w: number, t: number}>} spine
 * @param {number[]} [preferredNormal=[0,0,1]]
 * @param {number|string} [color=0x1c1a1e]
 * @param {THREE.Material|null} [materialOverride=null]
 * @param {{headCtx?: object, clearance?: number, subdivisions?: number}|null} [projection=null]
 * @returns {THREE.Mesh|null}
 */
export function buildHairLock(spine, preferredNormal = [0, 0, 1], color = 0x1c1a1e, materialOverride = null, projection = null) {
  if (!Array.isArray(spine) || spine.length < 2) return null;

  const sub = projection && Number.isFinite(projection.subdivisions)
    ? Math.max(1, Math.floor(projection.subdivisions))
    : 3;

  // Subdivide a espinha preservando os pontos de controle e interpolando w/t.
  const samples = [];
  for (let i = 0; i < spine.length - 1; i++) {
    const s0 = spine[i], s1 = spine[i + 1];
    const p0 = s0.pos, p1 = s1.pos;
    const w0 = Math.max(0.001, Number(s0.w ?? 0.04));
    const t0 = Math.max(0.001, Number(s0.t ?? w0 * 0.5));
    const w1 = Math.max(0.001, Number(s1.w ?? 0.04));
    const t1 = Math.max(0.001, Number(s1.t ?? w1 * 0.5));
    for (let j = 0; j < sub; j++) {
      const u = j / sub;
      samples.push({
        pos: [
          p0[0] + (p1[0] - p0[0]) * u,
          p0[1] + (p1[1] - p0[1]) * u,
          p0[2] + (p1[2] - p0[2]) * u,
        ],
        w: w0 + (w1 - w0) * u,
        t: t0 + (t1 - t0) * u,
      });
    }
  }
  const lastSpine = spine[spine.length - 1];
  const lw = Math.max(0.001, Number(lastSpine.w ?? 0.04));
  samples.push({
    pos: [...lastSpine.pos],
    w: lw,
    t: Math.max(0.001, Number(lastSpine.t ?? lw * 0.5)),
  });

  const nRef = new THREE.Vector3(...preferredNormal);
  if (nRef.lengthSq() < 1e-8) nRef.set(0, 0, 1);
  nRef.normalize();

  const headCtx = projection && projection.headCtx ? projection.headCtx : null;
  const clearance = projection && Number.isFinite(projection.clearance) ? projection.clearance : 0.022;
  const maxW = samples.reduce((m, s) => Math.max(m, Number(s.w ?? 0.04)), 0.001);
  const sagPad = Math.min(0.010, 0.002 + 0.04 * maxW);
  const minClear = clearance + sagPad;
  const SIDES = 6;
  const keepOutside = (v, clear) => (
    headCtx ? projectVectorOutside(v, headCtx.center, headCtx.tris, clear) : v
  );

  const rootClear = Math.max(0.007, Math.min(0.014, minClear * 0.5));
  const sampleClear = (i) => (i === 0 ? rootClear : i === 1 ? minClear * 0.75 : minClear);
  const sampleTaper = (i) => (i === 0 ? 0.52 : i === 1 ? 0.80 : 1.0);

  // 1) Projeta só a linha central, reservando espaço para a espessura do bloco
  //    (evita o efeito "cortina fina" de achatar todos os anéis na superfície).
  //    A raiz é afunilada e encostada no crânio para nascer dentro da calota.
  const pts = samples.map((s, i) => {
    const p = new THREE.Vector3(...s.pos);
    const taper = sampleTaper(i);
    const coreClear = sampleClear(i) + 0.35 * Math.max(0.001, Number(s.t ?? 0.02) * taper) + 0.003;
    return keepOutside(p, coreClear);
  });

  const rings = [];
  for (let i = 0; i < pts.length; i++) {
    const p = pts[i];
    const tangent = new THREE.Vector3();
    if (i === 0) tangent.subVectors(pts[1], pts[0]);
    else if (i === pts.length - 1) tangent.subVectors(pts[i], pts[i - 1]);
    else tangent.subVectors(pts[i + 1], pts[i - 1]);

    if (tangent.lengthSq() < 1e-8) tangent.set(0, -1, 0);
    tangent.normalize();

    const forward = nRef.clone().addScaledVector(tangent, -nRef.dot(tangent));
    if (forward.lengthSq() < 1e-6) {
      const alt = Math.abs(tangent.x) < 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 0, 1);
      forward.copy(alt).addScaledVector(tangent, -alt.dot(tangent));
    }
    forward.normalize();

    const right = new THREE.Vector3().crossVectors(forward, tangent).normalize();
    const taper = sampleTaper(i);
    const clearI = sampleClear(i);
    const wRaw = Math.max(0.001, Number(samples[i].w ?? 0.04));
    const w = Math.max(0.001, wRaw * taper);
    const t = Math.max(0.001, Number(samples[i].t ?? wRaw * 0.5) * taper);
    const isTip = i === samples.length - 1 && wRaw <= 0.015;

    if (isTip) {
      rings.push([keepOutside(p.clone(), minClear + 0.003)]);
    } else {
      const ring = [];
      for (let k = 0; k < SIDES; k++) {
        const ang = (k / SIDES) * TAU;
        const corner = p.clone()
          .addScaledVector(right, Math.cos(ang) * w * 0.5)
          .addScaledVector(forward, Math.sin(ang) * t * 0.5);
        ring.push(keepOutside(corner, clearI));
      }
      rings.push(ring);
    }
  }

  const positions = [];
  const pushTri = (v1, v2, v3) => {
    positions.push(v1.x, v1.y, v1.z, v2.x, v2.y, v2.z, v3.x, v3.y, v3.z);
  };
  const ringCenter = (ring) => {
    const c = new THREE.Vector3();
    for (let i = 0; i < ring.length; i++) c.add(ring[i]);
    c.multiplyScalar(1 / Math.max(1, ring.length));
    return c;
  };

  // Tampa na raiz (fechada em leque hexagonal)
  if (rings[0].length >= 3) {
    const r0 = rings[0];
    const c0 = keepOutside(ringCenter(r0), rootClear);
    for (let k = 0; k < r0.length; k++) {
      pushTri(c0, r0[(k + 1) % r0.length], r0[k]);
    }
  }

  // Corpo e ponta
  for (let i = 0; i < rings.length - 1; i++) {
    const r0 = rings[i];
    const r1 = rings[i + 1];
    if (r0.length < 3) continue;

    if (r1.length === 1) {
      const tip = r1[0];
      for (let k = 0; k < r0.length; k++) {
        pushTri(r0[k], r0[(k + 1) % r0.length], tip);
      }
    } else {
      for (let k = 0; k < r0.length; k++) {
        const kn = (k + 1) % r0.length;
        pushTri(r0[k], r0[kn], r1[k]);
        pushTri(r0[kn], r1[kn], r1[k]);
      }
    }
  }

  // Fecha o fim se não tiver terminado em ponta fina
  const last = rings[rings.length - 1];
  if (last.length >= 3) {
    const cl = keepOutside(ringCenter(last), minClear);
    for (let k = 0; k < last.length; k++) {
      pushTri(cl, last[k], last[(k + 1) % last.length]);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.computeVertexNormals();

  const mat =
    materialOverride ||
    new THREE.MeshStandardMaterial({
      color,
      roughness: 0.78,
      metalness: 0.05,
      flatShading: true,
    });

  return new THREE.Mesh(geo, mat);
}

/**
 * Monta um grupo de cabelo completo a partir de `hair.custom` no character.spec.json.
 * @param {object} customSpec
 * @param {THREE.Mesh} headMesh
 * @param {object} sockets
 * @param {number|string} color
 * @param {THREE.Material|null} [materialOverride=null]
 * @returns {THREE.Group}
 */
export function buildHairGroup(customSpec, headMesh, sockets = {}, color = 0x1c1a1e, materialOverride = null) {
  const group = new THREE.Group();
  group.name = 'hair_custom_group';
  if (!customSpec) return group;

  const headCtx = getHeadContext(headMesh);
  const capOffsetRaw = customSpec.capOffset ?? 0.014;
  const safeCapOffset = THREE.MathUtils.clamp(capOffsetRaw, 0.008, 0.028);

  const cap = buildHairCap(headMesh, {
    capOffset: capOffsetRaw,
    hairlineRatio: customSpec.hairlineY ?? 0.60,
    backMinRatio: customSpec.backMinRatio ?? 0.22,
    backCutRatio: customSpec.backCutRatio ?? 0.45,
    color,
    materialOverride,
    __headCtx: headCtx,
  });
  if (cap) group.add(cap);

  const strands = Array.isArray(customSpec.strands) ? customSpec.strands : [];
  for (let i = 0; i < strands.length; i++) {
    const s = strands[i];
    if (!Array.isArray(s.spine) || s.spine.length < 2) continue;

    // Por padrão spine está em espaço da cabeça; só soma socket se localSpace === true.
    let spine = s.spine;
    if (s.localSpace && s.anchorSocket && sockets[s.anchorSocket]) {
      const sp = sockets[s.anchorSocket].pos;
      spine = s.spine.map((pt) => ({
        pos: [pt.pos[0] + sp[0], pt.pos[1] + sp[1], pt.pos[2] + sp[2]],
        w: pt.w,
        t: pt.t,
      }));
    }

    const layerRaw = Number.isFinite(Number(s.layer))
      ? Number(s.layer)
      : (Number.isFinite(Number(s.layerIndex)) ? Number(s.layerIndex) : 1);
    const layer = THREE.MathUtils.clamp(layerRaw, 0, 4);
    const clearance = safeCapOffset + 0.008 * layer;
    const subdivisions = Number.isFinite(Number(s.subdivisions))
      ? Math.max(1, Math.min(6, Math.floor(Number(s.subdivisions))))
      : 3;

    const lock = buildHairLock(spine, s.normal || [0, 0, 1], color, materialOverride, {
      headCtx,
      clearance,
      subdivisions,
    });
    if (lock) {
      lock.name = s.name || `hair_strand_${i}`;
      lock.userData.anchorSocket = s.anchorSocket || 'hairline_front';
      group.add(lock);
    }
  }

  return group;
}
