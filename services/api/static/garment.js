// Flat drawing of a garment in its real proportions: product picture, and the guide for measuring a garment. Same shape rules as phase0/vfp/tailor.py.
const NS = 'http://www.w3.org/2000/svg';
const s = (t, a = {}, ...k) => { const e = document.createElementNS(NS, t); for (const [n, v] of Object.entries(a)) if (v != null) e.setAttribute(n, v); e.append(...k); return e; };
const ROUND = 'Lay the garment flat, measure straight across, then double it.';
// key, name, where to measure, group ('' = needed), smallest, largest
export const GARMENT = [
  ['chest', 'Chest', `All the way round, just below the armholes. ${ROUND}`, '', 50, 200],
  ['length', 'Length', 'From the highest point of the shoulder, next to the neckline, straight down to the hem. About 65 cm is a T-shirt, 90 cm or more is a dress.', '', 35, 130],
  ['shoulder_width', 'Shoulder width', 'Straight across the back, from one sleeve seam to the other.', '', 22, 75],
  ['sleeve_length', 'Sleeve length', 'Along the top of the sleeve, from the shoulder seam to the end of the cuff.', '', 8, 85],
  ['hem', 'Hem', `All the way round the bottom edge. ${ROUND}`, '', 50, 300],
  ['waist', 'Waist', `All the way round at the narrowest place. ${ROUND}`, 'Waist and hips', 45, 200],
  ['waist_height', 'Shoulder to waist', 'From the highest point of the shoulder straight down to the narrowest place.', 'Waist and hips', 28, 60],
  ['hip', 'Hips', `All the way round at the hips, about 20 cm below the waist. ${ROUND}`, 'Waist and hips', 50, 220],
  ['hip_height', 'Shoulder to hips', 'From the highest point of the shoulder straight down to where you measured the hips.', 'Waist and hips', 40, 95],
  ['armhole_depth', 'Armhole depth', 'From the highest point of the shoulder straight down to the level of the underarm.', 'Armhole and sleeve', 14, 45],
  ['upper_sleeve', 'Upper sleeve', `All the way round the sleeve at the underarm. ${ROUND}`, 'Armhole and sleeve', 20, 80],
  ['cuff', 'Sleeve opening', `All the way round the end of the sleeve. ${ROUND}`, 'Armhole and sleeve', 13, 80],
  ['neck_width', 'Neckline width', 'Straight across, between the two highest points of the shoulders.', 'Neckline', 12, 40],
  ['neck_depth', 'Front neckline depth', 'From the highest point of the shoulder straight down to the lowest point of the front neckline.', 'Neckline', 3, 30],
  ['back_neck_depth', 'Back neckline depth', 'The same at the back.', 'Neckline', 1, 25]];
/** Strap tops have cups and straps instead of sleeves and a neckline. */
export const STRAPS = [...['chest', 'length', 'hem', 'waist', 'waist_height', 'hip', 'hip_height'].map(k => GARMENT.find(m => m[0] === k)).map(m => m[0] === 'length' ? ['length', 'Length', 'From the top of the strap, where it lies on the shoulder, straight down to the hem.', '', 35, 130] : m[0] === 'chest' ? ['chest', 'Chest', `All the way round at the top of the side seam, not stretched. ${ROUND}`, '', 50, 200] : [m[0], m[1], m[2].replace('highest point of the shoulder', 'top of the strap'), ...m.slice(3)]),
  ['underbust_depth', 'Shoulder to cup seam', 'From the top of the strap straight down to the lowest point of the seam under the cup.', 'Cups and straps', 18, 40],
  ['strap_length', 'Strap length', 'From the cup over the shoulder to the back, with the strap at its longest.', 'Cups and straps', 25, 70]];
/** A sample size made wider or narrower to a given chest; heights stay. */
export const scaled = (shape, chest) => Object.fromEntries(Object.entries(shape ?? {}).map(([k, v]) => [k, chest && ['chest', 'waist', 'hip', 'hem', 'upper_sleeve', 'shoulder_width'].includes(k) ? v * chest / shape.chest : v]));
export const itemsFor = sleeve => sleeve === 'straps' ? STRAPS : GARMENT;
const HINT = { chest: 110, length: 66, shoulder_width: 45, sleeve_length: 22 }, TIGHT = { chest: 88, length: 64, shoulder_width: 33, sleeve_length: 24 };
/** What the pattern will use: given sizes in cm, and typical ones for the rest. */
export function complete(given, stretch, long) {
  const g = { ...(stretch ? TIGHT : HINT), ...(long && { sleeve_length: 60 }), ...Object.fromEntries(Object.entries(given || {}).filter(([, v]) => v > 0)) }, c = g.chest, put = (k, v) => g[k] ??= v;
  put('hem', c); put('armhole_depth', stretch ? 15 + .094 * c : 15.2 + .07 * c); put('upper_sleeve', stretch ? 7.7 + .297 * c : 15.4 + .188 * c); put('neck_width', Math.min(stretch ? 9.4 + .127 * c : 16.5 + .0725 * c, .62 * g.shoulder_width)); put('neck_depth', stretch ? 7 : 10); put('back_neck_depth', Math.min(3, g.neck_depth));
  const f = Math.min(1, Math.max(0, (g.sleeve_length - 38) / 20)), short = g.upper_sleeve * (stretch ? .92 : 1); put('cuff', short + f * (Math.min(short, 9 + .09 * c) - short)); if (g.waist) put('waist_height', 43); if (g.hip) put('hip_height', (g.waist_height ?? 43) + 20); return g;
}
let n = 0;
/** g: measurements in cm. marks: true draws the measuring lines; highlight one with .focusMark(key). */
export function garmentDrawing({ g: given = {}, colour = '#e9efec', sleeve = 'short', stretch = false, print = null, printUrl = null, marks = false, label = 'Garment', back = false } = {}) {
  if (sleeve === 'straps') return strapDrawing({ given, colour, marks, label, print, printUrl, back });
  const G = complete(given, stretch, sleeve === 'long'), c = G.chest / 4, m = G.hem / 4, L = Math.max(G.length, G.armhole_depth + 6), sh = G.shoulder_width / 2, nk = Math.min(G.neck_width / 2, sh - 1), fd = G.neck_depth, bd = G.back_neck_depth, nd = back ? bd : fd, A = G.armhole_depth, drop = .235 * (sh - nk), SL = G.sleeve_length;
  const ang = (SL > 38 ? 62 : 40) * Math.PI / 180, dx = Math.cos(ang), dy = Math.sin(ang), P = (x, y) => `${x.toFixed(2)} ${y.toFixed(2)}`, U = [c, A], C2 = [sh + dx * SL, drop + dy * SL], C1 = [C2[0] - dy * G.cuff / 2, C2[1] + dx * G.cuff / 2];      // underarm, outer cuff, inner cuff
  // the side seam: a smooth line through chest, waist, hips and hem
  const rows = [[c, A], ...['waist', 'hip'].filter(k => G[k] && G[k + '_height'] > A && G[k + '_height'] < L).map(k => [G[k] / 4, G[k + '_height']]), [m, L]].sort((a, b) => a[1] - b[1]), k = rows.length, sec = rows.slice(1).map((r, i) => (r[0] - rows[i][0]) / (r[1] - rows[i][1])), slope = rows.map((_, i) => i === 0 ? sec[0] : i === k - 1 ? sec[k - 2] : sec[i - 1] * sec[i] <= 0 ? 0 : 2 * sec[i - 1] * sec[i] / (sec[i - 1] + sec[i]));
  const side = f => rows.slice(1).map((r, i) => { const a = rows[i], d = (r[1] - a[1]) / 3; return `C${P(f * (a[0] + slope[i] * d), a[1] + d)} ${P(f * (r[0] - slope[i + 1] * d), r[1] - d)} ${P(f * r[0], r[1])}`; }).join(' '), up = [...rows].reverse(), sup = [...slope].reverse();
  const sideUp = up.slice(1).map((r, i) => { const a = up[i], d = (a[1] - r[1]) / 3; return `C${P(-(a[0] - sup[i] * d), a[1] - d)} ${P(-(r[0] + sup[i + 1] * d), r[1] + d)} ${P(-r[0], r[1])}`; }).join(' ');
  const neck = `M${P(-nk, 0)} C${P(-nk, nd * .55)} ${P(-nk * .62, nd)} ${P(0, nd)} C${P(nk * .62, nd)} ${P(nk, nd * .55)} ${P(nk, 0)}`;
  const d = `${neck} L${P(sh, drop)} L${P(...C2)} L${P(...C1)} L${P(...U)} ${side(1)} L${P(-m, L)} ${sideUp} L${P(-C1[0], C1[1])} L${P(-C2[0], C2[1])} L${P(-sh, drop)} Z`;
  const wide = Math.max(m, c, C2[0], ...rows.map(r => r[0])) + (marks ? 9 : 4), bottom = Math.max(L, C1[1]), id = 'g' + ++n, dark = parseInt(colour.slice(1, 3), 16) * .3 + parseInt(colour.slice(3, 5), 16) * .59 + parseInt(colour.slice(5, 7), 16) * .11 < 70, line = dark ? '#ffffff55' : '#00000038';
  const svg = s('svg', { viewBox: `${-wide} -6 ${2 * wide} ${bottom + (marks ? 16 : 10)}`, role: 'img', 'aria-label': label, class: 'garment' }, s('defs', {}, s('clipPath', { id }, s('path', { d }))));
  if (!back) svg.append(s('path', { d: `${neck} C${P(nk, bd * .55)} ${P(nk * .62, bd)} ${P(0, bd)} C${P(-nk * .62, bd)} ${P(-nk, bd * .55)} ${P(-nk, 0)} Z`, fill: colour, opacity: .55 }));
  svg.append(s('path', { d, fill: colour, stroke: dark ? '#0004' : '#0003', 'stroke-width': .35, 'stroke-linejoin': 'round' }));
  if (print && printUrl && (print.side === 'back') === back) svg.append(s('image', { href: printUrl, x: print.x_cm - print.width_cm / 2, y: nd + print.top_cm, width: print.width_cm, height: 60, preserveAspectRatio: 'xMidYMin meet', 'clip-path': `url(#${id})` }));
  const seam = (x, y, x2, y2) => s('path', { d: `M${P(x, y)} L${P(x2, y2)}`, stroke: line, 'stroke-width': .3, fill: 'none' });
  for (const f of [1, -1]) svg.append(s('path', { d: `M${P(f * sh, drop)} C${P(f * (sh - 2), drop + .55 * (A - drop))} ${P(f * (Math.min(sh, c) - 1), A)} ${P(f * c, A)}`, stroke: line, 'stroke-width': .3, fill: 'none' }), seam(f * (C1[0] - dx * 1.6), C1[1] - dy * 1.6, f * (C2[0] - dx * 1.6), C2[1] - dy * 1.6));
  svg.append(seam(-m + .3, L - 1.8, m - .3, L - 1.8));
  if (marks) {
    const at = y => { const i = Math.max(1, rows.findIndex(r => r[1] >= y)), a = rows[i - 1], b = rows[i] ?? rows.at(-1); return a[0] + (b[0] - a[0]) * Math.min(1, Math.max(0, (y - a[1]) / (b[1] - a[1] || 1))); };
    const wh = Math.min(G.waist_height ?? 43, L - 4), hh = Math.min(G.hip_height ?? 63, L - 2), px = -dy, py = dx, t = G.upper_sleeve / 2, q = [U[0], U[1]], out = 1.6;
    const M = { chest: [[-c, A + 1.5], [c, A + 1.5]], length: [[-nk, 0], [-nk, L]], shoulder_width: [[-sh, drop - .5], [sh, drop - .5]], sleeve_length: [[sh + dy * out, drop - dx * out], [C2[0] + dy * out, C2[1] - dx * out]], hem: [[-m, L + 3.5], [m, L + 3.5]], waist: [[-at(wh), wh], [at(wh), wh]], waist_height: [[nk + 1, 0], [nk + 1, wh]], hip: [[-at(hh), hh], [at(hh), hh]], hip_height: [[nk + 4, .8], [nk + 4, hh]],
      armhole_depth: [[nk, 0], [nk, A]], upper_sleeve: [q, [q[0] - px * t, q[1] - py * t]], cuff: [C1, C2], neck_width: [[-nk, -2], [nk, -2]], neck_depth: [[0, 0], [0, fd]], back_neck_depth: [[0, 0], [0, bd]] };
    const frac = { chest: .72, length: .6, shoulder_width: .8, waist: .3, hip: .7, waist_height: .75, hip_height: .85, armhole_depth: .6 };
    svg.focusMark = k => { svg.querySelectorAll('.mark').forEach(e => e.remove()); GARMENT.forEach(([key, , , group], i) => {
      if (group && key !== k) return; const [a, b] = M[key], w = Math.atan2(b[1] - a[1], b[0] - a[0]), z = [-Math.sin(w) * 1.3, Math.cos(w) * 1.3], f = frac[key] ?? .5, o = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], r = bottom > 90 ? 3.2 : 2.6;
      const e = s('g', { class: 'mark' + (key === k ? ' on' : ''), 'data-k': key }, s('path', { d: `M${P(...a)} L${P(...b)} M${P(a[0] - z[0], a[1] - z[1])} L${P(a[0] + z[0], a[1] + z[1])} M${P(b[0] - z[0], b[1] - z[1])} L${P(b[0] + z[0], b[1] + z[1])}` }), s('circle', { cx: o[0], cy: o[1], r }), Object.assign(s('text', { x: o[0], y: o[1] + r * .42, 'text-anchor': 'middle', 'font-size': r * 1.25 }), { textContent: String.fromCharCode(65 + i) })); svg.append(e); });
      const on = svg.querySelector('.mark.on'); if (on) svg.append(on); };
    svg.focusMark(null);
  }
  return svg;
}
/** The same for a strap top: shape rules of phase0/vfp/strappy.py. */
function strapDrawing({ given, colour, marks, label, print, printUrl, back }) {
  const G = { chest: 73, length: 52, ...Object.fromEntries(Object.entries(given || {}).filter(([, v]) => v > 0)) }; G.hem ??= G.chest; G.underbust_depth ??= 26.2 * Math.sqrt(G.chest / 73); const k = G.underbust_depth / 26.2; G.strap_length ??= 42 * k; if (G.waist) G.waist_height ??= Math.max(31 * k, G.underbust_depth + 3.5); if (G.hip) G.hip_height ??= (G.waist_height ?? 31) + 23;
  const c = G.chest / 4, m = G.hem / 4, x = .118 * G.chest, t = 13.5 * k, v = 20.5 * k, A = 19.5 * k, S = 23.2 * k, L = Math.max(G.length, G.underbust_depth + 6), P = (a, b) => `${a.toFixed(2)} ${b.toFixed(2)}`, id = 'g' + ++n;
  const rows = [[c, A], ...['waist', 'hip'].filter(q => G[q] && G[q + '_height'] > A && G[q + '_height'] < L).map(q => [G[q] / 4, G[q + '_height']]), [m, L]].sort((a, b) => a[1] - b[1]), at = y => { const i = Math.max(1, rows.findIndex(r => r[1] >= y)), a = rows[i - 1], b = rows[i] ?? rows.at(-1); return a[0] + (b[0] - a[0]) * Math.min(1, Math.max(0, (y - a[1]) / (b[1] - a[1] || 1))); };
  const edge = (f, rs) => rs.slice(1).map((r, i) => { const a = rs[i], d = (r[1] - a[1]) / 2; return `C${P(f * a[0], a[1] + d)} ${P(f * r[0], r[1] - d)} ${P(f * r[0], r[1])}`; }).join(' '), low = `${edge(1, rows)} L${P(-m, L)} ${edge(-1, [...rows].reverse())}`, sx = at(S), u = (8 * G.underbust_depth - v - 1.2 - S) / 6;
  const topL = `C${P(-(c - 4.5), A - .4)} ${P(-(x + 2.2), t + 3.8 * k)} ${P(-(x + 1.2), t)} L${P(-x, t)} C${P(-(x - 3), t + 1.2 * k)} ${P(-3.6, v - 4.2 * k)} ${P(0, v)}`, topR = `C${P(3.6, v - 4.2 * k)} ${P(x - 3, t + 1.2 * k)} ${P(x, t)} L${P(x + 1.2, t)} C${P(x + 2.2, t + 3.8 * k)} ${P(c - 4.5, A - .4)} ${P(c, A)}`;
  const behind = `M${P(-c, A)} C${P(-c * .7, A + .8)} ${P(-c * .3, A + 1.4)} ${P(0, A + 1.4)} C${P(c * .3, A + 1.4)} ${P(c * .7, A + .8)} ${P(c, A)}`, d = back ? `${behind} ${low} Z` : `M${P(-c, A)} ${topL} ${topR} ${low} Z`;
  const dark = parseInt(colour.slice(1, 3), 16) * .3 + parseInt(colour.slice(3, 5), 16) * .59 + parseInt(colour.slice(5, 7), 16) * .11 < 70, line = dark ? '#ffffff66' : '#00000055', wide = Math.max(m, ...rows.map(r => r[0])) + (marks ? 9 : 4), seam = q => s('path', { d: q, stroke: line, 'stroke-width': .35, fill: 'none' });
  const svg = s('svg', { viewBox: `${-wide} -4 ${2 * wide} ${L + (marks ? 12 : 8)}`, role: 'img', 'aria-label': label, class: 'garment' }, s('defs', {}, s('clipPath', { id }, s('path', { d }))));
  for (const f of [1, -1]) svg.append(s('path', { d: `M${P(f * (x + .6), back ? A + 1 : t + .2)} L${P(f * (x + .3), 0)}`, stroke: '#0003', 'stroke-width': 1.5 }), s('path', { d: `M${P(f * (x + .6), back ? A + 1 : t + .2)} L${P(f * (x + .3), 0)}`, stroke: colour, 'stroke-width': 1.1 }));
  if (!back) svg.append(s('path', { d: `${behind} L${P(0, v + 1)} Z`, fill: colour, opacity: .55 }));
  svg.append(s('path', { d, fill: colour, stroke: dark ? '#0004' : '#0003', 'stroke-width': .35, 'stroke-linejoin': 'round' }));
  if (print && printUrl && (print.side === 'back') === back) svg.append(s('image', { href: printUrl, x: print.x_cm - print.width_cm / 2, y: (back ? A + 1.4 : v + 1.2) + print.top_cm, width: print.width_cm, height: 60, preserveAspectRatio: 'xMidYMin meet', 'clip-path': `url(#${id})` }));
  if (!back) for (const f of [1, -1]) svg.append(seam(`M${P(0, v + 1.2)} C${P(f * .22 * sx, u)} ${P(f * .7 * sx, u)} ${P(f * sx, S)}`), seam(`M${P(f * x, t)} L${P(f * (x + .4), G.underbust_depth - .2)}`));
  svg.append(seam(`M${P(-m + .3, L - 1.5)} L${P(m - .3, L - 1.5)}`));
  if (marks) {
    const wh = Math.min(G.waist_height ?? 31, L - 4), hh = Math.min(G.hip_height ?? 54, L - 2), M = { chest: [[-c, A], [c, A]], length: [[-x - 3, 0], [-x - 3, L]], hem: [[-m, L + 3], [m, L + 3]], waist: [[-at(wh), wh], [at(wh), wh]], waist_height: [[3, 0], [3, wh]], hip: [[-at(hh), hh], [at(hh), hh]], hip_height: [[0, 0], [0, hh]], underbust_depth: [[x + 3, 0], [x + 3, G.underbust_depth]], strap_length: [[x + 2, t], [x + 2, -2]] };
    svg.focusMark = key => { svg.querySelectorAll('.mark').forEach(e => e.remove()); STRAPS.forEach(([q, , , group], i) => {
      if (group && q !== key) return; const [a, b] = M[q], w = Math.atan2(b[1] - a[1], b[0] - a[0]), z = [-Math.sin(w) * 1.3, Math.cos(w) * 1.3], f = q === 'chest' ? .8 : q === 'length' ? .7 : .5, o = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], r = 2.2;
      svg.append(s('g', { class: 'mark' + (q === key ? ' on' : ''), 'data-k': q }, s('path', { d: `M${P(...a)} L${P(...b)} M${P(a[0] - z[0], a[1] - z[1])} L${P(a[0] + z[0], a[1] + z[1])} M${P(b[0] - z[0], b[1] - z[1])} L${P(b[0] + z[0], b[1] + z[1])}` }), s('circle', { cx: o[0], cy: o[1], r }), Object.assign(s('text', { x: o[0], y: o[1] + r * .42, 'text-anchor': 'middle', 'font-size': r * 1.25 }), { textContent: String.fromCharCode(65 + i) }))); });
      const on = svg.querySelector('.mark.on'); if (on) svg.append(on); };
    svg.focusMark(null);
  }
  return svg;
}
