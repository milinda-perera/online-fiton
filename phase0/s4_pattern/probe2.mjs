import { Teagan } from '@freesewing/teagan'
const p = new Teagan({ measurements: {}, sa: 0 })
const r = p.draft()
console.log(Object.keys(r), Object.keys(r.parts?.[0]||{}))
console.log(JSON.stringify(r.setStores?.[0]?.logs ?? r.store?.logs ?? {}).slice(0,1500))
console.log(r.config.measurements, r.config.optionalMeasurements)
