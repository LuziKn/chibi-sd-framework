/**
 * Construtor principal Chibi SD v1 (Three.js).
 * - Aplica morph targets esparsos sobre as malhas-mestres compiladas pelo Blender.
 * - Ancora acessórios e cabelos exclusivamente via sockets nomeados.
 * - Evita totalmente primitivas soltas (Sphere/Box/Cylinder/Lathe) para manter silhueta limpa.
 */

import * as THREE from 'three';

// Import dinâmico com versão a cada carga de módulo: o navegador nunca
// reutiliza um hairRibbonBuilder.js antigo do cache HTTP (200, nunca 304).
const HAIR_MODULE_URL = new URL('./hairRibbonBuilder.js', import.meta.url);
HAIR_MODULE_URL.searchParams.set('v', String(Date.now()));
const { buildHairGroup } = await import(HAIR_MODULE_URL.href);

export const ALLOWED_BODY_WEIGHTS = ['pancudo', 'forte', 'magrelo', 'gordo_obeso'];
export const CLEARANCE_MIN = 0.005;
export const CLEARANCE_MAX = 0.015;

export async function loadChibiPack(url = '../assets/chibi_sd_pack.json') {
  // Cache-busting + no-store: o navegador nunca reutiliza um pack antigo (200, nunca 304).
  const fresh = `${url}${url.includes('?') ? '&' : '?'}t=${Date.now()}`;
  const res = await fetch(fresh, { cache: 'no-store' });
  if (!res.ok) {
    throw new Error(`Falha ao carregar pack (${res.status}): ${url}`);
  }
  return res.json();
}

export function clampClearance(value, fallback = 0.008) {
  const num = Number.isFinite(Number(value)) ? Number(value) : fallback;
  return THREE.MathUtils.clamp(num, CLEARANCE_MIN, CLEARANCE_MAX);
}

export function validateSpec(spec, pack = null) {
  const errors = [];
  const warnings = [];

  if (!spec || typeof spec !== 'object') {
    return { valid: false, errors: ['Spec precisa ser um objeto JSON válido.'], warnings };
  }
  if (spec.rig !== 'chibi_sd_v1') {
    errors.push(`rig inválido: esperado "chibi_sd_v1", recebido "${spec.rig}".`);
  }
  if (spec.gender !== 'male' && spec.gender !== 'female') {
    errors.push(`gender inválido: "${spec.gender}". Use "male" ou "female".`);
  }
  if (spec.handMode && spec.handMode !== 'c_grip' && spec.handMode !== 'articulated') {
    errors.push(`handMode inválido: "${spec.handMode}". Use "c_grip" ou "articulated".`);
  }

  if (spec.bodyWeights && typeof spec.bodyWeights === 'object') {
    for (const [k, v] of Object.entries(spec.bodyWeights)) {
      if (!ALLOWED_BODY_WEIGHTS.includes(k)) {
        warnings.push(`Peso de corpo desconhecido ignorado: "${k}".`);
      } else if (typeof v !== 'number' || v < 0 || v > 1) {
        errors.push(`bodyWeights.${k} deve ser número entre 0 e 1 (recebido: ${v}).`);
      }
    }
  }

  if (spec.sockets && typeof spec.sockets === 'object') {
    for (const [sockName, items] of Object.entries(spec.sockets)) {
      if (pack && pack.sockets && !pack.sockets[sockName]) {
        warnings.push(`Socket "${sockName}" não encontrado no pack atual.`);
      }
      if (!Array.isArray(items)) continue;
      for (const item of items) {
        if (item.clearance !== undefined) {
          const c = Number(item.clearance);
          if (!Number.isFinite(c) || c < CLEARANCE_MIN || c > CLEARANCE_MAX) {
            warnings.push(
              `clearance em "${sockName}" (${item.clearance}) será limitado a [${CLEARANCE_MIN}, ${CLEARANCE_MAX}].`
            );
          }
        }
      }
    }
  }

  if (pack && spec.hair && spec.hair.preset) {
    if (!pack.hairPresets || !pack.hairPresets[spec.hair.preset]) {
      warnings.push(`Preset de cabelo "${spec.hair.preset}" não encontrado no pack.`);
    }
  }

  return { valid: errors.length === 0, errors, warnings };
}

/**
 * Monta malha não-indexada (flat shading limpo) com morph targets e suporte a espelhamento X.
 */
export function buildMorphedMesh(entry, weights = {}, material, options = {}) {
  const { mirrorX = false } = options;
  const morphed = entry.verts.map((v) => [v[0], v[1], v[2]]);

  for (const [morphName, deltas] of Object.entries(entry.morphs || {})) {
    const rawW = Number(weights[morphName] ?? 0);
    const w = THREE.MathUtils.clamp(rawW, 0, 1);
    if (w < 1e-4) continue;
    for (const [idx, dx, dy, dz] of deltas) {
      if (!morphed[idx]) continue;
      morphed[idx][0] += dx * w;
      morphed[idx][1] += dy * w;
      morphed[idx][2] += dz * w;
    }
  }

  if (mirrorX) {
    for (let i = 0; i < morphed.length; i++) {
      morphed[i][0] = -morphed[i][0];
    }
  }

  const positions = [];
  const uvs = [];
  const hasUvs = Array.isArray(entry.faceUvs) && entry.faceUvs.length === entry.faces.length;

  for (let f = 0; f < entry.faces.length; f++) {
    const face = entry.faces[f];
    const fuv = hasUvs ? entry.faceUvs[f] : null;
    for (let i = 1; i < face.length - 1; i++) {
      // Espelhar X inverte a orientação; trocamos [i, i+1] para manter normais para fora.
      const order = mirrorX ? [0, i + 1, i] : [0, i, i + 1];
      for (const localIdx of order) {
        const vi = face[localIdx];
        positions.push(morphed[vi][0], morphed[vi][1], morphed[vi][2]);
        if (fuv && fuv[localIdx]) {
          uvs.push(fuv[localIdx][0], fuv[localIdx][1]);
        }
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  if (hasUvs && uvs.length === (positions.length / 3) * 2) {
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  }
  geo.computeVertexNormals();

  return new THREE.Mesh(geo, material);
}

/**
 * Geometria facetada de anel oco (BufferGeometry pura) para coleiras, pulseiras e faixas.
 */
function buildRingBandGeometry(radius, height = 0.03, thickness = 0.01, segments = 10) {
  const ri = Math.max(0.005, radius);
  const ro = ri + Math.max(0.003, thickness);
  const hh = height * 0.5;
  const positions = [];

  const pushTri = (a, b, c) => {
    positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
  };

  for (let s = 0; s < segments; s++) {
    const t0 = (s / segments) * Math.PI * 2;
    const t1 = ((s + 1) / segments) * Math.PI * 2;
    const c0 = Math.cos(t0), s0 = Math.sin(t0);
    const c1 = Math.cos(t1), s1 = Math.sin(t1);

    const p0b = [ro * c0, -hh, ro * s0];
    const p0u = [ro * c0,  hh, ro * s0];
    const p1b = [ro * c1, -hh, ro * s1];
    const p1u = [ro * c1,  hh, ro * s1];

    const i0b = [ri * c0, -hh, ri * s0];
    const i0u = [ri * c0,  hh, ri * s0];
    const i1b = [ri * c1, -hh, ri * s1];
    const i1u = [ri * c1,  hh, ri * s1];

    // Parede externa
    pushTri(p0b, p0u, p1b);
    pushTri(p0u, p1u, p1b);
    // Parede interna
    pushTri(i0b, i1b, i0u);
    pushTri(i0u, i1b, i1u);
    // Tampa superior (+Y)
    pushTri(i0u, p1u, p0u);
    pushTri(i0u, i1u, p1u);
    // Tampa inferior (-Y)
    pushTri(i0b, p0b, p1b);
    pushTri(i0b, p1b, i1b);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.computeVertexNormals();
  return geo;
}

/**
 * Geometria facetada de pino piramidal (ponta em +Z).
 */
function buildPyramidSpikeGeometry(halfWidth = 0.006, length = 0.024) {
  const b0 = [-halfWidth, -halfWidth, 0];
  const b1 = [ halfWidth, -halfWidth, 0];
  const b2 = [ halfWidth,  halfWidth, 0];
  const b3 = [-halfWidth,  halfWidth, 0];
  const tip = [0, 0, length];
  const pos = [];
  const pushTri = (a, b, c) => pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);

  pushTri(b0, b1, tip);
  pushTri(b1, b2, tip);
  pushTri(b2, b3, tip);
  pushTri(b3, b0, tip);
  pushTri(b0, b2, b1);
  pushTri(b0, b3, b2);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return geo;
}

/**
 * Bloco chanfrado mínimo via BufferGeometry para presilhas (double_barrette).
 */
function buildCuboidGeometry(w, h, d) {
  const x = w * 0.5, y = h * 0.5, z = d * 0.5;
  const v = [
    [-x, -y,  z], [ x, -y,  z], [ x,  y,  z], [-x,  y,  z],
    [-x, -y, -z], [ x, -y, -z], [ x,  y, -z], [-x,  y, -z],
  ];
  const q = (a, b, c, dIdx) => [
    ...v[a], ...v[b], ...v[c],
    ...v[a], ...v[c], ...v[dIdx],
  ];
  const pos = [
    ...q(0, 1, 2, 3), // frente +Z
    ...q(5, 4, 7, 6), // trás -Z
    ...q(4, 0, 3, 7), // esq -X
    ...q(1, 5, 6, 2), // dir +X
    ...q(3, 2, 6, 7), // topo +Y
    ...q(4, 5, 1, 0), // base -Y
  ];
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return geo;
}

export function attachAccessoryToSocket(group, sockets, socketName, itemSpec = {}, materialOverride = null, gender = 'male', radiusScale = 1) {
  const sock = sockets ? sockets[socketName] : null;
  if (!sock) return null;

  const clearance = clampClearance(itemSpec.clearance, 0.008);
  const type = itemSpec.type || 'spiked_band';
  const bandColor = itemSpec.color || '#18181c';
  const metalColor = itemSpec.accentColor || '#c5cbd3';

  const bandMat =
    materialOverride || new THREE.MeshStandardMaterial({ color: bandColor, roughness: 0.65, flatShading: true });
  const spikeMat =
    materialOverride ||
    new THREE.MeshStandardMaterial({ color: metalColor, metalness: 0.65, roughness: 0.35, flatShading: true });

  const holder = new THREE.Group();
  holder.name = `acc_${socketName}_${type}`;
  holder.position.set(sock.pos[0], sock.pos[1], sock.pos[2]);
  if (Array.isArray(sock.axis) && sock.axis.length === 3) {
    const axisVec = new THREE.Vector3(...sock.axis).normalize();
    if (axisVec.lengthSq() > 1e-6) {
      holder.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), axisVec);
    }
  }
  holder.userData.socketName = socketName;
  holder.userData.anchorPos = [...sock.pos];
  holder.userData.clearance = clearance;

  if (type === 'double_barrette') {
    const barGeo = buildCuboidGeometry(0.055, 0.012, 0.012);
    const barTop = new THREE.Mesh(barGeo, spikeMat);
    barTop.position.set(0, 0.012, clearance);
    const barBot = new THREE.Mesh(barGeo, spikeMat);
    barBot.position.set(0, -0.012, clearance);
    holder.add(barTop, barBot);
  } else {
    const baseRadius = (sock.radiusByGender && Number.isFinite(Number(sock.radiusByGender[gender]))) ? Number(sock.radiusByGender[gender]) : sock.radius;
    const radius = baseRadius * radiusScale + clearance;
    const height = type === 'spiked_collar' ? 0.032 : 0.026;
    const thickness = 0.01;
    const band = new THREE.Mesh(buildRingBandGeometry(radius, height, thickness, 10), bandMat);
    holder.add(band);

    if (type === 'spiked_collar' || type === 'spiked_band') {
      const count = itemSpec.spikes || (type === 'spiked_collar' ? 8 : 6);
      const spikeGeo = buildPyramidSpikeGeometry(0.006, 0.024);
      for (let i = 0; i < count; i++) {
        const a = (i / count) * Math.PI * 2;
        const spike = new THREE.Mesh(spikeGeo, spikeMat);
        const rr = radius + thickness;
        spike.position.set(Math.cos(a) * rr, 0, Math.sin(a) * rr);
        spike.rotation.y = Math.atan2(Math.cos(a), Math.sin(a));
        holder.add(spike);
      }
    }
  }

  group.add(holder);
  return holder;
}

function countTriangles(root) {
  let tris = 0;
  root.traverse((obj) => {
    if (obj.isMesh && obj.geometry) {
      const pos = obj.geometry.getAttribute('position');
      if (pos) tris += Math.floor(pos.count / 3);
    }
  });
  return tris;
}

/**
 * Monta o personagem completo a partir do spec JSON e do pack compilado.
 * @param {object} spec
 * @param {object} pack
 * @param {object} [options]
 * @param {boolean} [options.silhouetteMode=false]   Renderiza tudo em preto chapado para IoU.
 * @param {boolean} [options.clayMode=false]         Renderiza tudo em argila cinza + wireframe.
 * @param {THREE.Texture|null} [options.faceTexture=null]
 * @param {boolean} [options.alignHeadToNeckTop=false]
 * @param {boolean} [options.alignHairToCrown=false]
 */
export function buildCharacterFromSpec(spec, pack, options = {}) {
  const {
    silhouetteMode = false,
    clayMode = false,
    faceTexture = null,
    alignHeadToNeckTop = false,
    alignHairToCrown = false,
  } = options;

  const check = validateSpec(spec, pack);
  if (!check.valid) {
    throw new Error(`Spec inválido:\n- ${check.errors.join('\n- ')}`);
  }

  const group = new THREE.Group();
  group.name = `chibi_${spec.gender}`;

  const palette = spec.palette || {};
  const silMat = silhouetteMode
    ? new THREE.MeshBasicMaterial({ color: 0x000000, side: THREE.DoubleSide })
    : null;
  const clayMat =
    clayMode && !silhouetteMode
      ? new THREE.MeshStandardMaterial({ color: 0xbcbcc0, roughness: 0.86, metalness: 0.0, flatShading: true })
      : null;
  const overrideMat = silMat || clayMat;

  const skinMat =
    overrideMat ||
    new THREE.MeshStandardMaterial({
      color: palette.skin || '#d79e76',
      roughness: 0.72,
      flatShading: true,
    });

  const headMat =
    overrideMat ||
    new THREE.MeshStandardMaterial({
      color: faceTexture ? 0xffffff : palette.skin || '#d79e76',
      map: faceTexture || null,
      roughness: 0.72,
      flatShading: true,
    });

  const hairMat =
    overrideMat ||
    new THREE.MeshStandardMaterial({
      color: palette.hair || '#1c1a1e',
      roughness: 0.78,
      flatShading: true,
    });

  const weights = spec.bodyWeights || {};
  const sockets = pack.sockets || {};
  const warnings = [...check.warnings];
  const socketsUsed = [];

  // 1. Corpo mestre com morphs
  const bodyEntry = pack.bodies && pack.bodies[spec.gender];
  let bodyMesh = null;
  if (bodyEntry) {
    bodyMesh = buildMorphedMesh(bodyEntry, weights, skinMat);
    bodyMesh.name = `body_${spec.gender}`;
    group.add(bodyMesh);
  } else {
    warnings.push(`Corpo "${spec.gender}" ausente no pack.`);
  }

  // 1b. Calçado modular opcional (malha separada, desligado por padrão)
  let footwearMesh = null;
  const footwearType = spec.footwear && spec.footwear !== 'none' ? spec.footwear : null;
  const footwearKey = footwearType ? `${footwearType}_${spec.gender}` : null;
  const footwearEntry = footwearKey && pack.footwear ? pack.footwear[footwearKey] : null;
  if (footwearEntry) {
    footwearMesh = buildMorphedMesh(footwearEntry, weights, skinMat);
    footwearMesh.name = `footwear_${footwearKey}`;
    group.add(footwearMesh);
  } else if (footwearType) {
    warnings.push(`Calçado "${footwearKey}" não encontrado no pack.`);
  }

  // 2. Cabeça
  const headEntry = pack.heads && pack.heads[spec.gender];
  let headMesh = null;
  if (headEntry) {
    headMesh = buildMorphedMesh(headEntry, {}, headMat);
    headMesh.name = `head_${spec.gender}`;
    if (alignHeadToNeckTop && sockets.neck_top) {
      headMesh.position.set(...sockets.neck_top.pos);
      socketsUsed.push('neck_top');
    }
    group.add(headMesh);
  } else {
    warnings.push(`Cabeça "${spec.gender}" ausente no pack.`);
  }

  // 3. Mãos modulares (c_grip ou articulated)
  const handMode = spec.handMode || 'c_grip';
  const handKey = handMode === 'articulated'
    ? ((spec.gender === 'female' && pack.hands && pack.hands.articulated_female)
        ? 'articulated_female'
        : 'articulated')
    : `c_grip_${spec.gender}`;
  const handEntry = pack.hands && pack.hands[handKey];
  if (handEntry && sockets.wrist_L) {
    const handL = buildMorphedMesh(handEntry, weights, skinMat);
    handL.name = 'hand_L';
    handL.position.set(...sockets.wrist_L.pos);
    handL.userData.socketName = 'wrist_L';
    handL.userData.anchorPos = [...sockets.wrist_L.pos];
    group.add(handL);
    socketsUsed.push('wrist_L');

    const wristRPos = sockets.wrist_R
      ? sockets.wrist_R.pos
      : [-sockets.wrist_L.pos[0], sockets.wrist_L.pos[1], sockets.wrist_L.pos[2]];
    const handR = buildMorphedMesh(handEntry, weights, skinMat, { mirrorX: true });
    handR.name = 'hand_R';
    handR.position.set(...wristRPos);
    handR.userData.socketName = 'wrist_R';
    handR.userData.anchorPos = [...wristRPos];
    group.add(handR);
    socketsUsed.push('wrist_R');
  } else if (!handEntry) {
    warnings.push(`Mão modular "${handKey}" não encontrada no pack (usando geometria da base).`);
  }

  // 4. Cabelo (preset compilado ou custom por espinha)
  // Modo careca = preset ausente e nenhuma mecha custom: não monta grupo nenhum,
  // para nunca emitir a casca/calota (hair_cap_shell) sobre o crânio.
  const hairPresetName = spec.hair && spec.hair.preset;
  const hairCustom = spec.hair && spec.hair.custom;
  const customStrands = hairCustom && Array.isArray(hairCustom.strands) ? hairCustom.strands : [];
  const presetActive = Boolean(hairPresetName && pack.hairPresets && pack.hairPresets[hairPresetName]);

  if (presetActive) {
    const presetMesh = buildMorphedMesh(pack.hairPresets[hairPresetName], {}, hairMat);
    presetMesh.name = `hair_preset_${hairPresetName}`;
    // Os presets já são exportados no espaço local da cabeça (origem no crânio).
    // "Alinhar em crown_back" não deve transladar o cabelo: ele apenas acompanha
    // a cabeça (ex.: quando a cabeça é alinhada em neck_top), ficando na mesma
    // posição com o checkbox ligado ou desligado.
    if (headMesh) presetMesh.position.copy(headMesh.position);
    if (alignHairToCrown && sockets.crown_back) {
      socketsUsed.push('crown_back');
    }
    group.add(presetMesh);
  } else if (hairCustom && headMesh && customStrands.length > 0) {
    const hairGrp = buildHairGroup(hairCustom, headMesh, sockets, palette.hair || '#1c1a1e', overrideMat);
    hairGrp.position.copy(headMesh.position);
    group.add(hairGrp);
  }

  // Clips acompanham o cabelo custom (inclusive careca, onde não há casca nem mechas)
  if (!presetActive && hairCustom && Array.isArray(hairCustom.clips)) {
    for (const clip of hairCustom.clips) {
      const res = attachAccessoryToSocket(group, sockets, clip.socket, clip, overrideMat, spec.gender);
      if (res) socketsUsed.push(clip.socket);
    }
  }

  // 5. Acessórios acoplados via sockets
  if (spec.sockets && typeof spec.sockets === 'object') {
    const bw = spec.bodyWeights || {};
    const wristScale = THREE.MathUtils.clamp(
      1 + 0.10 * (bw.pancudo || 0) + 0.20 * (bw.forte || 0) - 0.22 * (bw.magrelo || 0) + 0.28 * (bw.gordo_obeso || 0),
      0.65,
      1.55
    );
    for (const [sockName, items] of Object.entries(spec.sockets)) {
      if (!Array.isArray(items)) continue;
      const radiusScale = (sockName === 'wrist_L' || sockName === 'wrist_R') ? wristScale : 1;
      for (const item of items) {
        const res = attachAccessoryToSocket(group, sockets, sockName, item, overrideMat, spec.gender, radiusScale);
        if (res) socketsUsed.push(sockName);
      }
    }
  }

  if (clayMode && !silhouetteMode) {
    const edgeMat = new THREE.LineBasicMaterial({ color: 0x202026 });
    const toOutline = [];
    group.traverse((obj) => { if (obj.isMesh && obj.geometry) toOutline.push(obj); });
    for (const m of toOutline) {
      // Threshold 0 (T16): nenhuma aresta real some "pela metade" no modo
      // Clay + Wireframe; só diagonais perfeitamente coplanares são omitidas.
      const edges = new THREE.EdgesGeometry(m.geometry, 0);
      const lines = new THREE.LineSegments(edges, edgeMat);
      lines.name = `${m.name}_wire`;
      m.add(lines);
    }
  }

  const box = new THREE.Box3().setFromObject(group);
  return {
    group,
    bodyMesh,
    headMesh,
    meta: {
      triCount: countTriangles(group),
      socketsUsed: [...new Set(socketsUsed)],
      bounds: box.isEmpty() ? null : { min: box.min.toArray(), max: box.max.toArray() },
      warnings,
    },
  };
}
