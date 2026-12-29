// The measuring guide: a 3D figure with a tape line at every measurement. The lines are computed on the same body by build_guide.py.
import { h } from './lib.js';
export const MEASURES = [      // key, name, how to measure, group (null = required), min, max in cm
  ['stature', 'Height', 'Stand without shoes, back against a wall. Measure from the floor to the top of your head.', '', 120, 230],
  ['chest_circumference', 'Chest / bust', 'Around the fullest part of the chest. Keep the tape level all the way round, arms relaxed.', '', 60, 160],
  ['waist_circumference', 'Waist', 'Around the narrowest part of your middle, usually a little above the belly button. If you have no clear narrow part, measure level with the belly button. Breathe out normally and do not pull in.', '', 50, 160],
  ['hip_circumference', 'Hip', 'Around the widest part of the hips and bottom, feet together.', '', 60, 170],
  ['belly_circumference', 'Belly', 'Around your middle, level with the belly button. Keep the tape level, breathe out normally and do not pull in.', 'Middle', 50, 180],
  ['neck_circumference', 'Neck', 'Around the middle of the neck, with one finger between tape and skin.', 'Upper body', 24, 60],
  ['shoulder_width', 'Shoulder width', 'Across the back, from the edge of one shoulder to the edge of the other. Ask someone to help.', 'Upper body', 28, 65],
  ['underbust_circumference', 'Underbust', 'Directly under the bust, tape level and snug.', 'Upper body', 50, 150],
  ['back_length', 'Back length', 'Down the spine, from the bone you can feel at the base of your neck to your waist.', 'Upper body', 28, 60],
  ['upper_arm_circumference', 'Upper arm', 'Around the fullest part of the upper arm, arm hanging relaxed.', 'Arms', 18, 60],
  ['arm_length', 'Arm length', 'From the shoulder edge, over a slightly bent elbow, to the wrist bone.', 'Arms', 40, 80],
  ['wrist_circumference', 'Wrist', 'Around the wrist, just above the wrist bone.', 'Arms', 11, 26],
  ['inseam', 'Inside leg', 'From the crotch straight down to the floor, without shoes.', 'Legs', 50, 110],
  ['thigh_circumference', 'Thigh', 'Around the fullest part of one leg, just below the crotch.', 'Legs', 35, 100],
  ['calf_circumference', 'Calf', 'Around the fullest part of the lower leg.', 'Legs', 22, 65]];
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
/** Returns an element with .focus3d(key), .build('male'|'female') and .stop(). */
export function bodyGuide(build = 'female', { overview = true } = {}) {
  const canvas = h('canvas', { 'aria-hidden': 'true' }), tag = h('span', { class: 'tapetag', hidden: true }), box = h('div', { class: 'figure' }, canvas, tag, h('p', { class: 'figwait' }, 'Loading the 3D guide…'));
  let live = true, key = null, who = build, api3 = null;
  box.focus3d = k => { key = k; api3?.aim(); }; box.build = b => { if (b !== who) { who = b; api3?.load(); } }; box.stop = () => { live = false; api3?.free(); };
  (async () => {
    const THREE = await import('three'), { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js'); if (!live) return;
    const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }), scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(28, 1, .05, 20); r.setPixelRatio(Math.min(devicePixelRatio, 2));
    scene.add(new THREE.HemisphereLight(0xffffff, 0x9fb0a9, 1.6)); for (const [x, y, z, i] of [[2, 3, 3, 1.7], [-3, 2, -3, 1.4]]) { const l = new THREE.DirectionalLight(0xffffff, i); l.position.set(x, y, z); scene.add(l); }
    const clay = new THREE.MeshStandardMaterial({ color: 0xcfd8d3, roughness: .95 }), quiet = new THREE.MeshBasicMaterial({ color: 0x4d6a60 }), tape = new THREE.MeshBasicMaterial({ color: 0xf2b705 });
    let group = null, data = null, turn = 0, at = { t: new THREE.Vector3(0, .85, 0), d: 4.1, a: 0 }, to = structuredClone({ d: 4.1, a: 0 }); to.t = at.t.clone(); let spot = null;
    const tube = (q, thick, mat) => { const p = q.line.map(v => new THREE.Vector3(...v)); if (q.closed) p.pop(); return new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(p, q.closed), Math.max(2, p.length * 2), thick, 8, q.closed), mat); };
    async function load() {
      const mine = who, [g, d] = await Promise.all([new GLTFLoader().loadAsync(`/static/guide/${mine}.glb`), fetch(`/static/guide/${mine}.json`).then(x => x.json())]); if (!live || mine !== who) return;
      if (group) scene.remove(group); group = new THREE.Group(); data = d; g.scene.traverse(o => { if (o.isMesh) { o.geometry.computeVertexNormals(); o.material = clay; } }); group.add(g.scene);
      for (const [k, q] of Object.entries(d)) { const a = tube(q, .0022, quiet), b = tube(q, .0065, tape); a.name = 'q:' + k; b.name = 'on:' + k; group.add(a, b); }
      scene.add(group); box.classList.add('ready'); aim();
    }
    function aim() {
      if (!data) return; const q = key && data[key];
      group.children.forEach(o => { if (o.name.startsWith('q:')) o.visible = overview && o.name !== 'q:' + key; if (o.name.startsWith('on:')) o.visible = o.name === 'on:' + key; });
      if (!q) { spot = null; to.t.set(0, .85, 0); to.d = 4.1; to.a = 0; } else {
        const b = new THREE.Box3().setFromPoints(q.line.map(v => new THREE.Vector3(...v))), c = b.getCenter(new THREE.Vector3()), size = b.getSize(new THREE.Vector3()).length();
        to.t.copy(c); to.t.x *= .7; to.d = Math.min(4.1, Math.max(/neck|wrist|arm/.test(key) ? 1.6 : 2.5, size * 2.9)); to.a = q.view === 'back' ? Math.PI : q.view === 'side' ? .75 : .22; if (key === 'stature') { to.t.set(0, .85, 0); to.d = 4.1; to.a = 0; }
        const f = new THREE.Vector3(Math.sin(to.a), 0, Math.cos(to.a)); spot = q.line.map(v => new THREE.Vector3(...v)).reduce((m, p) => p.dot(f) > m.dot(f) + 1e-4 ? p : m); if (!q.closed) spot = new THREE.Vector3(...q.line[q.line.length >> 1]);
        const i = MEASURES.findIndex(m => m[0] === key); tag.textContent = `${i + 1}  ${MEASURES[i][1]}`;
      }
      if (still) { at.t.copy(to.t); at.d = to.d; at.a = to.a; }
    }
    // drag to turn; the next chosen measurement turns the figure back by itself
    let down = null; canvas.onpointerdown = e => { down = e.clientX; canvas.setPointerCapture(e.pointerId); }; canvas.onpointermove = e => { if (down != null) { to.a -= (e.clientX - down) * .01; at.a = to.a; down = e.clientX; } }; canvas.onpointerup = canvas.onpointercancel = () => down = null;
    r.setAnimationLoop(() => {
      if (!box.isConnected && turn++ > 600) return free(); const w = box.clientWidth, ht = box.clientHeight; if (!w || !ht) return;
      if (canvas.width !== Math.round(w * r.getPixelRatio()) || canvas.height !== Math.round(ht * r.getPixelRatio())) { r.setSize(w, ht, false); cam.aspect = w / ht; cam.updateProjectionMatrix(); }
      at.t.lerp(to.t, .1); at.d += (to.d - at.d) * .1; at.a += (to.a - at.a) * .1; const d = at.d * Math.max(1, .62 / cam.aspect); cam.position.set(at.t.x + Math.sin(at.a) * d, at.t.y + d * .05, at.t.z + Math.cos(at.a) * d); cam.lookAt(at.t); r.render(scene, cam);
      tag.hidden = !spot; if (spot) { const p = spot.clone().project(cam); tag.style.left = Math.min(w - 70, Math.max(70, (p.x + 1) / 2 * w)) + 'px'; tag.style.top = Math.max(34, (1 - p.y) / 2 * ht) + 'px'; }
    });
    const free = () => { r.setAnimationLoop(null); r.dispose(); r.forceContextLoss(); }; api3 = { aim, load, free }; await load();
  })().catch(() => { box.classList.add('failed'); box.querySelector('.figwait').textContent = 'The 3D guide cannot be shown on this device. Follow the written steps.'; });
  return box;
}
