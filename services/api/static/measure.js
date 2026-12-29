// Measurement forms with a guide beside them: choosing a field shows where to measure. bodyForm is for people, garmentForm for the sizes of a garment.
import { h, nice } from './lib.js';
import { MEASURES, bodyGuide } from './guide.js';
import { itemsFor, garmentDrawing, scaled } from './garment.js';
const IN = 2.54, unit = () => localStorage.unit === 'in' ? 'in' : 'cm', show = v => unit() === 'in' ? +(v / IN).toFixed(2) : v, toCm = v => unit() === 'in' ? +(v * IN).toFixed(1) : +v;
/** o: items ([key, name, tip, group, min, max]; group '' = needed), mark(i), values (cm), stage (element), help, more, moreHelp, open, head, before, after, submit, focus(key), change(values), send(values, form) */
function form(o) {
  const title = h('h3', {}), text = h('p', {}), boxes = {}, count = h('span'), bar = h('i'), err = h('p', { class: 'error', role: 'alert' }), go = h('button', { class: 'primary big' }, o.submit);
  const read = () => Object.fromEntries(o.items.filter(m => boxes[m[0]].value).map(m => [m[0], toCm(boxes[m[0]].value)]));
  const focus = key => { const m = o.items.find(x => x[0] === key); title.textContent = m ? m[1] : 'Choose a measurement'; text.textContent = m ? m[2] : o.help; o.focus(key); el.querySelectorAll('.m').forEach(e => e.classList.toggle('on', e.dataset.k === key)); };
  const check = ([key, name, , , a, b]) => { const i = boxes[key], v = i.value && toCm(i.value); i.setCustomValidity(v && (v < a || v > b) ? `${name} should be between ${show(a)} and ${show(b)} ${unit()}.` : ''); };
  const changed = () => { const n = Object.keys(read()).length; count.textContent = `${n} of ${o.items.length} measurements`; bar.style.width = 100 * n / o.items.length + '%'; o.change?.(read()); };
  const input = m => { const [key, name] = m, i = boxes[key] = h('input', { type: 'number', step: 'any', inputmode: 'decimal', required: !m[3], 'aria-label': `${name} in ${unit()}`, onfocus: () => focus(key), oninput: () => { check(m); changed(); } }); if (o.values?.[key]) i.value = show(o.values[key]);
    return h('label', { class: 'm', 'data-k': key }, h('b', { class: 'dot' }, o.mark(o.items.indexOf(m))), h('span', {}, name), h('span', { class: 'num' }, i, h('i', { class: 'unit' }, unit()))); };
  const group = g => h('fieldset', {}, h('legend', {}, g || 'Needed'), o.items.filter(m => m[3] === g).map(input)), groups = [...new Set(o.items.map(m => m[3]))].filter(Boolean);
  const units = h('div', { class: 'seg', role: 'group', 'aria-label': 'Unit' }, ['cm', 'in'].map(u => h('button', { type: 'button', class: unit() === u ? 'on' : '', onclick: e => {
    if (unit() === u) return; const was = read(); localStorage.unit = u; for (const m of o.items) { boxes[m[0]].value = was[m[0]] ? show(was[m[0]]) : ''; check(m); boxes[m[0]].ariaLabel = `${m[1]} in ${u}`; }
    el.querySelectorAll('.unit').forEach(x => x.textContent = u); units.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === e.target)); } }, u)));
  const el = h('form', { class: 'measure', onsubmit: async e => { e.preventDefault(); err.textContent = ''; go.disabled = true; try { await o.send(read(), el); } catch (x) { err.textContent = x.message; } finally { go.disabled = false; } } },
    h('aside', {}, h('div', { class: 'stage' }, o.stage), h('div', { class: 'tip', 'aria-live': 'polite' }, title, text)),
    h('div', { class: 'inputs' }, o.before, h('div', { class: 'row spread' }, o.head, units), group(''), h('details', { open: !!o.open || groups.some(g => o.items.some(m => m[3] === g && o.values?.[m[0]])) }, h('summary', {}, o.more, ' ', h('em', {}, 'optional')), h('p', { class: 'dim' }, o.moreHelp), groups.map(group)),
      h('div', { class: 'meter' }, count, h('span', { class: 'bar' }, bar)), o.after, err, go));
  changed(); focus(null); return el;
}
/** A person. opts: values, build, before, after, submit, onsubmit({build, body_cm, form}) */
export function bodyForm(o) {
  const figure = bodyGuide(o.build ?? 'female'), pick = h('div', { class: 'seg', role: 'radiogroup', 'aria-label': 'Body shape' }, [['female', 'Female body'], ['male', 'Male body']].map(([v, l]) => h('label', {}, h('input', { type: 'radio', name: 'build', value: v, checked: (o.build ?? 'female') === v, onchange: () => figure.build(v) }), h('span', {}, l))));
  const f = form({ ...o, items: MEASURES, mark: i => i + 1, stage: figure, head: pick, focus: k => figure.focus3d(k), help: 'Click any field and the figure shows where the tape goes. You can drag the figure to turn it.', more: 'Add more for a closer match', moreHelp: 'Every measurement you add replaces an estimate. Skip any you are unsure about: a wrong one is worse than none.',
    send: (body_cm, el) => o.onsubmit({ body_cm, build: el.elements.build.value, form: el }) }); f.stop = figure.stop; return f;
}
/** One size of a garment. opts: values, stretch, sleeve, before, submit, onsubmit({garment_cm, form}) */
export function garmentForm(o) {
  const stage = h('div', { class: 'flat' }); let drawing, at = null, g = {};
  const items = itemsFor(o.sleeve).map(m => o.needs?.includes(m[0]) ? [m[0], m[1], m[2], '', m[4], m[5]] : m), needed = new Set(items.filter(m => !m[3]).map(m => m[0]));
  const sketch = () => { const typed = Object.values(g).some(Boolean); return { ...Object.fromEntries(Object.entries(scaled(o.shape, g.chest)).filter(([k]) => !typed || needed.has(k))), ...g }; };      // starts as a typical garment of this kind; then only what the pattern will really use
  const draw = () => { drawing = garmentDrawing({ g: sketch(), sleeve: o.sleeve, stretch: o.stretch, marks: true, colour: '#ffffff', back: at === 'back_neck_depth', label: 'The garment, with the places to measure' }); drawing.focusMark(at); stage.replaceChildren(drawing); };
  return form({ ...o, items, mark: i => String.fromCharCode(65 + i), stage, open: true, head: h('span', {}, 'Measure the garment, not a person'), change: v => { g = v; draw(); }, focus: k => { at = k; draw(); }, help: 'Lay the garment flat. Click any field to see where to measure. The drawing takes the shape of your garment as you type.', more: 'Shape it exactly', moreHelp: 'Waist and hips give a dress its shape. Without them the sides run straight from chest to hem. Typical sizes are used for the rest.',
    send: (garment_cm, el) => o.onsubmit({ garment_cm, form: el }) });
}
export const measureList = (cm, measured) => h('dl', { class: 'facts' }, MEASURES.filter(m => cm[m[0]] || measured?.[m[0]]).map(m => [h('dt', {}, m[1]), h('dd', {}, cm[m[0]] ? cm[m[0]] + ' cm' : [measured[m[0]] + ' cm ', h('small', {}, 'estimated')])]));
export const missing = cm => MEASURES.filter(m => m[3] && !cm[m[0]]).map(m => nice(m[0]));
