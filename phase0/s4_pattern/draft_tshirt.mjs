// Phase 0 step 4: draft a Teagan T-shirt and export panel data as JSON (units: mm in, m out).
import { Teagan, about } from '@freesewing/teagan'
import fs from 'node:fs'
import crypto from 'node:crypto'
const body = JSON.parse(fs.readFileSync(process.argv[2] ?? (process.env.VFP_ARTIFACTS ?? '../artifacts') + '/body/body_fitted.meta.json'))
const m = body.measurements
const sizeSrc = process.env.VFP_SIZE_JSON ? JSON.parse(process.env.VFP_SIZE_JSON) : null   // nominal garment size body measurements, metres
const mm = (k) => Math.round((sizeSrc ? sizeSrc[k] : m[k].value) * 1000)
// Torso circumferences come from the fitted body; the rest are proportional placeholders (documented limitation).
const H = mm('stature')
const measurements = {
  chest: mm('chest_circumference'), waist: mm('waist_circumference'), hips: mm('hip_circumference'),
  biceps: Math.round(0.178 * H), hpsToBust: Math.round(0.146 * H), hpsToWaistBack: Math.round(0.257 * H),
  neck: Math.round(0.217 * H), shoulderToShoulder: Math.round(0.257 * H), shoulderSlope: 13,
  waistToArmpit: Math.round(0.126 * H), waistToHips: Math.round(0.069 * H),
  shoulderToWrist: Math.round(0.371 * H), wrist: Math.round(0.1 * H),
}
// optional body measurements of the size replace the proportional guesses above
const given = { shoulder_width: 'shoulderToShoulder', upper_arm_circumference: 'biceps', neck_circumference: 'neck', arm_length: 'shoulderToWrist', wrist_circumference: 'wrist' }
for (const [k, to] of Object.entries(given)) if (sizeSrc?.[k]) measurements[to] = mm(k)
if (sizeSrc?.back_length) measurements.hpsToWaistBack = mm('back_length') + 15      // the shoulder point sits about 1.5 cm above the neck bone
Object.assign(measurements, JSON.parse(process.env.VFP_MEASUREMENTS_MM ?? '{}'))          // experiments: explicit measurements / style options
const settings = { measurements, sa: 0, complete: false, paperless: false, options: { sleeveLength: 0.25, lengthBonus: Number(process.env.VFP_LENGTH_BONUS ?? 0.0), ...JSON.parse(process.env.VFP_PATTERN_OPTIONS ?? '{}') } }
const pattern = new Teagan(settings).draft()
const PANELS = ['teagan.front', 'teagan.back', 'teagan.sleeve']
const SAMPLE = 24
const bez = (p0, c1, c2, p1, t) => { const u = 1 - t; return [
  u*u*u*p0.x + 3*u*u*t*c1.x + 3*u*t*t*c2.x + t*t*t*p1.x,
  u*u*u*p0.y + 3*u*u*t*c1.y + 3*u*t*t*c2.y + t*t*t*p1.y ] }
const panels = {}
for (const name of PANELS) {
  const part = pattern.parts[0][name]
  const seam = part.paths.seam
  if (!seam) throw new Error('no seam path on ' + name)
  const pts = []; let cur = null; const segs = []
  for (const op of seam.ops) {
    if (op.type === 'move') { cur = op.to; pts.push([op.to.x, op.to.y]); segs.push({ kind: 'move', start: pts.length - 1 }) }
    else if (op.type === 'line') { pts.push([op.to.x, op.to.y]); segs.push({ kind: 'line', end: pts.length - 1 }); cur = op.to }
    else if (op.type === 'curve') {
      for (let i = 1; i <= SAMPLE; i++) pts.push(bez(cur, op.cp1, op.cp2, op.to, i / SAMPLE))
      segs.push({ kind: 'curve', end: pts.length - 1 }); cur = op.to
    } else if (op.type === 'close') { segs.push({ kind: 'close' }) }
  }
  // drop duplicated closing point
  const a = pts[0], b = pts[pts.length - 1]
  if (Math.hypot(a[0]-b[0], a[1]-b[1]) < 1e-6) pts.pop()
  panels[name.split('.')[1]] = {
    id: name.split('.')[1], outline_m: pts.map(([x, y]) => [x / 1000, y / 1000]),  // FreeSewing y points down
    seam_segments: segs,
    cut: part.store?.get?.('cut') ?? null,
    points: Object.fromEntries(Object.entries(part.points).filter(([k]) => !k.startsWith('_')).map(([k, v]) => [k, [v.x / 1000, v.y / 1000]])),
  }
}
const out = {
  schema_version: '1.0', source: { name: 'freesewing/teagan', version: about.version ?? '4.10.2', license: 'MIT', core: '4.10.2' },
  units: 'm', coordinate_system: '2D, x right, y DOWN (FreeSewing native); panel-local origin', input_measurements_mm: measurements,
  settings: { sa: 0, options: settings.options }, panels,
}
fs.mkdirSync((process.env.VFP_ARTIFACTS ?? '../artifacts') + '/pattern', { recursive: true })
const text = JSON.stringify(out, null, 1)
fs.writeFileSync((process.env.VFP_ARTIFACTS ?? '../artifacts') + '/pattern/teagan_panels.json', text)
fs.writeFileSync((process.env.VFP_ARTIFACTS ?? '../artifacts') + '/pattern/teagan_panels.sha256', crypto.createHash('sha256').update(text).digest('hex'))
// SVG for reference
fs.writeFileSync((process.env.VFP_ARTIFACTS ?? '../artifacts') + '/pattern/teagan.svg', pattern.render())
for (const [k, p] of Object.entries(panels)) {
  const xs = p.outline_m.map(q => q[0]), ys = p.outline_m.map(q => q[1])
  console.log(k, 'pts', p.outline_m.length, 'w', (Math.max(...xs) - Math.min(...xs)).toFixed(3), 'h', (Math.max(...ys) - Math.min(...ys)).toFixed(3), 'cut', JSON.stringify(p.cut))
}
console.log('pattern warnings:', JSON.stringify(pattern.setStores[0].logs.warn?.slice(0,5)), 'errors:', JSON.stringify(pattern.setStores[0].logs.error?.slice(0,5)))
