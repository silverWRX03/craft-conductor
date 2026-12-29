// lang.js: is there still English in what a page says in another language? The program's own catalogs (wt-rel0315, read only) and a list of English words.
const d = require('./d.js'), UI = 'E:/craft-conductor/wt-rel0315/src/craft_conductor/webui', LOC = { es: 'es-ES', de: 'de-DE', zh: 'zh-CN' };
const words = (l) => JSON.parse(d.fs.readFileSync(`${UI}/i18n/${l}.json`, 'utf8')), W = Object.fromEntries(Object.keys(LOC).map((l) => [l, words(l)]));
const EN = /\b(the|and|is|are|of|this|that|with|your|you|from|which|has|have|isn't|can't|it's|be|by|server|servers|backup|only|not|to|for|it|already|used|port|files|file|changed|settings|lists|worlds|deleted|failed|own|more|there)\b/gi, SAME = { es: /\bserver\b/gi, de: /\b(server|servers|port|backup)\b/gi, zh: /\b(server)\b/gi };
// what is still English in a text: a line that is a key of the catalog and has another translation, or two or more English words (names of servers and mods taken out before)
const english = (lang, text, names = []) => text.split(/\n| \/ | \| /).map((x) => x.trim()).filter(Boolean).filter((l) => { if (W[lang][l] && W[lang][l] !== l) return true; let x = l; for (const n of names) x = x.split(n).join(' '); x = x.replace(/`[^`]*`|\S*[\\/]\S*|\S+\.(jar|toml|zip|json)\b/g, ' ').replace(SAME[lang], ' '); return new Set((x.match(EN) || []).map((y) => y.toLowerCase())).size >= 2; });
// (the check itself must be able to fail)
if (!english('es', '• Mod config files changed: config/a.properties').length || english('es', '• Archivos de configuración de mods cambiados: config/a.properties').length) throw new Error("the check for English doesn't work (lists)");
if (!english('es', 'The port is already used by another server here').length || english('es', 'El puerto ya lo usa otro servidor').length || !english('de', 'Stop the server first: it is on').length || english('de', 'Der Server ist schon an').length) throw new Error("the check for English doesn't work");
const T = (page, s) => page.evaluate((x) => t(x), s);
module.exports = { LOC, W, english, T };
