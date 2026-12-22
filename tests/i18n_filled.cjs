// Runs the panel's i18n.js in each language and prints what t() makes of the texts given (#491, #492).
// (or what another of its functions makes of them: categoryText, #563).
// node i18n_filled.cjs <webui folder> <json list of texts> [function]  ->  {"de": {"text": "translation", ...}, ...}
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const [webui, textsJson, fn = "t"] = process.argv.slice(2);
const texts = JSON.parse(textsJson);
const code = fs.readFileSync(path.join(webui, "i18n.js"), "utf8");
const out = {};
for (const lang of ["es", "pt", "fr", "de", "hi", "zh", "vi", "ar", "ko"]) {
  const catalog = JSON.parse(fs.readFileSync(path.join(webui, "i18n", `${lang}.json`), "utf8"));
  const ctx = vm.createContext({ navigator: { languages: [lang] }, localStorage: { getItem: () => "" }, console });
  vm.runInContext(code, ctx);
  ctx.catalog = catalog;
  vm.runInContext("I18N = Object.assign({}, catalog, REVIEWED_I18N[LANG] || {});", ctx);
  ctx.texts = texts;
  out[lang] = vm.runInContext(`Object.fromEntries(texts.map((s) => [s, ${fn}(s)]))`, ctx);
}
process.stdout.write(JSON.stringify(out));
