import { Teagan, back, front, sleeve } from '@freesewing/teagan'
const p = new Teagan({ measurements: {}, sa: 0 })
console.log(Object.keys(p))
for (const part of [back, front, sleeve]) console.log(part.name, part.measurements, part.optionalMeasurements, Object.keys(part.options||{}), part.from?.name, (part.after||[]).map?.(x=>x.name))
try { p.draft(); console.log('drafted') } catch(e){ console.log('ERR', e.message) }
