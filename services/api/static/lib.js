// Small helpers shared by all pages. All text goes through textContent, so shop data can never become HTML.
export const h = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [n, v] of Object.entries(attrs)) n.startsWith('on') ? e[n] = v : v === true ? e.setAttribute(n, '') : v !== false && v != null && e.setAttribute(n, v);
  e.append(...kids.flat(9).filter(x => x != null && x !== false)); return e;
};
export const say = (text, good) => {
  const t = document.getElementById('toast'); t.textContent = text; t.className = good ? 'good' : ''; clearTimeout(say.t); say.t = setTimeout(() => t.textContent = '', good ? 3500 : 7000);
};
const NAMES = { stature: 'height', upper_arm_circumference: 'upper arm', shoulder_width: 'shoulder width' };
export const nice = k => NAMES[k] ?? k.replace('_circumference', '').replaceAll('_', ' ');
let version, old = false;
/** True once the server has newer page files than this tab is running. */
export const outdated = () => old;
export async function api(method, path, body, file) {
  const o = { method, headers: {} };
  if (file) { o.body = new FormData(); o.body.append('file', file); } else if (body) { o.body = JSON.stringify(body); o.headers['Content-Type'] = 'application/json'; }
  let r; try { r = await fetch('/v1' + path, o); } catch { throw Object.assign(Error('No connection to the server. Check that it is running and try again.'), { status: 0 }); }
  const v = r.headers.get('X-Site-Version'); if (v) { version ??= v; old = v !== version; }
  if (r.status === 204) return null; const j = await r.json().catch(() => ({})); if (r.ok) return j;
  const d = j.detail, line = x => { const k = String(x.loc.at(-1)); return (['body', 'body_cm', 'garment_cm'].includes(k) ? '' : nice(k) + ': ') + x.msg.replace('Value error, ', ''); };
  throw Object.assign(Error(Array.isArray(d) ? d.map(line).join('. ') : d?.message || d || 'Something went wrong. Please try again.'), { status: r.status });
}
export const formData = f => Object.fromEntries(new FormData(f));
export const money = p => new Intl.NumberFormat(undefined, { style: 'currency', currency: p.currency }).format(p.price_cents / 100);
export const field = (label, attrs, hint) => h('label', { class: 'field' }, h('span', {}, label), h('input', attrs), hint && h('small', {}, hint));
export const select = (label, name, options, value, attrs = {}) => h('label', { class: 'field' }, h('span', {}, label), h('select', { name, ...attrs }, options.map(([v, l]) => h('option', { value: v, selected: v === value }, l))));
export const pick = (accept, fn) => { const i = h('input', { type: 'file', accept }); i.onchange = () => i.files[0] && fn(i.files[0]); i.click(); };
export function dialog(title, content, wide) {      // closes with Esc, the cross, or close()
  const d = h('dialog', { class: wide ? 'wide' : '', 'aria-label': title }, h('div', { class: 'dhead' }, h('h2', {}, title), h('button', { type: 'button', class: 'icon', 'aria-label': 'Close', onclick: () => d.close() }, '✕')), content);
  d.onclose = () => { d.remove(); d.onend?.(); }; document.body.append(d); d.showModal(); return d;
}
export const confirmBox = (title, text, action) => new Promise(ok => {
  let yes = false; const d = dialog(title, h('div', { class: 'stack' }, h('p', {}, text), h('div', { class: 'row end' }, h('button', { onclick: () => d.close() }, 'Cancel'), h('button', { class: 'danger', id: 'confirm', onclick: () => { yes = true; d.close(); } }, action)))); d.onend = () => ok(yes);
});
