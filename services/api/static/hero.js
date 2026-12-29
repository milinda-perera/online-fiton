// Home page figure: one of our own simulated results, a T-shirt dress (95 cm) on the standard female body. Turns slowly; drag to turn it yourself.
import { h } from './lib.js';
export function dressedFigure() {
  const canvas = h('canvas', { 'aria-hidden': 'true' }), box = h('div', { class: 'figure' }, canvas); let free = null, live = true; box.stop = () => { live = false; free?.(); };
  (async () => {
    const THREE = await import('three'), { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js'), g = await new GLTFLoader().loadAsync('/static/guide/dress.glb'); if (!live) return;
    const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }), scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(26, 1, .1, 20), spin = !matchMedia('(prefers-reduced-motion: reduce)').matches; r.setPixelRatio(Math.min(devicePixelRatio, 2));
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8fa59c, 1.5)); for (const [x, y, z, i] of [[2, 3, 3, 1.9], [-3, 2, -2, 1.3]]) { const l = new THREE.DirectionalLight(0xffffff, i); l.position.set(x, y, z); scene.add(l); }
    g.scene.traverse(o => { if (o.isMesh) o.material = new THREE.MeshStandardMaterial(o.name.startsWith('garment') || o.parent?.name.startsWith('garment') ? { color: 0x0f5c4a, roughness: .85, side: THREE.DoubleSide } : { color: 0xcfd8d3, roughness: .95 }); }); scene.add(g.scene);
    let a = .35, down = null; canvas.onpointerdown = e => { down = e.clientX; canvas.setPointerCapture(e.pointerId); }; canvas.onpointermove = e => { if (down != null) { a -= (e.clientX - down) * .01; down = e.clientX; } }; canvas.onpointerup = canvas.onpointercancel = () => down = null; free = () => { r.setAnimationLoop(null); r.dispose(); r.forceContextLoss(); };
    r.setAnimationLoop(() => { const w = box.clientWidth, t = box.clientHeight; if (!w || !t) return; if (canvas.width !== Math.round(w * r.getPixelRatio()) || canvas.height !== Math.round(t * r.getPixelRatio())) { r.setSize(w, t, false); cam.aspect = w / t; cam.updateProjectionMatrix(); }
      if (spin && down == null) a += .0035; const d = 3.0 * Math.max(1, .85 / cam.aspect); cam.position.set(Math.sin(a) * d, 1.2, Math.cos(a) * d); cam.lookAt(0, 1.08, 0); r.render(scene, cam); }); box.classList.add('ready');
  })().catch(() => box.remove()); return box;
}
