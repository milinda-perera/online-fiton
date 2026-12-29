// Hair for the figure in the 3D view. Only drawn, never simulated: it adds nothing to the time of a try-on and works for every result, because all bodies
// have the same mesh. Data: build_look.py.
import * as THREE from 'three';
const HERE = new URL('./look/', import.meta.url), POINTS = 6;
export const HAIRS = [['Black', '#17120f'], ['Dark brown', '#33211a'], ['Brown', '#5a3a26'], ['Blond', '#b08a56'], ['Grey', '#8f8c88']];
const bin = async n => { const r = await fetch(new URL(n, HERE)); if (!r.ok) throw Error(n + ' ' + r.status); return r.arrayBuffer(); }, once = {}, get = (k, f) => once[k] ??= f();
const scalpMap = () => get('scalp', async () => { const t = await new THREE.TextureLoader().loadAsync(new URL('scalp.png', HERE).href); t.flipY = false; return t; });
const scalpMat = new THREE.MeshStandardMaterial({ name: 'person_scalp', roughness: 1, transparent: true, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }), hairMat = new THREE.MeshStandardMaterial({ name: 'person_hair', vertexColors: true, roughness: .5, side: THREE.DoubleSide });

/** A copy of the body on which the scalp can be coloured; the body itself is not touched. */
async function laidOut(geo) {
  const q = new Uint16Array(await get('uv', () => bin('uv.bin'))), index = geo.index.array; if (index.length * 2 !== q.length) return null;      // not our body mesh
  if (!geo.attributes.normal) geo.computeVertexNormals(); const g = geo.toNonIndexed(); g.setAttribute('uv', new THREE.BufferAttribute(q, 2, true)); return g;
}
/** Every strand is a thin ribbon. Its points are fixed to triangles of the head, so the hair follows any head. */
async function hair(geo, style) {
  const raw = await get(style, () => bin(`hair_${style}.bin`)), v = new DataView(raw), count = raw.byteLength / 10, S = count / POINTS, pos = geo.attributes.position, ix = geo.index.array;
  const P = new Float32Array(count * 3), out = new Float32Array(count * 6), nor = new Float32Array(count * 6), col = new Float32Array(count * 6), idx = new Uint32Array(S * (POINTS - 1) * 6), mid = [0, 0, 0];
  for (let i = 0; i < count; i++) { const o = i * 10, f = v.getUint16(o, true) * 3, a = v.getUint8(o + 2) / 255, b = v.getUint8(o + 3) / 255; for (let c = 0; c < 3; c++) { const x = a * pos.array[ix[f] * 3 + c] + b * pos.array[ix[f + 1] * 3 + c] + (1 - a - b) * pos.array[ix[f + 2] * 3 + c] + v.getInt16(o + 4 + c * 2, true) / 1e4; P[i * 3 + c] = x; mid[c] += x / count; } }
  const p = new THREE.Vector3(), t = new THREE.Vector3(), n = new THREE.Vector3(), w = new THREE.Vector3(), wide = style === 'short' ? .0008 : .0009;
  for (let s = 0, k = 0; s < S; s++) {
    const tone = .72 + .56 * ((Math.sin(s * 12.9898) * 43758.5453) % 1 + 1) % 1;
    for (let j = 0; j < POINTS; j++) {
      const i = s * POINTS + j, a = Math.max(j - 1, 0) + s * POINTS, b = Math.min(j + 1, POINTS - 1) + s * POINTS; p.fromArray(P, i * 3); t.fromArray(P, b * 3).sub(n.fromArray(P, a * 3)).normalize(); n.set(p.x - mid[0], p.y - mid[1] + .02, p.z - mid[2]).normalize(); w.crossVectors(t, n).normalize().multiplyScalar(wide * (style === 'short' ? 1 - .8 * j / (POINTS - 1) : 1));
      n.addScaledVector(t, -n.dot(t)).normalize(); const shade = tone * (.55 + .45 * j / (POINTS - 1));
      for (let e = 0; e < 2; e++) { const m = (i * 2 + e) * 3, g = e ? 1 : -1; out[m] = p.x + g * w.x; out[m + 1] = p.y + g * w.y; out[m + 2] = p.z + g * w.z; nor[m] = n.x; nor[m + 1] = n.y; nor[m + 2] = n.z; col[m] = col[m + 1] = col[m + 2] = shade; }
      if (j) { const q = i * 2; idx.set([q - 2, q - 1, q, q - 1, q + 1, q], k); k += 6; }
    }
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(out, 3)); g.setAttribute('normal', new THREE.BufferAttribute(nor, 3)); g.setAttribute('color', new THREE.BufferAttribute(col, 3)); g.setIndex(new THREE.BufferAttribute(idx, 1)); return g;
}
/** Give a loaded body mesh hair. o: {hair: '#rrggbb', style: 'short'|'tied'}, or null for none. Calling it again changes it. */
export async function person(mesh, o) {
  const turn = mesh.userData.turn = (mesh.userData.turn ?? 0) + 1, shave = () => { for (const c of [...mesh.children]) if (c.name.startsWith('person_')) { mesh.remove(c); if (c.name === 'person_hair') c.geometry.dispose(); } };
  if (!o) return shave();
  const [map, g, strands] = await Promise.all([scalpMap(), mesh.userData.laidOut ??= laidOut(mesh.geometry), hair(mesh.geometry, o.style)]); if (!g || turn !== mesh.userData.turn) return strands.dispose();
  shave(); hairMat.color.set(o.hair); scalpMat.alphaMap = map; scalpMat.color.set(o.hair).multiplyScalar(.6);
  const s = new THREE.Mesh(g, scalpMat), h = new THREE.Mesh(strands, hairMat); s.name = 'person_scalp'; h.name = 'person_hair'; mesh.add(s, h);
}
