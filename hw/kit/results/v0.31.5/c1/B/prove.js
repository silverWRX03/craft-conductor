// Whether a check can fail: its condition again with one wrong value at a time (see run.js).
const plain = (v) => v && typeof v === 'object' && [Object.prototype, null].includes(Object.getPrototypeOf(v));
// A text that the pattern matches ('' when none was found): its first choices, taken one after the other.
function sample(re) {
  const s = re.source; let i = 0;
  const cls = { r: '', d: '7', w: 'w', s: ' ', S: 'x', D: 'x', W: '-', b: '', B: '', n: '\n', t: '\t' };
  const seq = () => { let out = '', done = ''; for (; i < s.length && s[i] !== ')';) { if (s[i] === '|') { i++; done = done || out || ' '; const o = seq(); return done || o; } out += rep(atom()); } return out; };
  const atom = () => {
    const c = s[i++]; if (c === '\\') { const e = s[i++]; if (/\d/.test(e)) return ''; return e in cls ? cls[e] : e; } if (c === '.') return 'x'; if (c === '^' || c === '$') return '';
    if (c === '(') { let drop = false; if (s[i] === '?') { drop = /^\?<?!/.test(s.slice(i)); i += s[i + 1] === '<' && !/[=!]/.test(s[i + 2]) ? s.slice(i).indexOf('>') + 1 : s[i + 1] === '<' ? 3 : 2; } const x = seq(); i++; return drop ? '' : x; }
    if (c === '[') { const not = s[i] === '^'; if (not) i++; let first = '', set = ''; while (s[i] !== ']') { if (s[i] === '\\') { const e = s[++i]; const v = e in cls ? cls[e] : e; first = first || v; set += v; } else { first = first || s[i]; set += s[i]; } i++; } i++; return not ? [...'xq7 -'].find((x) => !set.includes(x)) || 'x' : first; }
    return c;
  };
  const rep = (x) => { const q = s[i]; if (q === '*' || q === '?') { i++; if (s[i] === '?') i++; return x; } if (q === '+') { i++; if (s[i] === '?') i++; return x; } const m = /^\{(\d+)(?:,\d*)?\}/.exec(s.slice(i)); if (m) { i += m[0].length; return x.repeat(Number(m[1])); } return x; };
  try { const x = seq(); return re.test(x) ? x : ''; } catch { return ''; }
}
let texts = [];  // texts that the condition's own patterns match, while it's proven
function wrong(v, deep = 0) {  // some wrong values for v
  if (typeof v === 'string') return ['zz-wrong', '', v + 'zz-wrong', ...texts.flatMap((x) => [v + '\n' + x, x])];
  if (typeof v === 'number') return [v + 1, -1, v + 1e6];
  if (typeof v === 'boolean') return [!v];
  if (v === null || v === undefined) return ['zz-wrong', 1, true];
  if (v instanceof RegExp) return [/(?!)/, /(?:)/];
  if (typeof v === 'function') return [0, 1, 2, ...texts.map((_, i) => i + 3)].map((n) => (...a) => { const r = v(...a); return r && typeof r.then === 'function' ? r : (wrong(r, deep + 1)[n] ?? 'zz-wrong'); });
  if (deep > 3) return [];
  if (Array.isArray(v)) return [[], [...v, 'zz-wrong'], ...texts.map((x) => [...v, x]), ...v.slice(0, 12).flatMap((x, i) => wrong(x, deep + 1).slice(0, 2).map((w) => v.map((y, j) => (j === i ? w : y)))), v.map((x) => wrong(x, deep + 1)[0])];
  if (plain(v)) return [{}, new Proxy({ ...v, 'zz-wrong': 'zz' }, { get: (o, k) => (k in o || typeof k !== 'string' || ['then', 'toJSON'].includes(k) ? o[k] : 'zz-wrong') }), ...Object.keys(v).slice(0, 40).flatMap((k) => wrong(v[k], deep + 1).slice(0, 4).map((w) => ({ ...v, [k]: w })))];
  return [0, 1, 2].map((n) => new Proxy(v, { get: (o, k) => { const x = o[k]; return typeof x === 'function' ? (...a) => { const r = x.apply(o, a); return r && typeof r.then === 'function' ? r : wrong(r, deep + 1)[n]; } : wrong(x, deep + 1)[n]; } }));
}
// {by: names whose wrong value makes it fail, not: names that never do}
function prove({ names, values, again, patterns = [] }) {
  const strings = (v, n) => (typeof v === 'string' ? (v.length < 300 ? [v] : []) : n && v && typeof v === 'object' && (Array.isArray(v) || plain(v)) ? Object.entries(v).slice(0, 30).flatMap(([k, x]) => [...(Array.isArray(v) ? [] : [k]), ...strings(x, n - 1)]) : []);
  texts = [...new Set([...patterns.map(sample), ...values.flatMap((v) => strings(v, 2)).slice(0, 40)])].filter(Boolean);  // (and what the other names hold)
  const by = [], not = [];
  names.forEach((name, i) => {
    const flips = wrong(values[i]).some((w) => { try { return !again(...values.map((v, j) => (j === i ? w : v))); } catch { return true; } });
    (flips ? by : not).push(name);
  });
  texts = []; return { by, not };
}
module.exports = { prove, wrong, sample };
