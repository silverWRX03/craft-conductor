"use strict";
// The control panel: the folder browser, where files are kept. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------ folder browser
// A folder on the computer Craft Conductor runs on. A page can't give the server a real path, so
// the server lists the folders in each folder (never the files in them, never links: folders.py),
// and a box takes a typed path. The owner's only. `actions`: the buttons at the bottom, each
// { label, primary, pick(path) }; the browser closes when `pick` is done, unless it gives false.
function openFolderBrowser({ title, intro = "", start = "", actions, newFolder = false }) {
  const old = document.getElementById("folder-browser");
  if (old) old.remove();
  const box = h("input", { type: "text", class: "grow", spellcheck: "false", "aria-label": "Folder",
    placeholder: "Type a folder's full path, or open one below" });
  const list = delegate(h("div", { class: "folder-list" }), { open: (b) => show(b.dataset.path) });
  const note = h("div", { class: "small bad-text", role: "alert" });
  let shown = null;  // the folder listed (its real path); null on "This computer"
  const buttons = actions.map((a) => h("button", { type: "button", class: "btn" + (a.primary ? " primary" : ""), disabled: true,
    onclick: () => choose(a) }, a.label));
  // New folder… (choosing where files are kept): made in the folder listed, then opened.
  const make = newFolder ? h("button", { type: "button", class: "btn", disabled: true, onclick: async () => {
    const name = await askText("Name of the new folder", { ok: "Make it", maxLength: 100 });
    if (!name || !shown) return;
    ready(false);  // (Use this folder waits for the new folder)
    try {
      list.replaceChildren();
      const mine = ++asked;
      const r = await api("/api/hub/folders/new", { method: "POST", body: { parent: shown, name } });
      if (mine === asked) showListing(r);
    }
    catch (e) { if (!(e instanceof Unauthorized)) note.textContent = t(e.message); show(shown); }
  } }, "New folder…") : null;
  // (`nearest`: opening on a folder that isn't made yet shows the nearest one there, #145)
  // (only the last folder asked for is shown: the first listing, still on its way, mustn't replace one opened since)
  let asked = 0;
  // (while a folder is being opened, the buttons that act on a folder wait for it: New folder… pressed
  // meanwhile made the new folder in the one listed before, #451)
  const ready = (yes) => {
    buttons.forEach((b) => { b.disabled = !yes; });
    if (make) make.disabled = !yes;
  };
  const show = async (path, nearest = false) => {
    note.textContent = "";
    const mine = ++asked;
    const typed = box.value;
    ready(false);
    let r;
    try {
      r = await api(path ? `/api/hub/folders?path=${encodeURIComponent(path)}${nearest ? "&nearest=1" : ""}` : "/api/hub/folders");
    } catch (e) {
      if (mine === asked) {
        if (!(e instanceof Unauthorized)) note.textContent = t(e.message);
        ready(!!shown);  // (still on the folder listed before)
      }
      return false;
    }
    if (mine !== asked) return false;
    showListing(r, box.value !== typed);  // (a path typed meanwhile stays in the box, to be opened)
    return true;
  };
  // Browse…: the computer's own folder picker (File Explorer's on Windows), opened on the screen of the computer
  // Craft Conductor runs on: offered only in a browser there (#229). What comes back is opened like a typed path.
  const browse = h("button", { type: "button", class: "btn hidden", onclick: async () => {
    note.textContent = "";
    browse.disabled = true;
    try {
      const r = await api("/api/hub/folders/pick", { method: "POST", body: { start: shown || box.value.trim(), title } });
      if (r.path) await show(r.path);
    } catch (e) { if (!(e instanceof Unauthorized)) note.textContent = t(e.message); }
    finally { browse.disabled = false; }
  } }, "Browse…");
  const showListing = (r, keepTyped = false) => {
    browse.classList.toggle("hidden", !(r.picker && hubInfo && hubInfo.local));
    shown = r.path;
    if (!keepTyped) {
      // (someone in the empty box, about to type, when the folder comes: what they type replaces it
      // rather than going on after it, #451)
      const about = document.activeElement === box && !box.value;
      box.value = r.path || "";
      if (about) box.select();
    }
    ready(!!r.path);
    fill(list,
      r.path ? h("button", { type: "button", class: "folder-row", "data-act": "open", "data-path": r.parent || "" }, r.parent ? "⬆ Up" : "⬆ This computer") : null,
      r.folders.map((f) => h("button", { type: "button", class: "folder-row", "data-act": "open", "data-path": f.path, translate: "no" },
        h("span", { "aria-hidden": "true" }, "📁 "), r.path ? f.name : t(f.name))),  // (the first list: Home, Desktop, this computer…)
      r.folders.length ? null : h("p", { class: "muted small" }, r.path ? "There are no folders in here." : "No folders to show."),
      r.more ? h("p", { class: "muted small" }, "Only the first 1,000 folders are shown: type the path of the one you want.") : null);
  };
  const onKey = (e) => {  // (a question on top, like New folder…'s name, answers Escape itself)
    if (!backdrop.isConnected) { document.removeEventListener("keydown", onKey, true); return; }
    if (e.key === "Escape" && !document.querySelector(".toast-dialog")) { e.preventDefault(); e.stopPropagation(); close(); }
  };
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const choose = async (a) => {
    const typed = box.value.trim();
    if (typed && typed !== shown && !(await show(typed))) return;  // (a path typed but not opened yet)
    if (shown && (await a.pick(shown)) !== false) close();
  };
  box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); show(box.value.trim()); } });
  const backdrop = h("div", { class: "modal-backdrop", id: "folder-browser", role: "dialog", "aria-modal": "true", "aria-labelledby": "folder-browser-title" },
    h("div", { class: "modal folder-browser" },
      h("h2", { id: "folder-browser-title" }, title),
      intro ? h("p", { class: "small" }, intro) : null,
      h("div", { class: "row" }, box, h("button", { type: "button", class: "btn", onclick: () => show(box.value.trim()) }, "Open"), browse, make),
      note, list,
      h("p", { class: "muted small" }, "These are the folders on the computer Craft Conductor runs on."),
      h("div", { class: "row mt" }, buttons, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  show(start, true).then(() => box.focus());
}

// ------------------------------------------------------------------ where files are kept
// Servers, backups and exports each have a folder (locations.py): chosen once after the first
// sign-in (offerLocations), and changed in Craft Conductor settings → Folders, which moves what's there.
const PLACES = [
  ["servers", "Servers", "Worlds, mods and settings: one folder per server."],
  ["backups", "Backups", "One folder per server, with its backups."],
  ["exports", "Exports", "Servers packed to move to another computer."],
];
// (the buttons that open each folder: whole labels, the word order differs between languages)
const FOLDER_BUTTON = { servers: "Servers folder", backups: "Backups folder", exports: "Exports folder" };
const placeName = (kind) => (PLACES.find((p) => p[0] === kind) || [kind, kind])[1];
const placeWord = (kind) => midSentence(t(placeName(kind)));  // (in a sentence: "Where should Craft Conductor keep backups?")
// Where a place is, shown in a row: `places` as GET /api/hub/locations says them.
const placeText = (places, kind) => kind === "backups" && !places.backups ? t("In each server's own folder") : places[kind];
// Change… for one place: the folder browser, where a new folder can be made too.
function choosePlace(kind, places, pick) {
  const parent = (p) => p && p.replace(/[\\/][^\\/]+[\\/]?$/, "");
  openFolderBrowser({ title: tf("Where should Craft Conductor keep {place}?", { place: placeWord(kind) }), newFolder: true,
    start: (kind === "backups" && !places.backups ? parent(places.servers) : places[kind]) || "",
    intro: "Open the folder, or make a new one with New folder…, then press Use this folder. It must be new or empty if there's something to move into it.",
    actions: [{ label: "Use this folder", primary: true, pick }] });
}
// Choosing places (`wanted`: kind -> folder, "" for backups in each server's folder): what it would
// do is asked first, then it's saved and what's there moved, with `onMove(status)` as it goes.
// ("Alpha is busy (backup)": the job by its name on the page)
const busyServer = (said) => t(said.replace(/(?<= is busy \().+(?=\)$)/, (job) => jobName(job)));
async function changePlaces(wanted, onMove) {
  let plan;
  try { plan = await api("/api/hub/locations", { method: "POST", body: wanted }); } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true, 12000);
    return null;
  }
  if (plan.busy.length) { toast(tf("Stop these first: {x}. Then try again.", { x: plan.busy.map(busyServer).join("; ") }), true, 12000); return null; }
  const moves = plan.changes.filter((x) => x.count);
  if (moves.length || plan.warnings.length) {
    const lines = moves.map((x) => `${t(placeName(x.kind))}: ` + tf(x.count === 1 ? "{n} folder ({size}), from {from} to {to}." : "{n} folders ({size}), from {from} to {to}.",
      { n: x.count, size: fmtBytes(x.size), from: x.from || t("each server's own folder"), to: x.to || t("each server's own folder") }));
    if (!(await ask([moves.length ? t("Move what's there now?") : t("Use this folder?"), ...lines, ...plan.warnings, ...plan.keeps,
      ...(moves.length ? [t("Each file is copied and checked before the old one is deleted. The servers concerned can't start until it's done.")] : [])].join("\n\n"),
      { ok: moves.length ? "Move" : "Use it anyway" }))) return null;
  }
  let r;
  try { r = await api("/api/hub/locations", { method: "POST", body: { ...wanted, go: true } }); } catch (e) {
    if (!(e instanceof Unauthorized)) toast(e.message, true, 12000);
    return null;
  }
  let move = r.move;
  while (move && move.running) {
    if (onMove) onMove(move);
    await new Promise((done) => setTimeout(done, 1000));
    const now = await api("/api/hub/locations").catch(() => null);
    move = now ? now.move : move;
    if (now) r.locations = now;
  }
  if (move && move.ok === false) { toast(tf("The files weren't moved: {message} Everything is where it was.", { message: t(move.message) }), true, 15000); return null; }
  toast(move && move.left && move.left.length ? t("Moved. Some old files were in use: they're still in their old place.") : t("Saved."));
  return r.locations;
}
const moveLine = (move) => h("div", { class: "notice mt-s", role: "status" }, h("span", { class: "spinner" }), " ",
  tf("Moving the {place}… {n}%", { place: placeWord(move.kind), n: Math.round((move.progress || 0) * 100) }));
// The three places, each with Change… (`onPick(kind, path)`), and for backups, back to each server's folder.
function placeRows(places, onPick, { fixed = false } = {}) {
  return h("div", { class: "place-rows" }, PLACES.map(([kind, label, what]) => h("div", { class: "place-row" },
    h("div", { class: "grow" }, h("strong", {}, label), h("div", {}, h("code", {}, placeText(places, kind))), h("div", { class: "muted small" }, what)),
    fixed ? null : h("div", { class: "row" },
      kind === "backups" && places.backups ? h("button", { type: "button", class: "btn ghost small", onclick: () => onPick(kind, "") }, "Keep them in each server's folder") : null,
      h("button", { type: "button", class: "btn small", onclick: () => choosePlace(kind, places, (path) => onPick(kind, path)) }, "Change…")))));
}
// The first time (after choosing your password): where files go. An install that already has
// servers shows where they are; changing one moves them, asked first.
let locationsOffered = false;
async function offerLocations(hb) {
  const l = hb.locations;
  if (!l || l.chosen || !l.choosable || hb.single || !isOwner() || locationsOffered || $("#locations")) return;
  if ($("#security") || $("#notice") || (hb.auth && hb.auth.default && !promptDismissed())) return;  // (the password first)
  locationsOffered = true;
  const r = await api("/api/hub/locations").catch(() => null);
  if (!r) { locationsOffered = false; return; }
  const draft = { servers: r.servers, backups: r.backups || "", exports: r.exports };
  const box = h("div", { class: "modal" });
  const render = (moving = null, error = "") => fill(box,
    h("h2", { id: "locations-title" }, "Where should Craft Conductor keep your files?"),
    h("p", {}, "Servers, their backups and exports can each go in a folder of your choice. These are where Craft Conductor keeps them unless you change them."),
    placeRows({ ...draft, backups: draft.backups || null }, (kind, path) => { draft[kind] = path; render(); }, { fixed: !!moving }),
    h("p", { class: "muted small" }, "You can change these later in Craft Conductor settings → Folders: Craft Conductor moves what's there for you."),
    error ? h("p", { class: "error" }, error) : null,
    moving ? moveLine(moving) : h("div", { class: "row mt" }, h("button", { type: "button", class: "btn primary", onclick: save }, "Use these folders")));
  const save = async () => {
    const done = await changePlaces(draft, (m) => render(m));
    if (!done) { render(); return; }
    $("#locations").remove();
    refreshStatus();
  };
  render();
  document.body.append(h("div", { class: "modal-backdrop", id: "locations", role: "dialog", "aria-modal": "true", "aria-labelledby": "locations-title" }, box));
  const first = box.querySelector("button.primary");
  if (first) first.focus();
}
// Craft Conductor settings → Folders: where files are kept, each with Change… (it moves what's there).
function locationsCard() {
  const box = h("div", { class: "mb" });
  let places = null, moving = null;
  const render = () => fill(box, places ? card("Where files are kept",
    places.why_not ? h("p", { class: "small" }, places.why_not)
      : h("p", { class: "muted small" }, "Moving a folder copies and verifies files first. Stop affected servers before changing."),
    placeRows(places, async (kind, path) => {
      const done = await changePlaces({ [kind]: path }, (m) => { moving = m; render(); });
      moving = null;
      if (done) places = done;
      render();
    }, { fixed: !!places.why_not || !!moving }),
    moving ? moveLine(moving) : null,
    hubInfo && hubInfo.local && !places.single ? h("div", { class: "row mt-s" },
      ["servers", "exports", ...(places.backups ? ["backups"] : [])].map((what) => h("button", { type: "button", class: "btn ghost small",
        onclick: () => api("/api/hub/open", { method: "POST", body: { what } }).catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); }) },
      ccLabel("📂", "folder", FOLDER_BUTTON[what])))) : null) : null);
  api("/api/hub/locations").then((r) => {
    places = r;
    render();
    // A move cut off last time and put back: said once in this browser, not at every visit (#141). (A move
    // that failed from this page was said when it failed.)
    if (r.move && r.move.recovered && r.move.message && !moveSaid(r.move)) toast(r.move.message, true, 15000);
  }).catch(() => {});
  return box;
}
const MOVE_SAID_KEY = "craft-conductor-move-said";
function moveSaid(move) {
  try {
    if (localStorage.getItem(MOVE_SAID_KEY) === String(move.started)) return true;
    localStorage.setItem(MOVE_SAID_KEY, String(move.started));
  } catch (_) { /* private mode: said at each visit */ }
  return false;
}
// Craft Conductor settings → Folders → Cloud backups (cloud.py): one cloud for every server's backups,
// connected here once; each server turns it on in its Backup settings. Signing in works from any device:
// the link is the service's own page, and on another device the address the browser ends on is pasted back.
// A thin bar filled to pct (set through CSSOM: the CSP blocks style attributes).
function pctBar(pct, cls = "bar") {
  const fillEl = h("div", { class: "bar-fill" });
  fillEl.style.width = `${Math.max(0, Math.min(100, Math.round(pct)))}%`;
  return h("div", { class: cls, "aria-hidden": "true" }, fillEl);
}
const CLOUD_ICONS = { drive: "drive", dropbox: "dropbox", onedrive: "onedrive", s3: "bucket" };
// A cloud's sign-in opens in a tab this page's script opens, not by following the link: Chrome lets the page the
// sign-in ends on (Craft Conductor's) close its own tab only then, once the service's pages have been in it (#561).
// "noopener": no way back to this page from there. Ctrl, Shift or the middle button: as a link.
function openSignInTab(e) {
  if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  window.open(e.currentTarget.href, "_blank", "noopener,noreferrer");
}

function cloudCard() {
  const box = h("div", { class: "mb" });
  let info = null, pick = "drive", s3Form = false, then = null, error = "", timer = null, shown = false, pastedText = "";
  const s3 = { provider: "Cloudflare", endpoint: "", region: "", bucket: "", key_id: "" };
  // Your own Google client: Google limits sign-ins through rclone's shared one for everyone at once (#473).
  const own = { id: "", secret: "", open: false };
  const busy = () => info && ((info.download && info.download.state === "downloading") || (info.signin && info.signin.state === "waiting"));
  const show = (r) => {
    info = r;
    if (info.download && info.download.state === "error") { error = tf("rclone wasn't downloaded: {error}", { error: t(info.download.error) }); then = null; }
    if (then && info.installed) { const next = then; then = null; next(); }
    // (cancelled with something to say: its time ran out, #565; with nothing: Cancel was pressed)
    const ended = info.signin && (info.signin.state === "failed" || (info.signin.state === "cancelled" && info.signin.error));
    if (ended && !info.connected) error = info.signin.error || "The sign-in didn't work.";
    if (info.connected) s3Form = false;
    render();
    clearTimeout(timer);
    if (box.isConnected) shown = true;
    // (asked again every 2 seconds only while it's downloading rclone or waiting for a sign-in, and the page is open)
    if (busy() && (box.isConnected || !shown)) timer = setTimeout(load, 2000);
  };
  const failed = (e) => { if (!(e instanceof Unauthorized)) { error = e.message; render(); } };
  const load = () => api("/api/hub/cloud").then(show).catch(failed);
  const post = (path, body = {}) => { error = ""; return api(path, { method: "POST", body }).then(show).catch(failed); };
  // rclone is downloaded (checked) the first time a cloud is connected; then what was asked goes on.
  const withTool = (next) => {
    error = "";
    if (info.installed) return next();
    then = next;
    return post("/api/hub/cloud/download");
  };
  // (lang and back: the page the browser ends on says it in this page's language, with a button back here, #530)
  const signIn = (service) => withTool(() => post("/api/hub/cloud/signin", { service, lang: LANG, back: location.origin,
    ...(service === "drive" && own.id.trim() ? { client_id: own.id.trim(), client_secret: own.secret.trim() } : {}) }));
  const ownClient = () => {
    const id = h("input", { class: "mono", value: own.id, autocomplete: "off", spellcheck: "false", placeholder: "…apps.googleusercontent.com", "data-fkey": "cloud-client-id" });
    id.addEventListener("input", () => { own.id = id.value; });
    const secret = h("input", { type: "password", value: own.secret, autocomplete: "new-password", "aria-label": t("Client secret") });
    secret.addEventListener("input", () => { own.secret = secret.value; });
    const box = h("details", { class: "small mt-s", open: own.open }, h("summary", {}, "Advanced: use my own Google client ID"),
      h("p", { class: "muted small" }, info.google_app === "craft-conductor"
        ? t("For when Google won't let you sign in through Craft Conductor's Google app. Make a Desktop app client in Google Cloud: see the user manual.")
        : t("For when Google limits sign-ins through rclone's shared app (\"rate_limit_exceeded\"). Make a Desktop app client in Google Cloud: see the user manual.")),
      h("div", { class: "grid cloud-s3" }, h("label", {}, "Client ID", id), h("label", {}, "Client secret", pwField(secret))));
    box.addEventListener("toggle", () => { own.open = box.open; });
    return box;
  };
  const title = (extra) => h("div", { class: "row cloud-head" }, h("h3", { class: "grow" }, "Cloud backups",
    infoTip("A copy of your backups in the cloud, safe if this computer breaks or is stolen. Connect here, then turn it on in each server's Backup settings.")), extra);
  const helper = () => {
    const d = info.download || {};
    if (d.state === "downloading") {
      const pct = d.size ? Math.round(100 * d.got / d.size) : 0;
      return h("div", { class: "cloud-helper", role: "status" }, ccSvg("download", "cc-inline-icon"),
        h("div", { class: "grow" }, h("div", {}, t("Downloading rclone… {pct}%").replace("{pct}", pct)), pctBar(pct, "bar mt-s")));
    }
    return info.installed ? null : h("div", { class: "cloud-helper" }, ccSvg("download", "cc-inline-icon"),
      h("span", {}, "First use downloads a small free helper program (rclone, about 30 MB)."));
  };
  const errorLine = () => error ? h("p", { class: "small bad-text", role: "alert" }, error) : null;
  const svcIcon = (service) => ccSvg(CLOUD_ICONS[service] || "cloud", "cc-inline-icon");
  const notConnected = () => [
    title(null),
    h("p", { class: "muted small" }, "Connect once, then turn on per server in Backup settings."),
    h("div", { class: "cloud-services", role: "group", "aria-label": t("Cloud") }, Object.entries(info.services).map(([key, label]) =>
      h("button", { type: "button", class: "cloud-service", "aria-pressed": String(pick === key),
        onclick: () => { pick = key; error = ""; render(); } }, svcIcon(key), label))),
    pick === "drive" ? ownClient() : null,
    helper(), errorLine(),
    h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn primary", disabled: !info.available || busy(),
      onclick: () => { if (pick === "s3") { s3Form = true; error = ""; render(); } else signIn(pick); } }, "Connect")),
    info.available ? null : h("p", { class: "small bad-text" }, "Cloud backups aren't available on this computer's system."),
    h("p", { class: "muted small" }, "iCloud Drive: use its synced folder in each server's Backup settings instead."),
  ];
  const signingIn = () => {
    const sg = info.signin;
    const pasted = h("input", { type: "url", class: "mono", placeholder: "http://127.0.0.1:53682/?code=…", "aria-label": t("The address the browser ended on"),
      autocomplete: "off", spellcheck: "false", value: pastedText, "data-fkey": "cloud-pasted" });
    pasted.addEventListener("input", () => { pastedText = pasted.value; });
    const finish = () => post("/api/hub/cloud/signin/finish", { url: pasted.value.trim() });
    pasted.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(); });
    const name = info.services[sg.service] || sg.service;
    return [
      title(h("span", { class: "cloud-chip" }, svcIcon(sg.service), name)),
      h("ol", { class: "cloud-steps" },
        h("li", {}, h("span", { class: "cloud-step" }, "1"), h("div", { class: "grow row" },
          sg.link ? h("a", { class: "btn primary", href: sg.link, target: "_blank", rel: "noopener noreferrer", onclick: openSignInTab }, t("Sign in to {service}").replace("{service}", name), ccSvg("ext", "cc-inline-icon cloud-ext"))
            : h("button", { type: "button", class: "btn primary", disabled: true }, "Getting the link…"),
          h("span", { class: "muted small" }, "Opens in a new tab"))),
        h("li", {}, h("span", { class: "cloud-step" }, "2"), h("div", { class: "grow" },
          h("p", { class: "small" }, "On this computer it finishes by itself. Elsewhere, the browser ends on a page that won't load: copy its address and paste it here."),
          h("div", { class: "row cloud-paste" }, pasted, h("button", { type: "button", class: "btn", onclick: finish }, "Finish"))))),
      sg.error ? h("p", { class: "small bad-text", role: "alert" }, sg.error) : errorLine(),
      sg.service === "drive" ? h("p", { class: "muted small" }, info.google_app === "craft-conductor"
        ? t("Google says \"rate_limit_exceeded\"? Too many people are signing in through Craft Conductor's Google app: try again later, or Cancel and use your own Google client ID (Advanced).")
        : t("Google says \"rate_limit_exceeded\"? Too many people are signing in through rclone's shared Google app: try again later, or Cancel and use your own Google client ID (Advanced).")) : null,
      h("div", { class: "row cloud-wait", role: "status" }, h("span", { class: "spinner" }), h("span", { class: "grow muted" }, tf("Waiting for sign-in… (up to {minutes} minutes)", { minutes: sg.minutes })),
        h("button", { type: "button", class: "btn ghost small", onclick: () => post("/api/hub/cloud/signin/cancel") }, "Cancel")),
    ];
  };
  const s3Fields = () => {
    const provider = h("select", { "aria-label": t("Storage type") }, Object.entries(info.providers).map(([key, label]) =>
      h("option", { value: key, selected: key === s3.provider }, label)));
    const field = (key, attrs = {}) => { const el = h("input", { value: s3[key], autocomplete: "off", spellcheck: "false", "data-fkey": `cloud-${key}`, ...attrs });
      el.addEventListener("input", () => { s3[key] = el.value; }); return el; };
    provider.addEventListener("change", () => { s3.provider = provider.value; });
    const secret = h("input", { type: "password", autocomplete: "new-password", "aria-label": t("Secret key") });
    const endpoint = field("endpoint", { type: "url", class: "mono", placeholder: "https://…" });
    const connect = () => withTool(() => post("/api/hub/cloud/s3", { ...s3, provider: provider.value, secret: secret.value }));
    return [
      title(h("button", { type: "button", class: "link-btn small", onclick: () => { s3Form = false; error = ""; render(); } }, "Change service")),
      h("div", { class: "grid cloud-s3" },
        h("label", {}, "Storage type", provider),
        h("label", {}, "Region (optional)", field("region", { placeholder: "auto" })),
        h("label", { class: "cloud-wide" }, "Endpoint", endpoint),
        h("label", { class: "cloud-wide" }, "Bucket", field("bucket", { class: "mono" })),
        h("label", {}, "Access key ID", field("key_id", { class: "mono" })),
        h("label", {}, "Secret key", pwField(secret))),
      helper(), errorLine(),
      h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn primary", disabled: busy(), onclick: connect }, "Connect"),
        h("button", { type: "button", class: "btn ghost", onclick: () => { s3Form = false; error = ""; render(); } }, "Cancel")),
    ];
  };
  const disconnect = async () => {
    if (await ask(t("Disconnect {cloud}? Copies already in the cloud stay there; new backups stay on this computer only.").replace("{cloud}", info.label), { ok: "Disconnect", danger: true }))
      post("/api/hub/cloud/disconnect");
  };
  const servers = () => info.servers === 1 ? t("1 server") : t("{n} servers").replace("{n}", info.servers);
  const connected = () => {
    const sp = info.space || {};
    const used = sp.used !== undefined ? sp.used : sp.total !== undefined && sp.free !== undefined ? sp.total - sp.free : null;
    const total = sp.total || (used !== null && sp.free !== undefined ? used + sp.free : 0);
    return [
      title(h("span", { class: "pill running" }, "Connected")),
      h("div", { class: "cloud-box" },
        h("div", { class: "row" }, h("strong", { class: "grow cloud-name" }, svcIcon(info.service), info.label,
          info.bucket ? h("code", {}, info.bucket) : null), h("span", { class: "muted small" }, servers())),
        h("div", { class: "grid cloud-meta" },
          h("div", {}, h("div", { class: "muted small" }, "Folder"), h("code", {}, info.folder)),
          used !== null && total ? h("div", {}, h("div", { class: "muted small" }, "Space"),
            h("div", {}, sp.free !== undefined ? t("{used} used · {free} free").replace("{used}", fmtBytes(used)).replace("{free}", fmtBytes(sp.free))
              : t("{used} used").replace("{used}", fmtBytes(used)))) : null),
        used !== null && total ? pctBar(100 * used / total) : null,
        h("p", { class: "muted small" }, info.names.length ? t("Copying from:") + " " + info.names.join(", ")
          : t("No server copies its backups here yet: turn it on in each server's Backups → Backup settings."))),
      errorLine(),
      h("div", { class: "row mt-s" },
        h("button", { type: "button", class: "btn", onclick: () => api("/api/hub/cloud/test", { method: "POST", body: {} })
          .then((r) => { error = ""; toast(t("{cloud} answered.").replace("{cloud}", r.label)); show(r); }).catch(failed) }, "Test"),
        h("button", { type: "button", class: "btn danger", onclick: disconnect }, "Disconnect"),
        h("span", { class: "muted small" }, "Copies already in the cloud stay there.")),
    ];
  };
  const paused = () => {
    const s3Cloud = info.service === "s3";
    return [
      title(h("span", { class: "pill starting" }, "Paused")),
      h("div", { class: "notice warn" },
        h("strong", {}, ccSvg("warn", "cc-inline-icon"), s3Cloud ? t("{cloud}: the keys stopped working").replace("{cloud}", info.label)
          : t("{cloud} sign-in expired").replace("{cloud}", info.label)),
        h("p", { class: "small" }, s3Cloud ? "Backups on this computer keep running. Enter the keys again to resume cloud copies."
          : "Backups on this computer keep running. Sign in again to resume cloud copies.")),
      h("p", { class: "muted small" }, t("Folder:") + " ", h("code", {}, info.folder), ` · ${servers()}`),
      helper(), errorLine(),
      h("div", { class: "row mt-s" },
        s3Cloud ? h("button", { type: "button", class: "btn primary", onclick: () => { s3Form = true; s3.bucket = info.bucket; error = ""; render(); } }, "Change keys")
          : h("button", { type: "button", class: "btn primary", disabled: busy(), onclick: () => signIn(info.service) }, "Sign in again"),
        h("button", { type: "button", class: "btn ghost", onclick: disconnect }, "Disconnect")),
    ];
  };
  // (rebuilt only when what it shows changed: the poll every 2 seconds keeps what's being typed, and the focus)
  const render = () => {
    if (!info) return;
    const waiting = info.signin && info.signin.state === "waiting";
    if (!waiting) pastedText = "";
    refill(box, JSON.stringify([info, pick, s3Form, error]), h("div", { class: "card cloud-card" }, waiting ? signingIn() : s3Form ? s3Fields()
      : info.connected ? (info.problem ? paused() : connected()) : notConnected()));
  };
  load();
  return box;
}

// Import a server…: the exports in the exports folder, each with Import; Another file… for one from elsewhere.
async function openExportsList({ pick, take }) {
  const r = await api("/api/hub/exports").catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
  if (!r) return;
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const onKey = (e) => {
    if (!backdrop.isConnected) { document.removeEventListener("keydown", onKey, true); return; }
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  };
  const backdrop = h("div", { class: "modal-backdrop", id: "exports-list", role: "dialog", "aria-modal": "true", "aria-labelledby": "exports-list-title" },
    h("div", { class: "modal" },
      h("h2", { id: "exports-list-title" }, "Import a server"),
      h("p", { class: "small" }, "Exports in ", h("code", {}, r.folder), ", or choose Another file…"),
      r.exports.length ? h("div", { class: "mod-manager-list" }, r.exports.map((x) => h("div", { class: "mod-manager-row" },
        h("div", { class: "grow" }, h("strong", { translate: "no" }, x.name),
          h("div", { class: "muted small" }, [x.server, fmtBytes(x.size), fmtTime(x.created)].filter(Boolean).join(" · "))),
        h("button", { type: "button", class: "btn small primary", onclick: () => { close(); take(x); } }, "Import"))))
        : h("p", { class: "empty" }, "There are no exports in the exports folder yet."),
      h("div", { class: "row mt" }, h("button", { type: "button", class: "btn", onclick: () => { close(); pick(); } }, "Another file…"),
        h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  const first = backdrop.querySelector("button.primary, button");
  if (first) first.focus();
}

// Mods to download by hand, found where the browser saved them (handdownload.py): in this
// computer's Downloads folder, the folders the owner said to always look in, and one chosen just
// this time. Only the owner's: they're this computer's own folders.
const handWhere = (where) => where === "Downloads" ? t("your Downloads folder") : where;
function handFoundToast(found, left) {
  if (!found.length) return;
  const where = [...new Set(found.map((x) => handWhere(x.where)))].join(", ");
  toast(t("Found {mods} in {where}.").replace("{mods}", () => found.map((x) => x.name).join(", ")).replace("{where}", () => where) + " " +
    (left ? t("{count} still to download.").replace("{count}", left) : t("All the mods to download by hand are in.")));
}
function handWrongToasts(wrong, told) {  // (`told`: what was already said, once each)
  for (const w of wrong) {
    if (told.has(`${w.filename}|${w.where}`)) continue;
    told.add(`${w.filename}|${w.where}`);
    toast(tf("{filename} in {where} isn't the file CurseForge lists (another version, or a download that went wrong): download it again from its link.",
      { filename: w.filename, where: handWhere(w.where) }), true, 12000);
  }
}
// Where Craft Conductor looks (the look's answer): Downloads, and the folders it always looks in, each with ✕.
function handPlaces(places, onChange) {
  if (!places) return null;
  const forget = async (path) => {
    const r = await api("/api/hub/manual/folders", { method: "POST", body: { remove: path } })
      .catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
    if (r) onChange(r);
  };
  return h("div", { class: "small mt-s hand-places" },
    places.downloads ? h("div", {}, t("Craft Conductor looks for them by itself in your Downloads folder"), " ", h("code", {}, places.downloads))
      : h("div", {}, "Craft Conductor can't see a Downloads folder on this computer. Press Choose the folder… to say where you saved them."),
    places.folders.length ? h("div", { class: "row mt-s" }, h("span", {}, "It always looks in:"),
      places.folders.map((p) => h("span", { class: "tag" }, h("code", {}, p),
        h("button", { type: "button", class: "btn ghost small", title: tf("Stop looking in {p}", { p }), onclick: () => forget(p) }, "✕")))) : null);
}
// On another device (a phone, say), what's downloaded is saved there: the parts about the computer's
// Downloads folder and its folders don't apply, so they're left out there (#361).
const handOnThisComputer = () => !hubInfo || !!hubInfo.local;
const handOtherDevice = (how = "press Load downloaded mods or drag the files here") => handOnThisComputer() ? null
  : h("p", { class: "small notice warn mt-s" }, t("Downloads are saved on this device, not on the computer Craft Conductor runs on: {how}.")
    .replace("{how}", t(how)));
// "Choose the folder…": the folder browser, then look there always (`always(path, places)`) or just this time (`once(path)`).
function chooseHandFolder(places, { once, always }) {
  openFolderBrowser({ title: "Where did you save the mods?", start: (places && places.downloads) || "",
    intro: "Open the folder you saved the downloaded mods in. Craft Conductor looks only for the mods it's waiting for, " +
      "by their names, and checks each one against CurseForge's checksum.",
    actions: [
      { label: "Always look here", primary: true, pick: async (path) => {
        const r = await api("/api/hub/manual/folders", { method: "POST", body: { add: path } })
          .catch((e) => { if (!(e instanceof Unauthorized)) toast(e.message, true); return null; });
        if (!r) return false;
        always(path, r);
      } },
      { label: "Just this time", pick: (path) => { once(path); } },
    ] });
}
// After a look in a folder that was just chosen: say so when none of the mods were there.
function handNoneIn(path, r) {
  if (r && !r.found.some((x) => x.where === path)) toast(tf("None of the mods Craft Conductor is waiting for are in {path}.", { path }), true);
}

// Mods whose authors don't let other apps download them (CurseForge): a panel slides in from the
// right with a link to each file's page and, at the bottom, a box to drop the downloaded files on.
// The server matches each file to its mod by CurseForge's checksum, so what it's called doesn't matter.
// For the owner, it also looks for them in Downloads while the panel is open (`manualPanelLook`).
let manualPanelLook = null;
const manualPanelPoll = () => { if (manualPanelLook) manualPanelLook(); };
function openManualDownloads({ items, intro, onArrived = null, onStop = null }) {
  const got = new Set();
  const look = isOwner() ? { places: null, clicked: new Set(), wrong: new Map(), told: new Set(), once: null, ask: false, busy: null } : null;
  const here = handOnThisComputer();  // (elsewhere it still looks, quietly: a file downloaded on the computer arrives too)
  const getItems = () => items.map((m) => ({
    key: m.filename, name: m.name, detail: look && look.wrong.has(m.filename) && !got.has(m.filename)
      ? `${m.filename} · ${t("The file there is another one (another version, or a download that went wrong): download it again from its link.")}`
      : m.filename,
    tags: [got.has(m.filename) ? "✓ received" : look && look.wrong.has(m.filename) ? "wrong file" : "waiting for the file"],
    controls: got.has(m.filename) ? null
      : h("a", { class: "btn small primary", href: m.url, target: "_blank", rel: "noopener noreferrer",
        onclick: () => { if (look) look.clicked.add(m.filename); } }, "Download ↗"),
  }));
  const left = () => items.filter((m) => !got.has(m.filename)).length;
  const note = h("div", { class: "small mt-s", role: "status" });
  const take = async (files) => {
    for (const f of files) {
      if (!/\.jar$/i.test(f.name)) { toast(tf("{name} isn't a mod (.jar) file", { name: f.name }), true); continue; }
      note.textContent = tf("Checking {name}…", { name: f.name });
      try {
        const r = await api(`/api/manual/upload?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f });
        got.add(r.filename);
        toast(tf("{name} is in", { name: r.name }));
        if (onArrived) onArrived(r);
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
    }
    note.textContent = left() ? tf("{n} still to go.", { n: left() }) : t("All the mods are in.");
    refreshModManager("manual-downloads");
    renderLook();
  };
  const picker = h("input", { type: "file", accept: ".jar", multiple: true, class: "hidden" });
  picker.addEventListener("change", () => { take([...picker.files]); picker.value = ""; });
  const drop = h("div", { class: "drop-zone", tabindex: "0", role: "button", "aria-label": "Drag mods that were downloaded here, or choose the files",
    onclick: () => picker.click(),
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); picker.click(); } } },
    h("strong", {}, "Drag mods that were downloaded here"),
    h("div", { class: "muted small" }, "Or click to choose them. Each file is checked against CurseForge's checksum, so it doesn't matter what it's called."),
    note);
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); take([...e.dataTransfer.files]); });
  // The owner's: found in Downloads (and the folders it always looks in) while the panel is open,
  // every 5 s and at once when the page is seen again (after downloading one on CurseForge's page).
  const lookBox = h("div", { class: "mb-s" });
  const renderLook = () => {
    if (!look) return;
    const waiting = left();
    const choose = () => chooseHandFolder(look.places, {
      once: (path) => { look.once = path; lookNow(true).then((r) => handNoneIn(path, r)); },
      always: (path, places) => { look.places = places; lookNow(true).then((r) => handNoneIn(path, r)); } });
    fill(lookBox, !waiting ? null : !here ? handOtherDevice("drag the files onto the box below, or tap it to choose them") : [
      look.ask || (look.places && !look.places.downloads) ? h("div", { class: "notice warn row mt-s", role: "status" },
        h("span", { class: "grow" }, look.places && !look.places.downloads ? "Where did you save the mods?" : "Not found in your Downloads folder. Where did you save it?"),
        h("button", { type: "button", class: "btn small primary", onclick: choose }, "Choose the folder…")) : null,
      handPlaces(look.places, (places) => { look.places = places; renderLook(); }),
      look.ask || (look.places && !look.places.downloads) ? null
        : h("div", { class: "row mt-s" }, h("button", { type: "button", class: "btn small", onclick: choose }, "Choose the folder…"))]);
  };
  const lookNow = (chosen = false) => {
    if (!look || !drop.isConnected) { if (manualPanelLook === lookNow) manualPanelLook = null; return Promise.resolve(null); }
    if (look.busy) return chosen ? look.busy.then(() => lookNow(true)) : look.busy;
    if (!left()) return Promise.resolve(null);
    look.busy = api("/api/manual/look", { method: "POST", body: look.once ? { folder: look.once } : {} }).then((r) => {
      for (const x of r.found) { got.add(x.filename); look.wrong.delete(x.filename); }
      for (const w of r.wrong) look.wrong.set(w.filename, w.where);
      handWrongToasts(r.wrong, look.told);
      handFoundToast(r.found, left());
      look.places = { downloads: r.downloads, folders: r.folders };
      look.ask = items.some((m) => !got.has(m.filename) && look.clicked.has(m.filename));
      if (r.found.length) {
        note.textContent = left() ? tf("{n} still to go.", { n: left() }) : t("All the mods are in.");
        if (onArrived) onArrived({ ...r.found[r.found.length - 1], left: r.left });
      }
      renderLook();
      refreshModManager("manual-downloads");
      return r;
    }).catch((e) => { if (chosen && !(e instanceof Unauthorized)) toast(e.message, true); return null; })
      .finally(() => { look.busy = null; });
    return look.busy;
  };
  openModManager({
    title: "Download these mods by hand", owner: "manual-downloads", showCounts: false, empty: "Nothing to download.",
    description: (intro || "Their authors don't let other apps download them. Download each file from CurseForge, then drag it onto the box at the bottom.") +
      (look && here ? " " + t("Craft Conductor also finds them in your Downloads folder by itself.") : ""),
    getItems,
    footer: [lookBox, drop, picker, onStop ? h("div", { class: "row mt-s" }, h("span", { class: "grow muted small" }, "Changed your mind?"),
      h("button", { type: "button", class: "btn small danger", onclick: onStop }, "Stop setting up")) : null],
  });
  // A file dropped beside the box mustn't make the browser open it instead of this page.
  const backdrop = drop.closest(".mod-manager-backdrop");
  if (backdrop) for (const type of ["dragover", "drop"]) backdrop.addEventListener(type, (e) => e.preventDefault());
  if (look) {
    manualPanelLook = lookNow;
    if (polling(manualPanelPoll)) lookNow(); else every(5000, manualPanelPoll);
  }
}
