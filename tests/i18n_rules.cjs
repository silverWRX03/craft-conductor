// Runs the panel's i18n.js in each language and reports (see test_i18n.py):
//  loose: whole texts (every entry without a blank, and the texts given) that an entry with a blank at each end and a
//         word or two between takes apart ("{protocols} port {port}" made "puerto Public IP lookups and the…", #534);
//  nodes: tfNodes() of "{java} at {path}" with two elements, as [kind, text] pieces (#535).
// node i18n_rules.cjs <webui folder> <json list of texts>  ->  {"de": {"loose": [[text, got], ...], "nodes": [...]}, ...}
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const [webui, textsJson] = process.argv.slice(2);
const extra = JSON.parse(textsJson);
const code = fs.readFileSync(path.join(webui, "i18n.js"), "utf8");
const out = {};
for (const lang of ["es", "pt", "fr", "de", "hi", "zh", "vi", "ar", "ko"]) {
  const catalog = JSON.parse(fs.readFileSync(path.join(webui, "i18n", `${lang}.json`), "utf8"));
  const document = { createTextNode: (text) => ({ kind: "text", text }) };
  const ctx = vm.createContext({ navigator: { languages: [lang] }, localStorage: { getItem: () => "" }, console, document });
  vm.runInContext(code, ctx);
  ctx.catalog = catalog;
  ctx.texts = [...Object.keys(catalog).filter((k) => !/\{\w+\}/.test(k)), ...extra];
  out[lang] = vm.runInContext(`(() => {
    I18N = Object.assign({}, catalog, REVIEWED_I18N[LANG] || {});
    const nodes = tfNodes("{java} at {path}", { java: { kind: "strong", text: "J" }, path: { kind: "code", text: "C:/x y/java.exe" } })
      .filter(Boolean).map((n) => [n.kind, n.text]);
    // Only the loose entries, so a text's own entry doesn't hide what they'd make of it.
    const all = I18N;
    I18N = {};
    for (const [en, tr] of Object.entries(all)) {
      const parts = en.split(/\\{(\\w+)\\}/);
      if (parts.length >= 3 && parts[0] === "" && parts[parts.length - 1] === "") I18N[en] = tr;
    }
    I18N_PATTERNS = null; I18N_FILLED.clear();
    const loose = texts.map((s) => [s, t(s)]).filter(([s, got]) => got !== s);
    return { loose, nodes };
  })()`, ctx);
}
process.stdout.write(JSON.stringify(out));
