"use strict";
// Languages for craft-conductor's pages (the control panel and the friend's setup page). Each language is
// a file i18n/<code>.json mapping English text to its translation; text without one stays in
// English. The language is the one picked in craft-conductor settings (kept in this browser), or else the
// browser's own. Arabic is written right to left.
const LANGS = {
  en: "English", es: "Español", pt: "Português", fr: "Français", de: "Deutsch", hi: "हिन्दी",
  zh: "中文（简体）", vi: "Tiếng Việt", ar: "العربية", ko: "한국어",
};
const RTL = new Set(["ar"]);
const LANG_KEY = "craft-conductor-lang";
let I18N = {};

// The full catalogs are machine-translated. Keep human-reviewed corrections here so they are easy to
// audit and are not lost if the base catalogs are regenerated. Only wording whose meaning or naturalness
// was checked is overridden here; product names, commands and placeholders stay unchanged.
const REVIEWED_I18N = {
  de: {
    "A strong one: see below.": "Ein sicheres Passwort – siehe unten.",
    "Allow them on the Players page.": "Erlaube ihnen den Zugriff über die Seite „Spieler“.",
    "Ancient city": "Antike Stadt",
    "Can friends outside your home connect?": "Können sich Freunde von außerhalb deines Zuhauses verbinden?",
    "Check for Craft Conductor updates": "Nach Updates für Craft Conductor suchen",
    "Checking for a new Craft Conductor version…": "Suche nach einer neuen Version von Craft Conductor…",
    "Craft Conductor settings": "Einstellungen von Craft Conductor",
    "Fell behind": "Zurückgefallen",
    "Kept up": "Mitgehalten",
    "Open its control panel": "Bedienoberfläche öffnen",
    "Opening Craft Conductor's control panel…": "Die Bedienoberfläche von Craft Conductor wird geöffnet…",
    "Test it": "Testlauf",
    "Test again": "Erneut testen",
    "Test the update": "Update testen",
    "Ran for": "Laufzeit",
  },
  es: {
    "A strong one: see below.": "Una contraseña segura: consulta abajo.",
    "Allow them on the Players page.": "Autorízalos en la página Jugadores.",
    "Before a new Minecraft goes in by itself, try it on a copy of the server first": "Antes de instalar automáticamente una nueva versión de Minecraft, pruébala primero en una copia del servidor",
    "Button presses": "Pulsaciones de botones",
    "Configured (craft-conductor.toml)": "Configurado (craft-conductor.toml)",
    "Installed": "Instalado",
    "Kept up": "Siguió el ritmo",
    "Newest release (recommended)": "Versión estable más reciente (recomendada)",
    "Newest version your mods support (recommended)": "La versión más reciente que admiten tus mods (recomendada)",
    "Test it": "Probar",
    "Test again": "Volver a probar",
    "Test the update": "Probar la actualización",
    "Releases, betas and alphas (least stable)": "Estables, betas y alfas (estas últimas son las menos estables)",
  },
  pt: {
    "A strong one: see below.": "Uma senha forte: veja abaixo.",
    "Allow them on the Players page.": "Permita a entrada deles na página Jogadores.",
    "Before a new Minecraft goes in by itself, try it on a copy of the server first": "Antes de uma nova versão do Minecraft ser instalada automaticamente, teste-a primeiro em uma cópia do servidor",
    "Configured (craft-conductor.toml)": "Configurado (craft-conductor.toml)",
    "Couldn't reach the server": "Não foi possível conectar ao servidor",
    "Craft Conductor is in beta: expect some rough edges, and keep backups.": "O Craft Conductor está em beta: espere algumas imperfeições e mantenha backups.",
    "Open its control panel": "Abrir o painel de controle",
    "Test it": "Testar",
    "Test again": "Testar novamente",
    "Test the update": "Testar a atualização",
    "Releases, betas and alphas (least stable)": "Estáveis, betas e alfas (as menos estáveis)",
  },
  fr: {
    "(nobody is usually on)": "(il n’y a généralement personne)",
    "-1 turns the watchdog off.": "-1 désactive le watchdog.",
    "Allow them on the Players page.": "Autorisez-les sur la page Joueurs.",
    "Before a new Minecraft goes in by itself, try it on a copy of the server first": "Avant d’installer automatiquement une nouvelle version de Minecraft, essayez-la d’abord sur une copie du serveur",
    "Configured (craft-conductor.toml)": "Configuré (craft-conductor.toml)",
    "Craft Conductor can live on your phone's home screen like an app, and tell you when something needs you, even when it's closed.": "Craft Conductor peut s’installer sur l’écran d’accueil de votre téléphone comme une application et vous prévenir quand il a besoin de vous, même lorsqu’il est fermé.",
    "Installed": "Installé",
    "Kept up": "A suivi le rythme",
    "Letting friends join": "Autoriser les amis à rejoindre",
    "Test it": "Tester",
    "Test again": "Tester à nouveau",
    "Test the update": "Tester la mise à jour",
    "Releases, betas and alphas (least stable)": "Stables, bêtas et alphas (les moins stables)",
  },
  hi: {
    "Allow them on the Players page.": "खिलाड़ी पेज पर उन्हें अनुमति दें।",
    "Every day at…": "हर दिन … बजे",
    "Every week on…": "हर हफ़्ते … को",
    "Kept up": "रफ़्तार बनाए रखी",
    "Test the update": "अपडेट आज़माएँ",
  },
  zh: {
    "Allow them on the Players page.": "在“玩家”页面允许他们加入。",
    "Button presses": "按钮操作",
    "Test it": "试运行",
    "Test again": "再次试运行",
    "Test the update": "试运行更新",
  },
  vi: {
    "Allow them on the Players page.": "Cho phép họ ở trang Người chơi.",
    "Any version": "Bất kỳ phiên bản nào",
    "Before a new Minecraft goes in by itself, try it on a copy of the server first": "Trước khi tự động cài phiên bản Minecraft mới, hãy thử trước trên một bản sao của máy chủ",
    "Kept up": "Theo kịp",
  },
  ar: {
    "A Fabric fork that also runs most Fabric mods.": "نسخة متفرعة من Fabric تشغّل أيضًا معظم تعديلات Fabric.",
    "A modpack": "حزمة تعديلات",
    "Allow them on the Players page.": "اسمح لهم من صفحة اللاعبين.",
    "Also show mods with only alpha/beta builds (less stable)": "إظهار التعديلات التي لها إصدارات ألفا/بيتا فقط أيضًا (أقل استقرارًا)",
    "Downloading Minecraft and the mods…": "جارٍ تنزيل Minecraft والتعديلات…",
    "A backup is the whole server: the world, the mods and all the settings. One is made before every update. What goes in: Backup settings, below.": "النسخة الاحتياطية هي الخادم كله: العالم والتعديلات وكل الإعدادات. تُنشأ واحدة قبل كل تحديث. ما تحتويه: إعدادات النسخ الاحتياطي، أدناه.",
    "Fabric with Terralith (almost 100 new biomes, vanilla blocks) and the performance mods. Friends join with plain Minecraft.": "Fabric مع Terralith (نحو 100 منطقة حيوية جديدة بكتل عادية) وتعديلات الأداء. ينضم الأصدقاء بـ Minecraft العادي.",
    "Fabric with performance mods (Lithium, FerriteCore, Krypton): less lag, same game. Friends join with plain Minecraft.": "Fabric مع تعديلات الأداء (Lithium وFerriteCore وKrypton): تأخر أقل، اللعبة نفسها. ينضم الأصدقاء بـ Minecraft العادي.",
    "From Craft Conductor's shared list of mod conflicts. If the server starts fine, you can ignore this.": "من قائمة Craft Conductor المشتركة لتعارضات التعديلات. إذا بدأ الخادم بشكل طبيعي فيمكنك تجاهل هذا.",
    "From mods:": "من التعديلات:",
    "Hardcore: one life, locked to hard": "الوضع المتشدد: حياة واحدة، مقفل على الصعب",
    "Installed": "تم التثبيت",
    "It takes a minute or two, longer with many mods or a big map. Nothing is installed for the server until you create it.": "يستغرق دقيقة أو اثنتين، وأطول مع كثرة التعديلات أو خريطة كبيرة. لا يُثبَّت شيء للخادم حتى تنشئه.",
    "Newest version your mods support (recommended)": "أحدث إصدار تدعمه تعديلاتك (مستحسن)",
    "No mods configured.": "لا توجد تعديلات مُعدّة.",
    "No mods yet: the map shows plain Minecraft.": "لا توجد تعديلات بعد: الخريطة تعرض Minecraft العادي.",
    "Not recommended: fix the problem first (update or remove the mod named).": "غير موصى به: أصلح المشكلة أولًا (حدّث التعديل المذكور أو أزله).",
    "Only the newest version (waits until every mod supports it)": "أحدث إصدار فقط (ينتظر حتى تدعمه كل التعديلات)",
    "Pick a server type, Minecraft version and mods": "اختر نوع الخادم وإصدار Minecraft والتعديلات",
    "Plain Minecraft with no mods.": "Minecraft عادي بدون تعديلات.",
    "Remove modpack": "إزالة حزمة التعديلات",
  },
  ko: {
    "A crash, a friend asking to join, an update held back: even when the app is closed.": "서버 충돌, 친구의 참가 요청, 보류된 업데이트: 앱이 닫혀 있어도.",
    "Allow them on the Players page.": "플레이어 페이지에서 이들을 허용하세요.",
    "Before …": "… 전에",
    "Closing this tab doesn't stop Craft Conductor.": "이 탭을 닫아도 Craft Conductor는 멈추지 않습니다.",
    "Discord server(s)": "Discord 서버",
    "From x": "x부터",
    "Get a notification when a server crashes, a friend asks to join, an update is held back or it lags.": "서버가 비정상 종료되거나, 친구가 참가를 요청하거나, 업데이트가 보류되거나, 렉이 발생하면 알림을 받으세요.",
    "Guided setup": "설정 안내",
    "Kept up": "정상 유지",
    "Pick a seed (empty for a random one) and press Preview map. Craft Conductor makes the world with the server's mods and draws it from above.": "시드를 고르고(비우면 무작위) 지도 미리보기를 누르세요. Craft Conductor가 서버의 모드로 월드를 만들고 위에서 본 모습을 그립니다.",
    "Test it": "시험 실행",
    "Test again": "다시 시험 실행",
    "Test the update": "업데이트 시험 실행",
    "Saved. Close and reopen Craft Conductor to switch to HTTPS.": "저장되었습니다. HTTPS로 전환하려면 Craft Conductor를 닫았다가 다시 여세요.",
  },
};

function savedLanguage() { try { return localStorage.getItem(LANG_KEY) || ""; } catch (_) { return ""; } }
function pickLanguage() {
  const saved = savedLanguage();
  if (LANGS[saved]) return saved;
  for (const l of navigator.languages || [navigator.language || "en"]) {
    const base = String(l).toLowerCase().split("-")[0];
    if (LANGS[base]) return base;
  }
  return "en";
}
const LANG = pickLanguage();

// The translation of a piece of text (itself when there's none).
function t(text) {
  if (typeof text !== "string") return text;
  const hit = I18N[text];
  if (hit) return hit;
  const trimmed = text.trim();  // (text written with spaces around it, to sit next to other text)
  if (trimmed !== text && I18N[trimmed]) return text.replace(trimmed, () => I18N[trimmed]);
  const filled = tFilled(trimmed);
  return filled === null ? text : trimmed !== text ? text.replace(trimmed, () => filled) : filled;
}

// The mod sites' words for their categories (Modrinth, CurseForge and Hangar send them in English). Only these are
// translated: CurseForge's other categories are names of mods, and "Create" is also a button's word here.
const CATEGORY_WORDS = new Set([
  "Adventure", "Cursed", "Decoration", "Economy", "Equipment", "Food",
  "Game mechanics", "Library", "Magic", "Management", "Minigame", "Mobs",
  "Optimization", "Social", "Storage", "Technology", "Transportation", "Utility",
  "Worldgen", "Challenging", "Combat", "Kitchen sink", "Lightweight", "Multiplayer",
  "Quests", "Modded", "Realistic", "Simplistic", "Themed", "Tweaks",
  "Vanilla like", "Cartoon", "Fantasy", "Semi realistic", "API and Library", "Addons",
  "Adventure and RPG", "Armor, Tools, and Weapons", "Automation", "Biomes", "Bug Fixes", "Cosmetic",
  "CreativeMode", "Dimensions", "Education", "Energy", "Energy, Fluid, and Item Transport", "Farming",
  "Genetics", "Horror", "Map and Information", "Miscellaneous", "Ores and Resources", "Player Transport",
  "Processing", "Redstone", "Server Utility", "Structures", "Twitch Integration", "Utility & QoL",
  "World Gen", "Combat / PvP", "Expert", "Exploration", "Extra Large", "Hardcore",
  "Map Based", "Mini Game", "Sci-Fi", "Small / Light", "Tech", "Admin tools",
  "Chat", "Dev tools", "Games", "Protection", "Role playing", "World management",
  "Misc", "Performance", "Gameplay",
]);
// A category as the pages show it. A project's own come as "game-mechanics", the list's as "Game mechanics".
function categoryText(name) {
  const words = /^[a-z][a-z0-9_-]*$/.test(name) ? name.replace(/[_-]/g, " ").replace(/^./, (x) => x.toUpperCase()) : name;
  return CATEGORY_WORDS.has(words) ? t(words) : words;
}

// A translated message with its blanks filled in by the page: tf("Delete {name}?", { name }). The values are put
// in as they are (a server called "A Minecraft server" keeps its name), and the text h() gets is already translated (#502).
function tf(text, values) {
  return t(text).replace(/\{(\w+)\}/g, (all, n) => (n in values ? String(values[n]) : all));
}
// tf() for a sentence with an element in it ("Your own Java at <code>path</code>"): the translated text in pieces,
// each blank holding its value as it is (an element, or text that isn't translated again), to put into h() (#535).
function tfNodes(text, values) {
  return t(text).split(/\{(\w+)\}/).map((x, i) => {
    const v = i % 2 ? (x in values ? values[x] : `{${x}}`) : x;
    return v === null || v === undefined || v === "" ? null : typeof v === "object" ? v : document.createTextNode(String(v));
  });
}
// A translated word put in the middle of a sentence ("Where should Craft Conductor keep backups?"): lowercase, except
// in German, which keeps its nouns capitalized.
function midSentence(text) {
  return LANG === "de" ? text : text.toLowerCase();
}

// Text with its blanks filled in ("Sharing on port 8766.", a server's "Server is up (Minecraft 26.1)") is
// translated by the entry with the blanks ("Sharing on port {port}."), the values put in the translation (#491, #492).
// Blanks that hold a name (a server's, a player's, a mod's, a file's): filled in as it is, never translated (#551).
// ({name} isn't one: it's also a starting point's words, "Starting point: New lands to explore.")
const I18N_NAME_BLANKS = new Set(["server", "player", "players", "mod", "mods", "file", "folder", "path", "backup", "world", "pack", "map"]);
// Which versions of a mod another one needs, the ways modcheck.py says it (wanted): beside a mod's name only this tells
// where the name ends ("needs Cloth Config older than 1.0"); {ranges} is one or more ("2.0 or later or older than 1.0").
const I18N_RANGE = String.raw`(?:any version|any \S+ version|exactly \S+|(?:older|newer) than \S+|\S+ only|\S+ or older|` +
  String.raw`\S+ or later(?:, older than \S+)?|\S+ or a later \S+ version|[<>=~^[(]\S*(?: [<>=~^]\S*)*)`;
const I18N_RANGES = { range: `(${I18N_RANGE})`, ranges: "(R(?: or R)*)".replace(/R/g, () => I18N_RANGE) };
const I18N_ONE_RANGE = new RegExp(`^${I18N_RANGE}$`);
// The settings of a server whose values are the app's own words ("Difficulty: the modpack sets Hard."). Any other's is as it
// is, but for On and Off: a server called "Hard" keeps its name (#832).
const I18N_WORD_SETTINGS = new Set(["Difficulty", "Game mode", "World type"]);
let I18N_PATTERNS = null;  // (first letters of the words before the first blank -> [regex, names, translation])
const I18N_FILLED = new Map();
const I18N_HEAD = 4;
const I18N_SURE = 19;  // (how many letters beside its blanks: " stopped the server" has as many)
const I18N_LOG_LINE = /^(?:\[|at |Caused by|[\w.$]+(?:Error|Exception)\b)/;  // (a game's log, or a Java error in it)
function tPatterns() {
  I18N_PATTERNS = new Map();
  for (const [en, tr] of Object.entries(I18N)) {
    const parts = en.split(/\{(\w+)\}/);
    const names = parts.filter((_, i) => i % 2), ranges = names.some((n) => I18N_RANGES[n]);
    if (parts.length < 3 || !(ranges || /[A-Za-z]{3}/.test(parts.filter((_, i) => !(i % 2)).join("")))) continue;  // (never a blank alone)
    const regex = (blank) => new RegExp("^" + parts.map((x, i) => i % 2 ? blank(x) : x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("") + "$", "s");
    // A blank at each end with a word or two between ("{protocols} port {port}") would take in any sentence with
    // " port " in it, and leave the sentence's English around the word it translated (#534): its blanks hold values.
    const words = parts.filter((_, i) => !(i % 2)).join(" ").split(/\s+/).filter((w) => /\p{L}/u.test(w)).length;
    const loose = parts[0] === "" && parts[parts.length - 1] === "" && words <= 2;
    // Likewise a few words with a blank anywhere: "added {x}" isn't "added Balm to the players' mods too (they run on both
    // sides)", nor "{x} folder" "moved backups to each server folder" (#836). What comes after a colon can be any sentence.
    const open = words > 4 ? [] : names.map((_, i) => i).filter((i) => !/: $/.test(parts[2 * i]));
    const head = parts[0].slice(0, I18N_HEAD);
    if (!I18N_PATTERNS.has(head)) I18N_PATTERNS.set(head, []);
    const add = (re) => I18N_PATTERNS.get(head).push([re, names, tr, loose, en.replace(/\{\w+\}/g, "").length, open]);
    if (ranges) add(regex((n) => I18N_RANGES[n] || "(.+?)"));
    // ("older than {version}" says a range: only a version in it, not "1.0 or 2.0 or later", nor a sentence around it)
    if (I18N_ONE_RANGE.test(en.replace(/\{\w+\}/g, "1"))) add(regex(() => "(\\S+)"));
    else if (!ranges || !loose) add(regex(() => "(.+?)"));  // (also a range that's said another way)
  }
  // The entry that says the most first: "Updated the pack to {name}" would take in "Updated the pack to X: its
  // files (used from the server's next start)" and leave its English in the blank (#542).
  for (const list of I18N_PATTERNS.values()) list.sort((a, b) => b[4] - a[4]);
}
// What a blank of a loose entry may hold: a number, a name or an id ("25565", "TCP", "fabric-api"), a list of them
// ("TCP and UDP", "Fabric API, Chunky"), or words that have their own translation; not English words ("Public IP
// lookups and the", "forwarding").
function isValue(v) {
  const s = v.trim();
  return s.split(/\s+/).every((w) => /^(?:and|or|&|[^\p{Ll}]\S*|\S*[-_.:/\\\d]\S*)$/u.test(w)) || t(s) !== s;
}
// Whether a blank of a short entry holds a piece of a sentence ("Balm to the players' mods too"), not a name.
function isSentence(v) {
  return (v.match(/(?<![^\s("'])\p{Ll}[\p{Ll}'’]*(?=[,.;:!?)"']*(?:\s|$))/gu) || []).length >= 4 && t(v.trim()) === v.trim();
}
function tFilled(text, later = false) {
  if (LANG === "en" || !text || !/[A-Za-z]/.test(text)) return null;
  const memo = (later ? "\u0000" : "") + text;
  if (I18N_FILLED.has(memo)) return I18N_FILLED.get(memo);
  if (!I18N_PATTERNS) tPatterns();
  let out = null;
  // Messages put together from parts ("Removed Balm." and a note of two sentences): the first sentences that have
  // a translation, and the rest that has one too (#500). Otherwise a blank could take in the next sentence.
  const sentences = text.includes("\n") ? [] : text.split(/(?<=[.!?])\s+(?=\p{Lu})/u);
  for (let i = 1; i < sentences.length && sentences.length <= 6 && out === null; i++) {
    const first = sentences.slice(0, i).join(" "), rest = sentences.slice(i).join(" "), done = t(first);
    if (done === first) continue;
    const more = t(rest);
    if (more !== rest) out = done + " " + more;
  }
  const nl = text.indexOf("\n");
  if (nl > 0) {  // (a message with lines after it, like a crash's log lines or an update's changes: line by line, #497)
    const first = text.slice(0, nl), done = t(first);
    if (done !== first) out = done + text.slice(nl).split("\n").map((x) => {
      const y = x.trim(), z = y && (I18N[y] || tFilled(y, true));
      return z ? x.replace(y, () => z) : x;
    }).join("\n");
  }
  const heads = new Set([text.slice(0, I18N_HEAD), ...[...Array(I18N_HEAD).keys()].map((n) => text.slice(0, n))]);
  // (a message's later lines can be log lines: by an entry that starts with a blank only when nothing else fits and the
  // entry says enough to be sure, "{mod} is still installed, though…", not "{who} joined.", #760)
  if (later) heads.delete("");
  if (later && !I18N_LOG_LINE.test(text)) heads.add("");
  // (a line about a setting is that, whatever the setting's name begins with: "Kick {name}" took in "Kick idle players
  // after (minutes): the modpack has its own.", #832)
  const label = (/^(\p{Lu}[^:\n]*): /u.exec(text) || [])[1], setting = label && Object.hasOwn(I18N, label)
    && (I18N_PATTERNS.get("") || []).find(([re, names]) => names[0] === "setting" && (re.exec(text) || [])[1] === label);
  for (const head of out !== null ? [] : setting ? [null] : heads) {
    for (const [re, names, tr, loose, says, open] of setting ? [setting] : I18N_PATTERNS.get(head) || []) {
      if (later && head === "" && says < I18N_SURE) break;  // (the entries that say the most come first)
      const m = re.exec(text);
      if (!m || (loose ? !m.slice(1).every(isValue) : !setting && open.some((i) => isSentence(m[i + 1])))) continue;
      // A blank holding the app's own words ("exit code 1", "your Downloads folder", "(none)") is translated too;
      // one word alone isn't: it's more likely a name (a mod called Create). Nor is a blank for a name: a server
      // called "A Minecraft server" keeps its name in a message (#551). A setting's name is the app's own word, one
      // word too ("Difficulty: the modpack sets hard.", #760); as it's written in a file ("port") it stays.
      const ours = (n, v) => (I18N_NAME_BLANKS.has(n) ? false : n === "setting" ? /^\p{Lu}/u.test(v)
        : setting && (n === "now" || n === "chosen") ? I18N_WORD_SETTINGS.has(label) || /^(?:On|Off)$/.test(v) : /\s|^\(.+\)$/.test(v));
      const values = Object.fromEntries(names.map((n, i) => [n, ours(n, m[i + 1].trim()) ? t(m[i + 1]) : m[i + 1]]));
      out = tr.replace(/\{(\w+)\}/g, (all, n) => (n in values ? values[n] : all));
      break;
    }
    if (out !== null) break;
  }
  if (I18N_FILLED.size > 5000) I18N_FILLED.clear();
  I18N_FILLED.set(memo, out);
  return out;
}

// Translate what's already on the page (text and the attributes people read).
function translateTree(root) {
  if (LANG === "en") return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  const kept = (el) => el && el.closest('[translate="no"]');  // (names, as they are: #509)
  for (const n of nodes) if (!kept(n.parentElement)) n.nodeValue = t(n.nodeValue);
  root.querySelectorAll("[placeholder],[title],[aria-label]").forEach((el) => {
    if (kept(el)) return;
    for (const a of ["placeholder", "title", "aria-label"]) {
      const v = el.getAttribute(a);
      if (v) el.setAttribute(a, t(v));
    }
  });
}

// Something the page needs before it's drawn: asked for again when the request gets lost, and beside it when it isn't answered in
// a while (it may only be slow, or never get an answer), two at once at most. Whichever answers first; an error once all are lost.
// `ask(cache, answered)`: a promise of the answer. `answered()` says that it's coming in, which may take its time; `cache` is for
// fetch(): the browser lets a second request for an address wait for the first, to answer it from its cache, unless it's told not to.
function askAgain(ask, { tries = 2, pause = 1000 } = {}) {
  return new Promise((done, fail) => {
    let asked = 0, open = 0, over = false, timer = null;
    const next = () => {
      if (over || asked === tries || open === 2) return;
      open++;
      timer = setTimeout(next, 7000);
      ask(asked++ ? "no-store" : "default", () => clearTimeout(timer)).then((x) => { over = true; done(x); }, (e) => {
        clearTimeout(timer);
        if (--open || asked < tries) timer = setTimeout(next, pause);
        else fail(e);
      });
    };
    next();
  });
}
async function getAgain(url) {
  const stop = new AbortController();
  try {
    return await askAgain(async (cache, answered) => {
      const r = await fetch(url, { credentials: "same-origin", cache, signal: stop.signal });
      answered();
      return { ok: r.ok, data: await r.json() };
    }, { tries: 5 });  // (a gap of a few seconds: #811)
  } finally { stop.abort(); }  // (the other one, still under way)
}

// The page waits for its words a few seconds at most. When they come later, what's drawn by then is translated.
async function loadLanguage(base = "") {
  document.documentElement.lang = LANG;
  document.documentElement.dir = RTL.has(LANG) ? "rtl" : "ltr";
  if (LANG === "en") return;
  const use = (words) => {
    I18N = words;
    Object.assign(I18N, REVIEWED_I18N[LANG] || {});
    I18N_PATTERNS = null; I18N_FILLED.clear();
    translateTree(document.body);
  };
  const words = getAgain(`${base}i18n/${LANG}.json`).then((r) => use(r.ok ? r.data : I18N), () => use(I18N));  // (without: English)
  await Promise.race([words, new Promise((then) => setTimeout(then, 4000))]);
}

function setLanguage(code) {
  try { if (code) localStorage.setItem(LANG_KEY, code); else localStorage.removeItem(LANG_KEY); } catch (_) { /* private mode */ }
  location.reload();
}
