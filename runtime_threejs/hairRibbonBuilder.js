/**
 * Construtor procedural de cabelos no estilo Chibi SD (low-poly facetado).
 * - Casca craniana oca (cap) extraída diretamente da geometria da cabeça (sem esferas).
 * - Mechas/franjas/rabos construídos por espinha (spine) com ponta em cunha afinada.
 */

import * as THREE from 'three';

function keyFromVec(x, y, z) {
  return `${Math.round(x * 1e4)},${Math.round(y * 1e4)},${Math.round(z * 1e4)}`;
}

/**
 * Gera a casca craniana oca empurrando as faces do crânio ao longo das normais suavizadas.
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
  const srcPos = headMesh.geometry.getAttribute('position');
  if (!srcPos || srcPos.count < 3) return null;

  headMesh.geometry.computeBoundingBox();
  const bb = headMesh.geometry.boundingBox;
  const hairlineY = THREE.MathUtils.lerp(bb.min.y, bb.max.y, hairlineRatio);
  const backMinY = THREE.MathUtils.lerp(bb.min.y, bb.max.y, backMinRatio);
  const backCutZ = THREE.MathUtils.lerp(bb.min.z, bb.max.z, backCutRatio);
  const bbHalfX = (bb.max.x - bb.min.x) * 0.5;
  const earExcludeX = bbHalfX * 0.72;

  const smoothNormals = new Map();
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  const e1 = new THREE.Vector3();
  const e2 = new THREE.Vector3();
  const fn = new THREE.Vector3();

  for (let i = 0; i < srcPos.count; i += 3) {
    a.fromBufferAttribute(srcPos, i);
    b.fromBufferAttribute(srcPos, i + 1);
    c.fromBufferAttribute(srcPos, i + 2);
    e1.subVectors(b, a);
    e2.subVectors(c, a);
    fn.crossVectors(e1, e2);

    for (const v of [a, b, c]) {
      const k = keyFromVec(v.x, v.y, v.z);
      if (!smoothNormals.has(k)) smoothNormals.set(k, new THREE.Vector3());
      smoothNormals.get(k).add(fn);
    }
  }
  for (const n of smoothNormals.values()) {
    if (n.lengthSq() > 1e-10) n.normalize();
  }

  const outPositions = [];
  const centroid = new THREE.Vector3();

  for (let i = 0; i < srcPos.count; i += 3) {
    a.fromBufferAttribute(srcPos, i);
    b.fromBufferAttribute(srcPos, i + 1);
    c.fromBufferAttribute(srcPos, i + 2);
    centroid.set(0, 0, 0).add(a).add(b).add(c).multiplyScalar(1 / 3);

    // Nunca encapar orelhas abaixo da linha da testa
    const isEarRegion = Math.abs(centroid.x) > earExcludeX && centroid.y < hairlineY;
    if (isEarRegion) continue;

    const inTopDome = centroid.y >= hairlineY;
    const inBackScalp = centroid.y >= backMinY && centroid.z < backCutZ;
    if (!inTopDome && !inBackScalp) continue;

    for (const v of [a, b, c]) {
      const n = smoothNormals.get(keyFromVec(v.x, v.y, v.z)) || new THREE.Vector3(0, 1, 0);
      outPositions.push(
        v.x + n.x * safeOffset,
        v.y + n.y * safeOffset,
        v.z + n.z * safeOffset
      );
    }
  }

  if (outPositions.length === 0) {
    console.warn('[hairRibbonBuilder] Nenhuma face da cabeça atendeu aos filtros de cap.');
    return null;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(outPositions, 3));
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
 * @param {Array<{pos: number[], w: number, t: number}>} spine
 * @param {number[]} [preferredNormal=[0,0,1]]
 * @param {number|string} [color=0x1c1a1e]
 * @param {THREE.Material|null} [materialOverride=null]
 * @returns {THREE.Mesh|null}
 */
export function buildHairLock(spine, preferredNormal = [0, 0, 1], color = 0x1c1a1e, materialOverride = null) {
  if (!Array.isArray(spine) || spine.length < 2) return null;

  const nRef = new THREE.Vector3(...preferredNormal);
  if (nRef.lengthSq() < 1e-8) nRef.set(0, 0, 1);
  nRef.normalize();

  const pts = spine.map((s) => new THREE.Vector3(...s.pos));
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
    const w = Math.max(0.001, Number(spine[i].w ?? 0.04));
    const t = Math.max(0.001, Number(spine[i].t ?? w * 0.5));
    const isTip = i === pts.length - 1 && w <= 0.015;

    if (isTip) {
      rings.push([p.clone()]);
    } else {
      rings.push([
        p.clone().addScaledVector(right, w * 0.5),
        p.clone().addScaledVector(forward, t * 0.5),
        p.clone().addScaledVector(right, -w * 0.5),
        p.clone().addScaledVector(forward, -t * 0.5),
      ]);
    }
  }

  const positions = [];
  const pushTri = (v1, v2, v3) => {
    positions.push(v1.x, v1.y, v1.z, v2.x, v2.y, v2.z, v3.x, v3.y, v3.z);
  };

  // Tampa na raiz
  if (rings[0].length === 4) {
    const r0 = rings[0];
    pushTri(r0[0], r0[2], r0[1]);
    pushTri(r0[0], r0[3], r0[2]);
  }

  // Corpo e ponta
  for (let i = 0; i < rings.length - 1; i++) {
    const r0 = rings[i];
    const r1 = rings[i + 1];
    if (r0.length === 1) continue;

    if (r1.length === 1) {
      const tip = r1[0];
      for (let k = 0; k < 4; k++) {
        pushTri(r0[k], r0[(k + 1) % 4], tip);
      }
    } else {
      for (let k = 0; k < 4; k++) {
        const kn = (k + 1) % 4;
        pushTri(r0[k], r0[kn], r1[k]);
        pushTri(r0[kn], r1[kn], r1[k]);
      }
    }
  }

  // Fecha o fim se não tiver terminado em ponta fina
  const last = rings[rings.length - 1];
  if (last.length === 4) {
    pushTri(last[0], last[1], last[2]);
    pushTri(last[0], last[2], last[3]);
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

  const cap = buildHairCap(headMesh, {
    capOffset: customSpec.capOffset ?? 0.014,
    hairlineRatio: customSpec.hairlineY ?? 0.60,
    backMinRatio: customSpec.backMinRatio ?? 0.22,
    backCutRatio: customSpec.backCutRatio ?? 0.45,
    color,
    materialOverride,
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

    const lock = buildHairLock(spine, s.normal || [0, 0, 1], color, materialOverride);
    if (lock) {
      lock.name = s.name || `hair_strand_${i}`;
      lock.userData.anchorSocket = s.anchorSocket || 'hairline_front';
      group.add(lock);
    }
  }

  return group;
}
