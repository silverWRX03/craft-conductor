"use strict";
// The friend's page ("mcfui"): pick launchers, add the server to them, watch progress.
const $ = (sel) => document.querySelector(sel);
// A link or picture address is a web address, one on this page, or (pictures) a data: image;
// never javascript: or the like, whatever a mod site's details say.
function safeUrl(u, image = false) {
  return /^(https?:|mailto:|[/#?.])/i.test(u.trim()) || (image && /^data:image\//i.test(u.trim()));
}

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  const keep = !!attrs && attrs.translate === "no";  // (a name, shown as it is: a mod called "Create" stays "Create")
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if ((k === "href" || k === "src") && !safeUrl(String(v), tag === "img")) continue;  // (links from mod sites: web addresses only)
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : !keep && (k === "placeholder" || k === "title" || k === "aria-label") ? t(String(v)) : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(typeof c === "string" && !keep ? t(c) : String(c)));  // (i18n.js)
  }
  return el;
}
// Replace an element's contents, leaving out the parts that aren't there (null): the DOM's own
// replaceChildren would show them as the word "null" (#164).
function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)
    .map((c) => (typeof c === "string" ? t(c) : c)));  // (text, translated as h() does: #539)
}
async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-CRAFT-CONDUCTOR": "1" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { const e = new Error(data.error || res.statusText); e.data = data; e.status = res.status; throw e; }
  return data;
}
function toast(message, bad = false) {  // (top centre, like Craft Conductor's control panel; click to dismiss)
  const el = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status", onclick: () => el.remove() },
    h("span", { class: "toast-icon", "aria-hidden": "true" }, bad ? "⚠" : "✓"), h("span", {}, message));
  $("#toasts").append(el);
  setTimeout(() => el.remove(), bad ? 12000 : 7000);
}

const LOADERS = { fabric: "Fabric", quilt: "Quilt", neoforge: "NeoForge", forge: "Forge", vanilla: "no mod loader" };
const OPEN_LABEL = { minecraft: "Open the Minecraft Launcher", prism: "Launch in Prism", modrinth: "Open the file", curseforge: "Show the file" };
let info = null;
let seen = 0;
let extras = { items: [], kinds: {} };

// ---------------------------------------------------------- your extras
// Shaders, resource packs and more mods on top of the server's own, picked from Modrinth in a
// panel that slides in (like Craft Conductor's mod browser); mods bring what they need along.
const KIND = { shader: ["Shaders", "✨", "shaders"], resourcepack: ["Resource packs", "🎨", "resource packs"], mod: ["More mods", "🧩", "mods"] };
// What the game is: "This server runs Minecraft 1.21.1 with Fabric 0.16.5 and 12 mods you need too.", in whole sentences.
function gameSentence(p) {
  const v = { version: p.minecraft, loader: (LOADERS[p.loader] || p.loader) + (p.loader_version ? " " + p.loader_version : ""), n: p.mods.length };
  if (p.loader === "vanilla") return tf(p.address ? "This server runs Minecraft {version} with no mod loader." : "This game is Minecraft {version} with no mod loader.", v);
  if (!p.mods.length) return tf(p.address ? "This server runs Minecraft {version} with {loader}." : "This game is Minecraft {version} with {loader}.", v);
  if (p.mods.length === 1) return tf(p.address ? "This server runs Minecraft {version} with {loader} and {n} mod you need too."
    : "This game is Minecraft {version} with {loader} and {n} mod you need too.", v);
  return tf(p.address ? "This server runs Minecraft {version} with {loader} and {n} mods you need too." : "This game is Minecraft {version} with {loader} and {n} mods you need too.", v);
}
function extrasCard() {
  const list = h("div", { id: "extras-list" });
  // What an extra brings along (Sodium for Iris, Iris for shaders…), listed under it.
  const broughtBy = (names, depth, shown) => (extras.deps || []).filter((d) => names.includes(d.needed_by) && !shown.has(d.name) && depth < 6)
    .flatMap((d) => { shown.add(d.name); return [h("li", { class: "dep" }, h("span", { class: "grow" }, "↳ ", h("strong", { translate: "no" }, d.name),
      h("span", { class: "tag" }, (d.needed_by === "your shaders" ? t("needed by your shaders") : tf("needed by {names}", { names: d.needed_by }))))), ...broughtBy([d.name], depth + 1, shown)]; });
  const renderList = () => {
    const shown = new Set();
    let firstShader = true;
    list.replaceChildren(extras.items.length ? h("ul", { class: "list" }, extras.items.map((i) => [h("li", {},
      h("span", { class: "grow" }, h("strong", { translate: "no" }, i.name), " ", h("span", { class: "tag" }, KIND[i.kind][2].replace(/s$/, "")),
        i.enabled === false ? h("span", { class: "tag warn" }, "switched off") : null),
      i.kind !== "mod" ? h("label", { class: "row small", title: i.enabled === false ? "It may not work on this Minecraft version; switching it on may crash the game" : "" },
        h("input", { type: "checkbox", checked: i.enabled !== false, onchange: async (e) => {
          if (e.target.checked && i.enabled === false && !confirm(tf("{name} may not work on Minecraft {minecraft}. Switching it back on may crash the game. Switch it on anyway?", { name: i.name, minecraft: extras.minecraft }))) { e.target.checked = false; return; }
          extras = await api("api/extras/enable", { id: i.id, enabled: e.target.checked }).catch((err) => { toast(err.message, true); return extras; });
          renderList();
        } }), "on") : null,
      h("button", { class: "btn small ghost", onclick: async () => {
        extras = await api("api/extras/remove", { id: i.id }).catch((err) => { toast(err.message, true); return extras; });
        renderList();
      } }, "Remove")),
      ...broughtBy(i.kind === "shader" && firstShader && !(firstShader = false) ? [i.name, "your shaders"] : [i.name], 0, shown)]))
      : h("p", { class: "muted small" }, "Nothing added: you'll get exactly what the server needs."));
  };
  renderList();
  extrasCard.refresh = renderList;
  const buttons = Object.entries(KIND).filter(([k]) => extras.kinds[k]).map(([k, [label, icon]]) =>
    h("button", { type: "button", class: "btn", onclick: () => openPicker(k) }, icon, " ", label));
  return h("div", { class: "card" },
    h("h2", {}, "Make it yours (optional)"),
    h("p", { class: "muted small" }, "Add shaders, resource packs or other mods that only run on your computer. They're installed with the server's mods, " +
      "and mods bring what they need along. The server doesn't need them."),
    h("div", { class: "row wrap" }, buttons),
    list);
}
// Laid out like Craft Conductor's mod browser: search, sort and category at the top left, the results
// (tick the ones you want) below, "Add selected" pinned at the bottom, and the picked
// project's page on the right; the list scrolls on its own.
function openPicker(kind) {
  closePicker();
  const [label, , noun] = KIND[kind];
  const byKind = (shader, resourcepack, mod) => ({ shader, resourcepack, mod })[kind];  // (whole sentences: a word put into one doesn't translate)
  const st = { q: "", sort: "", category: "", selected: new Map(), active: null };
  const q = h("input", { type: "search", placeholder: byKind(t("Search shaders…"), t("Search resource packs…"), t("Search mods…")),
    "aria-label": byKind(t("Search shaders"), t("Search resource packs"), t("Search mods")) });
  const sort = h("select", { "aria-label": "Sort by" }, [["", "Best match"], ["downloads", "Most downloaded"],
    ["follows", "Most followed"], ["newest", "Newest"], ["updated", "Recently updated"]].map(([v, l]) => h("option", { value: v }, l)));
  const category = h("select", { "aria-label": "Category" }, h("option", { value: "" }, "All categories"));
  const list = h("div", { class: "browse-results" }, h("p", { class: "muted" }, "Loading…"));
  const details = h("div", { class: "browse-right" }, h("p", { class: "empty" }, byKind(t("Pick a shader on the left to read about it here."), t("Pick a resource pack on the left to read about it here."), t("Pick a mod on the left to read about it here."))));
  const count = h("span", { class: "grow muted small" });
  const addBtn = h("button", { class: "btn primary", disabled: true }, byKind(t("Add selected shaders"), t("Add selected resource packs"), t("Add selected mods")));
  let timer;
  const fmt = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
  const icon = (src, cls) => src ? h("img", { src, alt: "", loading: "lazy", referrerpolicy: "no-referrer", class: cls })
    : h("div", { class: "noicon" });

  // What a ticked one brings along (shown before adding, like Craft Conductor's mod browser).
  const needs = async (m) => {
    if (m.deps) return;
    if (kind !== "mod") { m.deps = kind === "shader" && !(extras.deps || []).some((d) => d.needed_by === "your shaders") ? [t("a shader loader (Iris)")] : []; updateFooter(); return; }
    const r = await api(`api/extras/requires?id=${encodeURIComponent(m.id)}`).catch(() => null);
    if (!r) return;
    m.deps = r.deps.concat(r.companions).map((d) => d.name);
    m.bad = r.compatible ? "" : r.reason;
    updateFooter();
  };
  const updateFooter = () => {
    const n = st.selected.size;
    const extra = [...new Set([...st.selected.values()].flatMap((m) => m.deps || []))];
    const bad = [...st.selected.values()].filter((m) => m.bad);
    count.textContent = n ? tf("{n} selected: {names}", { n, names: [...st.selected.values()].map((m) => m.name).slice(0, 3).join(", ") + (n > 3 ? "…" : "") }) +
      (extra.length ? " · " + tf("also adds {names} (needed)", { names: extra.join(", ") }) : "") + (bad.length ? ` · ⚠ ${bad.map((m) => t(m.bad)).join("; ")}` : "")
      : { shader: t("Tick the shaders you want."), resourcepack: t("Tick the resource packs you want."), mod: t("Tick the mods you want.") }[kind];
    addBtn.disabled = n === 0;
  };
  const resultRow = (m) => {
    const added = extras.items.some((i) => i.id === m.id);
    const box = added ? h("span", { class: "tag ok", title: "Already added" }, "✓")
      : h("input", { type: "checkbox", checked: st.selected.has(m.id), "aria-label": tf("Select {name}", { name: m.name }),
        onclick: (e) => e.stopPropagation(),
        onchange: (e) => { if (e.target.checked) { st.selected.set(m.id, m); needs(m); } else st.selected.delete(m.id); updateFooter(); } });
    return h("div", { class: "result" + (st.active === m.id ? " active" : ""), tabindex: "0", role: "button",
      onclick: () => showDetails(m), onkeydown: (e) => { if (e.key === "Enter") showDetails(m); } },
      box, icon(m.icon),
      h("div", { class: "info" },
        h("div", { class: "name", translate: "no" }, m.name, m.author ? h("span", { class: "muted small" }, tf(" by {author}", { author: m.author })) : null, added ? h("span", { class: "tag ok" }, "added") : null),
        h("div", { class: "desc", translate: "no" }, m.summary),
        h("div", { class: "muted small" }, `⬇ ${fmt(m.downloads || 0)}`, m.follows ? ` · ♥ ${fmt(m.follows)}` : "")));
  };
  // The results keep coming as the list scrolls (pager.js); new words, sort or category start again.
  const pager = searchPager({
    list,
    url: "api/extras/search",
    key: (m) => m.id,
    row: resultRow,
    empty: () => h("p", { class: "muted" }, byKind(tf("No shaders found for Minecraft {minecraft}.", info.pack), tf("No resource packs found for Minecraft {minecraft}.", info.pack), tf("No mods found for Minecraft {minecraft}.", info.pack))),
    onPage: () => updateFooter(),
  });
  const search = () => {
    const p = new URLSearchParams({ kind, q: st.q });
    if (st.sort) p.set("sort", st.sort);
    if (st.category) p.set("category", st.category);
    pager.search(p);
  };
  const tick = (id) => {
    const box = pager.el(id) && pager.el(id).querySelector("input[type=checkbox]");
    if (box) box.checked = st.selected.has(id);
  };
  const showDetails = async (m) => {
    st.active = m.id;
    list.querySelectorAll(".result.active").forEach((el) => el.classList.remove("active"));
    if (pager.el(m.id)) pager.el(m.id).classList.add("active");
    details.replaceChildren(h("p", { class: "muted" }, tf("Loading {name}…", { name: m.name })));
    let p;
    try { p = await api(`api/extras/project?id=${encodeURIComponent(m.id)}`); }
    catch (e) { details.replaceChildren(h("div", { class: "notice bad" }, e.message)); return; }
    if (st.active !== m.id) return;
    const added = extras.items.some((i) => i.id === p.id);
    const pick = added ? h("span", { class: "tag ok" }, "added") : h("button", { class: "btn" + (st.selected.has(m.id) ? "" : " primary"), onclick: () => {
      if (st.selected.has(m.id)) st.selected.delete(m.id); else { st.selected.set(m.id, m); needs(m); }
      pick.classList.toggle("primary", !st.selected.has(m.id));
      pick.textContent = t(st.selected.has(m.id) ? "✓ Selected" : "Select");
      tick(m.id); updateFooter();
    } }, st.selected.has(m.id) ? "✓ Selected" : "Select");
    details.replaceChildren(...[
      h("div", { class: "browse-head" }, icon(p.icon),
        h("div", { class: "grow" }, h("h2", { translate: "no" }, p.name), h("div", { class: "muted", translate: "no" }, p.summary),
          h("div", { class: "muted small" }, `⬇ ${fmt(p.downloads)}`, p.follows ? ` · ♥ ${fmt(p.follows)}` : "",
            p.license ? ` · ${p.license}` : "", p.updated ? tf(" · updated {date}", { date: new Date(p.updated).toLocaleDateString() }) : "")),
        h("div", { class: "row" }, pick, h("a", { class: "btn ghost", href: p.url, target: "_blank", rel: "noopener noreferrer" }, "Open on Modrinth ↗"))),
      p.categories.length ? h("div", { class: "mt-s" }, p.categories.map((c) => h("span", { class: "tag", translate: "no" }, categoryText(c)))) : null,
      p.gallery.length ? h("div", { class: "gallery mt" }, p.gallery.map((g) => h("a", { href: g.url, target: "_blank", rel: "noopener noreferrer" },
        h("img", { src: g.url, alt: g.title || "", loading: "lazy", referrerpolicy: "no-referrer" })))) : null,
      h("div", { class: "mt" }, richText(p.body, p.body_format))].filter(Boolean));  // (no "null" for missing parts)
    details.scrollTop = 0;
  };
  addBtn.addEventListener("click", async () => {
    addBtn.disabled = true;
    const added = [];
    const before = new Set((extras.deps || []).map((d) => d.name));
    for (const m of st.selected.values()) {
      try {
        extras = await api("api/extras/add", { kind, id: m.id, slug: m.slug, name: m.name });
        added.push(m.name);
      } catch (err) { toast(`${m.name}: ${t(err.message)}`, true); }
    }
    const adds = (extras.deps || []).filter((d) => !before.has(d.name));  // what came along this time
    if (added.length) {
      toast(adds.length ? tf("Added {x}, with {deps}", { x: added.join(", "), deps: adds.map((a) => tf("{name} (needed by {by})", { name: a.name, by: a.needed_by })).join(", ") })
        : tf("Added {x}", { x: added.join(", ") }));
    }
    const picked = new Set(st.selected.keys());
    st.selected.clear();
    extrasCard.refresh && extrasCard.refresh();
    pager.redraw((m) => picked.has(m.id));  // (now "added"; the rest of the list stays as it is)
    updateFooter();
  });
  q.addEventListener("input", () => { st.q = q.value.trim(); clearTimeout(timer); timer = setTimeout(() => search(), 350); });
  sort.addEventListener("change", () => { st.sort = sort.value; search(); });
  category.addEventListener("change", () => { st.category = category.value; search(); });
  api(`api/extras/categories?kind=${kind}`).then((r) => category.append(...r.categories.map((c) => h("option", { value: c.id, translate: "no" }, categoryText(c.name))))).catch(() => {});

  const rail = h("button", { class: "jrail", type: "button", "aria-label": "Back", onclick: closePicker }, "‹ Back");
  const panel = h("section", { class: "jpanel", "aria-label": label },
    h("div", { class: "browse" },
      h("div", { class: "browse-left" },
        h("div", { class: "browse-filters" },
          h("div", { class: "row" }, h("strong", { class: "grow" }, byKind(tf("Shaders for Minecraft {minecraft}", info.pack), tf("Resource packs for Minecraft {minecraft}", info.pack), tf("More mods for Minecraft {minecraft}", info.pack))),
            h("button", { class: "btn ghost small", onclick: closePicker }, "Done")),
          kind === "shader" ? h("p", { class: "muted small" }, "Shaders need a shader loader (Iris, or Oculus on Forge); it's added for you. They need a good graphics card.") : null,
          kind === "mod" ? h("p", { class: "muted small" }, "Only mods that run on your computer alone are listed: the server's own mods come with the download already.") : null,
          q,
          h("div", { class: "row" }, sort, category)),
        list,
        h("div", { class: "browse-footer" }, count, addBtn)),
      details));
  document.body.append(rail, panel);
  document.body.classList.add("picking");
  stopPicker = pager.stop;
  q.focus();
  search();
}
let stopPicker = null;  // the open picker's list stops watching and fetching
function closePicker() {
  if (stopPicker) { stopPicker(); stopPicker = null; }
  document.body.classList.remove("picking");
  document.querySelectorAll(".jrail, .jpanel").forEach((x) => x.remove());
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePicker(); });

// Before installing: extras that don't fit the server's Minecraft need the friend's say-so.
function confirmChanges(changes, moved) {  // (moved: the server runs another Minecraft than at the last setup)
  return new Promise((resolve) => {
    const done = (v) => { back.remove(); resolve(v); };
    const back = h("div", { class: "modal-backdrop", role: "dialog", "aria-modal": "true" }, h("div", { class: "modal" },
      h("h2", {}, moved ? tf("The server now runs Minecraft {minecraft}", { minecraft: info.pack.minecraft }) : "Some of your extras don't fit yet"),
      h("p", {}, moved ? "Some of your extras don't have a version for it yet:"
        : tf("They, or a mod they need, have no version for Minecraft {minecraft} yet:", { minecraft: info.pack.minecraft })),
      h("ul", { class: "list" }, changes.map((c) => h("li", {}, h("span", { class: "grow" }, h("strong", { translate: "no" }, c.name),
        h("div", { class: "small muted" }, c.reason)), h("span", { class: "tag " + (c.action === "removed" ? "bad" : "warn") }, c.action)))),
      h("p", { class: "small" }, "If you continue, mods without a version are removed, and resource packs and shaders are kept but ",
        h("strong", {}, "switched off"), ". You can switch them back on later, but the game may crash."),
      h("p", { class: "small muted" }, moved ? "If you cancel, nothing changes, but you can't join the updated server until you continue." : "If you cancel, nothing changes."),
      h("div", { class: "row mt" }, h("button", { class: "btn primary", onclick: () => done(true) }, "Continue"),
        h("button", { class: "btn ghost", onclick: () => done(false) }, "Cancel"))));
    document.body.append(back);
  });
}

// Opened without an invite: paste one (a copied one is filled in), pick a server joined
// before (to update it), or run a server of your own instead.
function renderAskInvite(error) {
  const input = h("input", { type: "text", value: info.copied_invite || "", placeholder: "craft-conductor-…", "aria-label": "Invite",
    autocomplete: "off", spellcheck: "false" });
  const use = async (code, btn) => {
    btn.disabled = true;
    chosenName = "";  // (a name typed for another server isn't this one's, #476)
    try { info = await api("api/invite", { invite: code }); } catch (e) { btn.disabled = false; return renderAskInvite(e.message); }
    if (info.pack) extras = await api("api/extras").catch(() => extras);
    render();
  };
  const go = h("button", { class: "btn primary", type: "submit" }, "Continue");
  fill($("#join"),
    h("div", { class: "card" }, h("h1", {}, "Join a friend's Minecraft server"),
      h("p", { class: "muted" }, "Open the invite link you were sent, press ", h("strong", {}, "Copy the invite"),
        " there, and paste it here (or paste the whole link). Craft Conductor checks it's really their server, then sets up your game."),
      info.copied_invite ? h("div", { class: "notice mt-s" }, "Found the invite you copied.") : null,
      h("form", { class: "row mt", onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) use(input.value.trim(), go); } },
        h("div", { class: "grow" }, input), go),
      error ? h("div", { class: "notice bad mt-s" }, error) : null),
    info.remembered.length ? h("div", { class: "card" }, h("h2", {}, "Servers you've joined"),
      h("p", { class: "muted small" }, "Update your game for one of them (after the server updates, say):"),
      h("ul", { class: "list" }, info.remembered.map((r) => {
        const b = h("button", { class: "btn small" }, "Update");
        b.addEventListener("click", () => use(r.code, b));
        const state = h("span", { class: "small muted", "data-code": r.code }, "checking…");
        // (two servers with the same name, from two people: told apart by whose computer it is, #305)
        const twin = r.host && info.remembered.some((o) => o !== r && o.name === r.name);
        return h("li", {}, h("div", { class: "grow" }, h("strong", { translate: "no" }, r.name), twin ? h("span", { class: "small muted" }, tf(" (at {host})", { host: r.host })) : null,
          " ", state), b);
      }))) : null,
    h("div", { class: "card" }, h("h2", {}, "Or run a Minecraft server of your own"),
      h("p", { class: "muted small" }, "Craft Conductor sets one up on this computer and keeps it and its mods up to date."),
      h("button", { class: "btn", onclick: async () => {
        await api("api/own-server", {}).catch(() => null);
        $("#join").replaceChildren(h("div", { class: "card" }, h("h1", {}, "Opening Craft Conductor's control panel…"),
          h("p", { class: "muted" }, "It opens in a new tab in a moment. You can close this one.")));
      } }, "Run my own server")),
    h("p", { class: "muted small center" }, "Need help? ", h("a", { href: "https://github.com/silverWRX03/craft-conductor/blob/main/src/craft_conductor/webui/manual.md#for-friends-joining-a-server",
      target: "_blank", rel: "noopener noreferrer" }, "The user manual: joining a server ↗")));
  input.focus();
  if (info.remembered.length) checkRemembered();
}

// Has each server joined before changed since this computer was set up for it?
async function checkRemembered(from = 0) {
  const r = await api(`api/remembered/check?from=${from}`).catch(() => null);
  if (from + 10 < info.remembered.length && document.querySelector("[data-code]")) checkRemembered(from + 10);  // (ten at a time, #778)
  for (const s of (r && r.servers) || []) {
    const el = document.querySelector(`[data-code="${CSS.escape(s.code)}"]`);
    if (!el) continue;
    // (what the server answered, or that the link has probably run out: said as it is, #599)
    el.className = "tag " + (s.error ? (s.told ? "warn" : "") : s.changed ? "warn" : "ok");
    el.textContent = s.told ? t(s.error) : s.error ? t("can't reach it right now") : s.changed ? tf("changed: update (Minecraft {minecraft})", { minecraft: s.minecraft }) : t("up to date");
    const btn = el.closest("li") && el.closest("li").querySelector("button");
    if (btn && s.changed) btn.classList.add("primary");
  }
}

// A server with a whitelist: ask its owner to let this Minecraft name in.
function askToJoinCard() {
  const name = h("input", { placeholder: "Your Minecraft name", maxlength: 16, autocomplete: "off", "aria-label": "Your Minecraft name" });
  const btn = h("button", { class: "btn", onclick: async () => {
    const v = name.value.trim();
    if (!/^[A-Za-z0-9_]{3,16}$/.test(v)) { toast("Type your Minecraft name (3 to 16 letters, numbers or _).", true); return; }
    btn.disabled = true;
    try {
      const r = await api("api/ask-to-join", { name: v });
      toast({ asked: tf("Asked. When the owner allows {name} in their Craft Conductor, you can join.", { name: v }), "already allowed": tf("{name} is already allowed in.", { name: v }),
        "slow down": "Wait a few seconds and try again." }[r.result] || "Asked.", r.result === "slow down");
    } catch (e) { toast(e.message, true); }
    btn.disabled = false;
  } }, "Ask to be let in");
  return h("div", { class: "card" }, h("h2", {}, "This server only lets in players its owner allows"),
    h("p", { class: "muted small" }, "Send your Minecraft name (the one you play with, not your email) and the owner can let you in with one click."),
    h("div", { class: "row" }, name, btn));
}

function render() {
  const root = $("#join");
  if (info.need_invite) return renderAskInvite();
  if (!info.pack) {
    root.replaceChildren(h("div", { class: "card" }, h("h1", {}, "Couldn't reach the server"),
      h("div", { class: "notice bad" }, info.error || "The server didn't answer."),
      h("p", { class: "muted" }, "Check that the server is running and try again, or ask its owner for a new invite."),
      h("button", { class: "btn primary", onclick: load }, "Try again")));
    return;
  }
  const p = info.pack;
  // (an Update starts with the launchers this server was set up with; a new server, with the ones found)
  const prior = info.setup_launchers || [];
  const usePrior = prior.some((k) => info.launchers.some((l) => l.key === k));
  const boxes = info.launchers.map((l) => {
    const box = h("input", { type: "checkbox", name: "launcher", value: l.key, checked: usePrior ? prior.includes(l.key) : l.found });
    return h("label", { class: "choice launcher" + (l.found ? "" : " missing") }, box,
      h("span", { class: "grow" }, h("strong", {}, l.label), l.found ? h("span", { class: "tag ok" }, "found") : h("span", { class: "tag" }, "not found"),
        l.note ? h("span", { class: "small muted block" }, l.note) : null));
  });
  if (!info.launchers.some((l) => l.found)) boxes[0].querySelector("input").checked = true;
  const go = h("button", { class: "btn primary big", type: "submit" }, "Add to my launchers");
  // Memory for this Minecraft: the server owner's suggestion, changeable to suit this computer.
  const sys = info.system_gb;
  // It starts at what they chose for this server before, if they did (#772).
  const own = info.own_memory_gb || p.memory_gb;
  const choices = [2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32].filter((g) => !sys || g <= Math.max(2, sys - 2));
  for (const g of [p.memory_gb, own]) if (!choices.includes(g)) choices.push(g);
  const memory = h("select", { name: "memory", "aria-label": "Memory for Minecraft" },
    choices.sort((a, b) => a - b).map((g) => h("option", { value: String(g) }, g === p.memory_gb ? tf("{gb} GB (suggested by the server)", { gb: g }) : `${g} GB`)));
  memory.value = String(own);
  const memHint = h("span", { class: "small muted block" });
  const updateHint = () => {
    const g = Number(memory.value);
    memHint.textContent = sys ? tf("This computer has {ram} GB.", { ram: sys }) + (g > sys - 3 ? " " + t("Leave some for the rest of the computer, or Minecraft may crash.") : "")
      + (g < p.memory_gb ? " " + t("Less than suggested: big modpacks may run slowly or crash.") : "") : "";
  };
  memory.addEventListener("change", updateHint);
  updateHint();
  // Another server on this computer has this name already (two people who both kept "A Minecraft Server"):
  // name this one, so the launchers and the server list tell them apart (#306, #355).
  const here = info.name_here || {};
  const label = here.taken ? h("input", { name: "label", value: here.suggested || "", maxlength: 60, required: true,
    "aria-label": "Name for this server on this computer" }) : null;
  fill(root,
    h("div", { class: "join-head" },
      p.icon ? h("img", { src: p.icon, alt: "" }) : h("div", { class: "noicon" }),
      h("div", {}, h("h1", { translate: "no" }, nameHere()), h("div", { class: "muted" }, p.address || t("Single-player game")))),
    h("div", { class: "card" },
      h("p", {}, gameSentence(p)),
      p.mods.length ? h("details", {}, h("summary", {}, "Show the mods"), h("ul", { class: "small" }, p.mods.map((m) => h("li", { translate: "no" }, m)))) : null,
      h("p", { class: "muted small" }, "Craft Conductor downloads Minecraft's mods straight from Modrinth and CurseForge, checks every file, " +
        "and keeps them in a folder of their own: your other worlds and installations aren't touched. It never asks for your " +
        "Microsoft password; your launcher signs you in.")),
    extrasCard(),
    p.whitelist ? askToJoinCard() : null,
    h("form", { class: "card", onsubmit: async (e) => {
      e.preventDefault();
      const launchers = [...document.querySelectorAll("input[name=launcher]:checked")].map((x) => x.value);
      if (!launchers.length) { toast("Tick at least one launcher.", true); return; }
      go.disabled = setupRunning = true;  // (looking up the extras can take a while)
      const body = { launchers, memory_gb: Number(memory.value), ...(label ? { name: label.value.trim() } : {}) };
      if (label && label.value.trim()) chosenName = label.value.trim();
      try { await api("api/setup", body); poll(); }
      catch (err) {
        if (err.status === 409 && err.data && err.data.changes) {
          if (await confirmChanges(err.data.changes, err.data.moved)) {
            try { await api("api/setup", { ...body, accept_changes: true }); extras = await api("api/extras").catch(() => extras); extrasCard.refresh(); poll(); return; }
            catch (e2) { toast(e2.message, true); }
          } else toast(err.data.moved ? "Nothing was changed. You can't join the updated server until you continue." : "Nothing was changed.", true);
        } else toast(err.message, true);
        go.disabled = setupRunning = false;
      }
    } },
      label ? h("div", { class: "notice warn mb" },
        h("label", {}, t("You already have a server called “{name}” on this computer. Name this one, so you can tell them apart in your launcher:")
          .replace("{name}", p.name), label)) : null,
      h("h2", {}, p.address ? "Which launchers should have this server?" : "Which launchers should have this game?"),
      h("div", { class: "launchers" }, boxes),
      h("label", { class: "mt memory" }, "Memory for Minecraft", memory, memHint),
      h("div", { class: "row mt" }, go)),
    h("div", { id: "progress", class: "card hidden" }, h("h2", {}, "Progress"), h("pre", { id: "log", class: "log" }), h("div", { id: "results" })),
  );
}

let setupRunning = false;
let chosenName = "";  // (the name typed for this server on this computer, when another here has its name)
// The name this server or game goes by on this computer: the one the friend gave it, else its own (#410).
const nameHere = () => chosenName || (info.name_here && info.name_here.label) || info.pack.name;
let runId = null;  // (which setup the Progress box shows: a new one starts it empty, #475)
async function poll() {
  $("#progress").classList.remove("hidden");
  const r = await api(`api/progress?since=${seen}&run=${runId === null ? -1 : runId}`).catch(() => null);
  if (r) {
    seen = r.next;
    const log = $("#log");
    if (r.run !== runId) { log.textContent = ""; $("#results").replaceChildren(); runId = r.run; }
    log.textContent += r.lines.map((x) => t(x) + "\n").join("");
    log.scrollTop = log.scrollHeight;
    setupRunning = r.running;
    if (!r.running) {
      info.joined_before = !!r.joined_before;
      showResults(r.results);
      const go = document.querySelector("form button[type=submit]");
      if (go && !(r.results.length && r.results.every((x) => x.ok))) go.disabled = false;  // (close the game, say, and try again)
      return;
    }
  }
  setTimeout(poll, 800);
}

// How each launcher's Minecraft gets to the server (#780): Prism joins with any Minecraft, the Minecraft Launcher with one
// that can (1.20+), and the packs the other two import only have it in the multiplayer list.
function joining(ok) {
  const names = (rs) => rs.map((r) => r.label).join(", ");
  const itself = ok.filter((r) => r.launcher === "prism" || (r.launcher === "minecraft" && info.pack.quick_play));
  const listed = ok.filter((r) => !itself.includes(r));
  if (!listed.length) return t("Minecraft joins the server by itself.");
  if (!itself.length) return tf("Then choose Multiplayer: {name} is in the list.", { name: nameHere() });
  return tf("With {joining}, Minecraft joins the server by itself. With {others}, choose Multiplayer: {name} is in the list.",
    { joining: names(itself), others: names(listed), name: nameHere() });
}

function showResults(results) {
  const p = info.pack;
  const head = $(".join-head h1");
  if (head) head.textContent = nameHere();  // (the name it was given here, now it's set up: #410)
  const ok = results.filter((r) => r.ok);
  const old = [...new Set(ok.flatMap((r) => r.old_files || []))];  // (put there by hand, so theirs to delete: #598)
  $("#results").replaceChildren(...[
    h("ul", { class: "list" }, results.map((r) => h("li", {},
      h("div", { class: "grow" }, h("strong", {}, r.label), h("span", { class: "tag " + (r.ok ? "ok" : "bad") }, r.ok ? "ready" : "failed"),
        h("div", { class: "small muted" }, r.message)),
      r.ok ? h("button", { class: "btn small", onclick: () => api("api/open", { launcher: r.launcher }).then((x) => x.ok || toast("Couldn't open it; open it yourself.", true)) },
        OPEN_LABEL[r.launcher]) : null))),
    p.manual.length ? h("div", { class: "notice warn mt" }, h("strong", {}, "Download these yourself: "),
      "Craft Conductor can't download them for you. Put them in the instance's mods folder.",
      h("ul", {}, p.manual.map((m) => h("li", {}, m.url ? h("a", { href: m.url, target: "_blank", rel: "noopener noreferrer", translate: "no" }, m.name)
        : h("span", { translate: "no" }, m.name))))) : null,
    old.length ? h("div", { class: "notice warn mt" }, h("strong", {}, "Delete these files yourself: "),
      "the server doesn't use them any more, and Minecraft would still load them. They're in the instance's mods folder.",
      h("ul", {}, old.map((name) => h("li", { translate: "no" }, name)))) : null,
    ok.length ? h("div", { class: "notice mt" }, h("strong", {}, "Next: "), !p.address
      // (a single-player game: no server to join; its updates come through its own page, #400)
      ? t("pick “{name}” in your launcher and press Play. When its mods update, Check for updates on its page in Craft Conductor brings them in.").replace("{name}", nameHere())
      : t("pick “{name}” in your launcher and press Play.").replace("{name}", nameHere()) + " " +
        joining(ok) +
        " " + t("If the server updates later, open Craft Conductor again and pick it under “Servers you've joined” to update your mods.")) : null,
    h("div", { class: "row mt" }, info.joined_before ? h("button", { class: "btn", onclick: async () => {
      if (setupRunning) return;  // (tried again: that comes first, #793)
      try { info = await api("api/back", {}); } catch (e) { toast(e.message, true); return; }
      chosenName = "";  // (nothing of the server just set up carries over to the next one, #476)
      render();
    } }, "← Servers you've joined") : null, h("button", { class: "btn", onclick: async () => {
      await api("api/quit", {}).catch(() => null);
      document.body.replaceChildren(h("main", { class: "join" }, h("div", { class: "card" }, h("h1", {}, "All done"),
        h("p", { class: "muted" }, "You can close this tab."))));
    } }, "I'm done"))].filter(Boolean));
}

async function load() {
  try { info = await api("api/info"); } catch (e) { info = { pack: null, error: e.message, launchers: [] }; }
  if (info.pack) extras = await api("api/extras").catch(() => extras);
  render();
  if (info.pack && (info.running || info.finished)) {  // the tab was closed and Craft Conductor opened it again
    const go = document.querySelector("form button[type=submit]");
    if (go && info.running) go.disabled = true;
    poll();
    $("#progress").scrollIntoView({ block: "start" });
  }
}
// Closing the tab doesn't stop Craft Conductor, but while it's setting up Minecraft, check first.
// (Opening Craft Conductor again, or "Open in Craft Conductor" on the invite page, brings this page back.)
window.addEventListener("beforeunload", (e) => { if (setupRunning) { e.preventDefault(); e.returnValue = ""; } });
setInterval(() => fetch(`api/progress?since=${seen}`).catch(() => null), 30000);  // "still open"
// The page's language: the browser's, or one picked here (kept in this browser). See i18n.js.
function languagePicker() {
  const sel = h("select", { "aria-label": "Language" }, h("option", { value: "" }, "Automatic (this browser's language)"),
    Object.entries(LANGS).map(([code, name]) => h("option", { value: code }, name)));
  sel.value = savedLanguage();
  sel.addEventListener("change", () => setLanguage(sel.value));
  return h("p", { class: "muted small center lang-picker" }, "🌐 ", sel);
}
loadLanguage().then(() => { document.body.append(languagePicker()); load(); });
