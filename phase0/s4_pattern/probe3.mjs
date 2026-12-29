import { Teagan } from '@freesewing/teagan'
const p = new Teagan({ measurements: {}, sa: 0 }); const r=p.draft()
console.log(JSON.stringify(r.config.measurements), JSON.stringify(r.config.optionalMeasurements))
