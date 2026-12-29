"use strict";
// The control panel: world generation, advanced settings. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------ world generation
// The World card's "World generation & map preview": world-generation mods (ticking one adds it
// to the new server) and a map of the seed, made by a private throwaway server with those mods.
const WORLD_TYPES = [["minecraft:normal", "Normal", "The usual Minecraft world."], ["minecraft:large_biomes", "Large biomes", "Biomes 4× bigger."],
  ["minecraft:amplified", "Amplified", "Huge mountains (needs a fast computer)."], ["minecraft:flat", "Flat", "Superflat, for building."],
  ["minecraft:single_biome_surface", "Single biome", "One biome everywhere."]];
// A project's links, by the names Modrinth and CurseForge give them (Hangar's come with their author's own words).
const PROJECT_LINKS = { source_url: "Source ↗", issues_url: "Issues ↗", wiki_url: "Wiki ↗", discord_url: "Discord ↗",
  sourceUrl: "Source ↗", issuesUrl: "Issues ↗", wikiUrl: "Wiki ↗", websiteUrl: "Website ↗" };
const MAP_SIZES = [[128, "256 × 256 (quick)"], [256, "512 × 512"], [512, "1024 × 1024 (slow)"]];
const biomeLabel = (id) => {
  const [ns, name] = id.includes(":") ? id.split(":") : ["minecraft", id];
  const words = name.replace(/[_/]/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1) + (ns === "minecraft" ? "" : ` (${ns})`);
};
function randomSeed() {
  const b = new Uint32Array(2);
  crypto.getRandomValues(b);
  return String((BigInt(b[0] & 0x7fffffff) << 32n | BigInt(b[1])) * (b[0] & 0x80000000 ? -1n : 1n));
}

// New server → Quick start. Mods are Modrinth slugs; all run on the server only, so friends join
// with plain Minecraft.
const PERFORMANCE_MODS = [["lithium", "Lithium"], ["ferrite-core", "FerriteCore"], ["krypton", "Krypton"]];
const SETUP_PRESETS = [
  { icon: "🟩", svg: "block", name: "Vanilla Minecraft with friends", desc: "Newest Vanilla with a one-click friend installer.",
    loader: "vanilla", mods: [], friends: true, memory: [2, 4] },
  { icon: "⚡", svg: "bolt", name: "Smooth survival", desc: "Fabric with performance mods (Lithium, FerriteCore, Krypton). Friends join with plain Minecraft.",
    loader: "fabric", mods: PERFORMANCE_MODS, memory: [3, 6] },
  { icon: "🗺️", svg: "map", name: "New lands to explore", desc: "Fabric with Terralith (~100 biomes) and performance mods. Friends join with plain Minecraft.",
    loader: "fabric", mods: [["terralith", "Terralith"], ...PERFORMANCE_MODS.slice(0, 2)], memory: [4, 6] },
  { icon: "🧩", svg: "puzzle", name: "Plugins (Paper)", desc: "Fast Paper server for plugins. Friends join with plain Minecraft.",
    loader: "paper", mods: [], memory: [3, 6] },
  { icon: "📦", svg: "box", name: "A modpack", desc: "Browse Modrinth or CurseForge modpacks.", modpack: true },
];
let presetNewest = { loader: "", found: null };  // (the newest Minecraft a card asked for: the next card waits for the same answer)
// Only the last card pressed counts (#787): its mods are all in the form at once, in a list of their own. A card that's still
// having its mods checked stops when that isn't the form's list any more, and adds nothing to what's chosen by hand meanwhile.
function presetMods(mods) {
  const list = new Map(mods.map(([slug, name]) => [slug, { name, required: true, explicit: true, by: new Set(), bad: "", channel: null, resolvedChannel: null }]));
  // (a check of the mods that were there, still on its way, says nothing about these; nor is there anything that changed)
  Object.assign(setupState, { mods: list, localMods: [], modChanges: null, recheckGen: (setupState.recheckGen || 0) + 1, recheckBefore: mods.length ? new Map() : null });
  return list;
}
async function applyPreset(p, opts) {
  if (p.modpack) { openBrowser({ type: "modpack", target: "setup", loader: "", card: "1" }); return; }
  const st = setupState;
  setupChoosePack(null);
  Object.assign(st, { loader: p.loader, minecraft: "latest", followNewest: null, friends: true, presetName: p.name });  // (friends' download: always)
  const [lo, hi] = p.memory;
  st.memory_gb = Math.max(lo, Math.min(hi, opts.memory_gb || lo));
  const mods = presetMods(p.mods);
  setupChanged();
  if (mods.size) {
    if (st.newestFor !== p.loader) presetNewest = { loader: p.loader, found: setupFindNewest(p.loader, () => {}) };
    if (presetNewest.loader === p.loader) await presetNewest.found;  // (the mods are checked on it)
    if (st.mods !== mods) return;
    st.recheckBefore = null;
  }
  for (const [slug] of p.mods) {
    await setupCheckMod(slug);
    if (st.mods !== mods) return;
  }
  // A quick start works on the first try: for the weeks after a Minecraft release, while its mods catch up,
  // it starts on the newest Minecraft they all have a build for, and moves up once they're ready (#465).
  const waiting = [...st.mods.values()].filter((m) => m.conflict && m.conflict.minecraft);
  const works = waiting.length ? waiting.map((m) => m.conflict.suggestions || []).reduce((a, b) => a.filter((v) => b.includes(v))) : [];
  if (st.presetName === p.name && st.minecraft === "latest" && works.length) {
    Object.assign(st, { minecraft: works[0], followNewest: works[0] });  // (until another version is picked)
    await setupRecheckMods();
  }
  if (st.presetName === p.name) toast(t("Starting point: {name}.").replace("{name}", () => t(p.name)));  // (else: another type or a pack was picked)
  setupChanged();
  if ((currentName === "new" || currentName === "setup") && current && current.refresh) current.refresh();  // (not another page, opened meanwhile)
}

// The explorable map: the previewed world in tiles, dragged around and zoomed (from 4 pixels a
// block out to 32 blocks a pixel). "Make this area" asks the private server for the land in
// view; "Keep making the map as I move" does that by itself.
const MAP_LEVELS = [1, 2, 4, 8, 16];  // blocks a pixel the server draws tiles at
const MAP_AUTO_KEY = "craft-conductor-map-auto";
let mapAuto = (() => { try { return localStorage.getItem(MAP_AUTO_KEY) === "on"; } catch (_) { return false; } })();

// Points of interest (preview.py's landmarks): the villages, temples and other structures Minecraft
// placed. A map starts clean (the land and the spawn): they give away what players would otherwise
// find by exploring, so they're only fetched (from their own address) once Show Points of Interest
// is ticked, and the first time for a world (its seed and type) says so. The answer and the tick
// last for that world until the page is reloaded; every other world starts hidden again.
const poiAllowed = new Set();  // worlds whose warning was answered "Show"
const poiShown = new Set();    // worlds whose points of interest are on the map
const poiWorld = (m) => `${m.seed}\n${m.level_type}`;
const POI_WARNING = "Show points of interest on the map?\n\n"
  + "They mark the villages, temples, strongholds and other structures players would normally find by exploring. The land stays the same.\n\n"
  + "In speedruns without a set seed, knowing where they are is an unfair advantage. Some players call looking a “soft cheat”.";
function poiMark(l) {
  const words = `${t(l.name)}: x ${l.x}, z ${l.z}`;
  return h("span", { class: "map-mark", title: words, role: "img", "aria-label": words }, l.symbol);
}
function poiList(marks, onPick) {
  if (!marks.length) return h("p", { class: "muted small" }, "No points of interest (villages, temples and the like) in the land made so far.");
  const counts = {};
  for (const l of marks) counts[l.name] = (counts[l.name] || 0) + 1;
  return h("details", { class: "small mt-s landmarks" },
    h("summary", {}, t("Points of interest:") + " " + Object.entries(counts).map(([n, c]) => `${c} × ${t(n)}`).join(", ")),
    h("ul", { class: "list compact" }, marks.slice(0, 60).map((l) => h("li", {}, h("span", { "aria-hidden": "true" }, l.symbol + " "),
      h("span", { class: "grow" }, t(l.name)),
      onPick ? h("button", { type: "button", class: "link-btn", onclick: () => onPick(l) }, `x ${l.x}, z ${l.z}`) : h("code", {}, `x ${l.x}, z ${l.z}`)))));
}
// A map's points of interest: `layer` goes over the map, `controls` (the tick, how loading went and
// the list) under it. The map never waits for them, and when they can't be loaded only this says so,
// with Try again. One for each map shown, kept when the still map becomes the explorable one, which
// calls attach() with where marks go now, and refresh() when it has new land.
function poiLayer(m) {
  const world = poiWorld(m);
  const layer = h("div", { class: "map-layer map-marks" });
  const box = h("input", { type: "checkbox", checked: poiShown.has(world) });
  const status = h("span", { class: "small", role: "status" });
  const listBox = h("div");
  let marks = [], found = null, gen = 0;
  let place = () => {}, onPick = null;
  const placeAll = () => { for (const [l, el] of marks) place(l, el); };
  const clear = () => {
    gen++;  // (a reply on its way is dropped)
    marks = []; found = null;
    layer.replaceChildren(); listBox.replaceChildren(); status.replaceChildren();
  };
  const load = async () => {
    const mine = ++gen;
    fill(status, h("span", { class: "muted" }, "Loading points of interest…"));
    let r;
    try { r = await api(`/api/hub/map/poi?id=${m.id}`); }
    catch (e) {
      if (mine !== gen) return;
      if (e instanceof Unauthorized) { status.replaceChildren(); return; }
      fill(status, h("span", { class: "bad-text" }, "Couldn't load the points of interest."), " ",
        h("button", { type: "button", class: "link-btn", onclick: () => load() }, "Try again"));
      return;
    }
    if (mine !== gen || !box.checked) return;
    status.replaceChildren();
    found = r.landmarks || [];
    marks = found.map((l) => [l, poiMark(l)]);
    layer.replaceChildren(...marks.map(([, el]) => el));
    placeAll();
    fill(listBox, poiList(found, onPick));
  };
  box.addEventListener("change", async () => {
    if (!box.checked) { poiShown.delete(world); clear(); return; }
    if (!poiAllowed.has(world)) {
      box.checked = false;  // (until the question is answered)
      if (!(await ask(POI_WARNING, { ok: "Show Points of Interest", cancel: "Keep Hidden", safe: true }))) return;
      poiAllowed.add(world);
      box.checked = true;
    }
    poiShown.add(world);
    load();
  });
  if (box.checked) load();
  return {
    layer, placeAll,
    controls: h("div", { class: "poi" }, h("div", { class: "row small" },
      h("label", { class: "row" }, box, h("span", {}, "Show Points of Interest")), status), listBox),
    attach(where, pick = null) {
      place = where; onPick = pick;
      placeAll();
      if (found) fill(listBox, poiList(found, onPick));
    },
    refresh() { if (box.checked) load(); },
  };
}

function mapExplorer(m, info, readout, poi) {
  const id = m.id;
  const home = info.spawn ? { x: info.spawn.x, z: info.spawn.z }
    : info.areas.length ? { x: info.areas[0][0], z: info.areas[0][1] } : { x: 0, z: 0 };
  const view = { x: home.x, z: home.z, bpp: 0.5 };  // the block in the middle; blocks a screen pixel
  let state = info;
  const layer = h("div", { class: "map-layer" });
  const spawn = h("span", { class: "map-spawn", title: "Spawn" });
  const status = h("div", { class: "map-status small" });
  const frame = h("div", { class: "map-frame map-live", tabindex: "0", "aria-label": "Map: drag to move, scroll to zoom" }, layer, poi.layer, spawn, status);
  let left = 0, top = 0;  // the block at the frame's top left corner (from the last draw)
  const tiles = new Map();
  let regions = new Set(state.regions.map(([x, z]) => `${x},${z}`));
  const auto = h("input", { type: "checkbox", checked: mapAuto, onchange: () => {
    mapAuto = auto.checked;
    try { localStorage.setItem(MAP_AUTO_KEY, mapAuto ? "on" : "off"); } catch (_) { /* private mode */ }
  } });
  const makeBtn = h("button", { type: "button", class: "btn small" }, "Make this area");
  const size = () => ({ w: frame.clientWidth || 600, hgt: frame.clientHeight || 600 });

  const draw = () => {
    const { w, hgt } = size();
    const level = MAP_LEVELS.reduce((best, l) => (l <= Math.max(1, view.bpp) ? l : best), 1);
    const span = 256 * level;  // blocks a tile covers
    left = view.x - (w / 2) * view.bpp; top = view.z - (hgt / 2) * view.bpp;
    const want = new Set();
    for (let tx = Math.floor(left / span); tx <= Math.floor((left + w * view.bpp) / span); tx++) {
      for (let tz = Math.floor(top / span); tz <= Math.floor((top + hgt * view.bpp) / span); tz++) {
        let any = false;  // only ask for tiles where the world has land files
        for (let rx = Math.floor(tx * span / 512); rx <= Math.floor(((tx + 1) * span - 1) / 512) && !any; rx++)
          for (let rz = Math.floor(tz * span / 512); rz <= Math.floor(((tz + 1) * span - 1) / 512) && !any; rz++)
            any = regions.has(`${rx},${rz}`);
        if (!any) continue;
        const key = `${level}:${tx}:${tz}`;
        want.add(key);
        let img = tiles.get(key);
        if (!img) {
          img = h("img", { alt: "", draggable: "false", class: "map-tile" });
          img.dataset.v = "";
          tiles.set(key, img);
          layer.append(img);
        }
        if (img.dataset.v !== String(state.version)) {
          img.dataset.v = String(state.version);
          img.src = `/api/hub/map/tile?id=${id}&s=${level}&x=${tx}&z=${tz}&v=${state.version}`;
        }
        const px = span / view.bpp;  // (positions set here: the page's CSP allows no inline styles)
        img.style.left = `${(tx * span - left) / view.bpp}px`;
        img.style.top = `${(tz * span - top) / view.bpp}px`;
        img.style.width = img.style.height = `${px}px`;
      }
    }
    for (const [key, img] of tiles) if (!want.has(key)) { img.remove(); tiles.delete(key); }
    if (state.spawn) {
      spawn.classList.remove("hidden");
      spawn.style.left = `${(state.spawn.x - left) / view.bpp}px`;
      spawn.style.top = `${(state.spawn.z - top) / view.bpp}px`;
    } else spawn.classList.add("hidden");
    poi.placeAll();
    const r = visibleRadius();
    makeBtn.disabled = !!(state.job && state.job.state === "running");
    makeBtn.title = tf("About {time} for {n} × {n} blocks", { time: estimate(r), n: Math.round(r * 2) });
  };
  const visibleRadius = () => { const { w, hgt } = size(); return Math.min(1024, Math.max(64, Math.ceil(Math.max(w, hgt) * view.bpp / 2 / 16) * 16)); };
  const chunksFor = (r) => (2 * r / 16 + 1) ** 2;
  const estimate = (r) => {
    const s = Math.round(chunksFor(r) / (state.rate || 60));
    return s < 90 ? tf("{n} seconds", { n: Math.max(5, s) }) : tf("{n} minutes", { n: Math.round(s / 60) });
  };
  // Whether the land in view has all been made (the squares made so far cover it).
  const covered = () => {
    const { w, hgt } = size();
    const pts = [];
    for (let i = 0; i <= 4; i++) for (let j = 0; j <= 4; j++)
      pts.push([view.x + (i / 4 - 0.5) * w * view.bpp, view.z + (j / 4 - 0.5) * hgt * view.bpp]);
    return pts.every(([x, z]) => state.areas.some(([ax, az, r]) => Math.abs(x - ax) <= r && Math.abs(z - az) <= r));
  };

  const make = async (quiet = false) => {
    const r = visibleRadius();
    const secs = chunksFor(r) / (state.rate || 60);
    if (!quiet && secs > 60 && !(await ask(tf("Make {n} × {n} blocks of this world? ", { n: Math.round(r * 2) }) +
      tf("It takes about {x}, and the computer works hard meanwhile (the fans may spin up).", { x: estimate(r) }), { id: "map-make-area", ok: "Make it" }))) return;
    const res = await api("/api/hub/map/explore", { method: "POST", body: { id, x: Math.round(view.x), z: Math.round(view.z), radius: r } })
      .catch((e) => { if (!quiet && !(e instanceof Unauthorized)) toast(e.message, true); return null; });
    if (res) { state = { ...state, job: res }; showStatus(); watch(); }
  };
  makeBtn.addEventListener("click", () => make());

  const showStatus = () => {
    const j = state.job;
    if (j && j.state === "running") {
      fill(status, h("span", {}, `${t(j.step)}${j.progress !== null && j.progress !== undefined ? ` ${Math.round(j.progress * 100)}%` : ""}`),
        h("button", { type: "button", class: "link-btn", onclick: () => api("/api/hub/map/stop", { method: "POST", body: { id } }).catch(() => null) }, "Stop"));
      status.classList.remove("hidden");
    } else if (j && j.state === "failed") {
      fill(status, h("span", { class: "bad-text" }, j.error));
      status.classList.remove("hidden");
    } else status.classList.add("hidden");
  };
  let polling = null;
  const watch = () => {
    if (polling) return;
    polling = setInterval(async () => {
      if (!frame.isConnected) { clearInterval(polling); polling = null; return; }
      const r = await api(`/api/hub/map?id=${id}`).catch(() => null);
      if (!r) return;
      const grew = r.version !== state.version;
      state = r;
      regions = new Set(r.regions.map(([x, z]) => `${x},${z}`));
      showStatus();
      if (grew) { draw(); poi.refresh(); }  // (new land may have new points of interest: asked for only while they're shown)
      if (!r.job || r.job.state !== "running") { clearInterval(polling); polling = null; draw(); }
    }, 1500);
  };

  // Moving and zooming
  let drag = null, autoTimer = null;
  const moved = () => {
    draw();
    clearTimeout(autoTimer);
    autoTimer = setTimeout(() => { if (frame.isConnected && auto.checked && !covered() && !(state.job && state.job.state === "running") && view.bpp <= 4) make(true); }, 900);
  };
  frame.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY }; frame.setPointerCapture(e.pointerId); frame.classList.add("dragging"); });
  frame.addEventListener("pointerup", () => { drag = null; frame.classList.remove("dragging"); });
  frame.addEventListener("pointermove", (e) => {
    const r = frame.getBoundingClientRect();
    const k = frame.clientWidth ? r.width / frame.clientWidth : 1;  // (the page may be zoomed: see Display)
    if (drag) {
      view.x -= (e.clientX - drag.x) / k * view.bpp;
      view.z -= (e.clientY - drag.y) / k * view.bpp;
      drag = { x: e.clientX, y: e.clientY };
      moved();
    }
    const bx = Math.floor(view.x + ((e.clientX - r.left) / k - frame.clientWidth / 2) * view.bpp);
    const bz = Math.floor(view.z + ((e.clientY - r.top) / k - frame.clientHeight / 2) * view.bpp);
    readout.textContent = `x ${bx}, z ${bz}`;
    clearTimeout(frame.biomeTimer);
    frame.biomeTimer = setTimeout(async () => {
      const b = await api(`/api/hub/map/biome?id=${id}&x=${bx}&z=${bz}`).catch(() => null);
      if (b && readout.textContent === `x ${bx}, z ${bz}`) readout.textContent = `x ${bx}, z ${bz} · ${b.made ? (b.biome ? biomeLabel(b.biome) : "") : t("not made yet")}`;
    }, 150);
  });
  const zoom = (factor, cx = null, cy = null) => {
    const { w, hgt } = size();
    const next = Math.min(32, Math.max(0.25, view.bpp * factor));
    if (cx !== null) {  // keep the block under the pointer where it is
      view.x += (cx - w / 2) * (view.bpp - next);
      view.z += (cy - hgt / 2) * (view.bpp - next);
    }
    view.bpp = next;
    moved();
  };
  frame.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = frame.getBoundingClientRect(), k = frame.clientWidth ? r.width / frame.clientWidth : 1;
    zoom(e.deltaY > 0 ? 1.25 : 0.8, (e.clientX - r.left) / k, (e.clientY - r.top) / k);
  }, { passive: false });
  frame.addEventListener("keydown", (e) => {
    const step = 64 * view.bpp;
    const keys = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (keys[e.key]) { e.preventDefault(); view.x += keys[e.key][0]; view.z += keys[e.key][1]; moved(); }
    else if (e.key === "+" || e.key === "=") zoom(0.8);
    else if (e.key === "-") zoom(1.25);
  });
  // (a map taken off the page has a last change of size: then the observer lets go of it)
  const resized = new ResizeObserver(() => { if (frame.isConnected) draw(); else resized.disconnect(); });
  resized.observe(frame);

  const tools = h("div", { class: "row map-tools mt-s" },
    h("button", { type: "button", class: "btn small", title: "Zoom in", "aria-label": "Zoom in", onclick: () => zoom(0.5) }, "+"),
    h("button", { type: "button", class: "btn small", title: "Zoom out", "aria-label": "Zoom out", onclick: () => zoom(2) }, "−"),
    h("button", { type: "button", class: "btn small", onclick: () => { view.x = home.x; view.z = home.z; view.bpp = 0.5; moved(); } }, "⌖ Back to spawn"),
    makeBtn,
    h("label", { class: "row small" }, auto, h("span", {}, "Keep making the map as I move")));
  poi.attach((l, el) => {
    el.style.left = `${(l.x - left) / view.bpp}px`;
    el.style.top = `${(l.z - top) / view.bpp}px`;
  }, (l) => { view.x = l.x; view.z = l.z; view.bpp = 0.5; moved(); frame.focus(); });
  showStatus();
  if (state.job && state.job.state === "running") watch();
  setTimeout(draw, 0);
  return { el: h("div", {}, frame, tools) };
}

function openWorldPanel() {
  const refresh = () => { if (current && current.refresh) current.refresh(); };
  const p = worldPanel({ close: () => { closeBrowser(); refresh(); }, changed: refresh });
  openSidePane(p.el, "World generation", p.stop);
  p.start();
}

function worldPanel(host) {
  const st = setupState;
  const P = st.properties;
  st.previews = st.previews || [];
  const moddable = !!(st.loader && st.loader !== "vanilla");
  const plugins = runsPlugins(st.loader);
  let poll = null, shown = null;

  // --- the world's settings (the same ones as on the World card)
  const seed = h("input", { value: P["level-seed"] || "", maxlength: 64, placeholder: "Random", "aria-label": "Seed",
    oninput: (e) => { P["level-seed"] = e.target.value; }, onchange: () => host.changed() });
  const dice = h("button", { type: "button", class: "btn", title: "A random seed", "aria-label": "A random seed",
    onclick: () => { seed.value = P["level-seed"] = randomSeed(); host.changed(); } }, h("i", { class: "cc-emoji", "aria-hidden": "true" }, "🎲"), ccSvg("dice"));
  const type = h("select", { "aria-label": "World type", onchange: () => { P["level-type"] = type.value; host.changed(); } },
    WORLD_TYPES.map(([v, label]) => h("option", { value: v }, label)));
  type.value = P["level-type"] || "minecraft:normal";
  // Maps are always made with villages, temples and other structures (hidden unless Show Points of
  // Interest is ticked); whether the server's world has them stays on the World card, said here
  // only when it won't.
  const noStructures = P["generate-structures"] === "false" ? h("p", { class: "muted small" },
    "The map is made with villages, temples and other structures; this server's world won't have them (World → Villages, temples and other structures).") : null;
  const size = h("select", { "aria-label": "Map size" }, MAP_SIZES.map(([v, label]) => h("option", { value: String(v) }, label)));
  size.value = String(st.previewSize || 128);
  size.addEventListener("change", () => { st.previewSize = Number(size.value); });
  const go = h("button", { type: "button", class: "btn primary" }, ccText("🗺️ Preview map", "map"));
  const compare = h("button", { type: "button", class: "btn", title: "Maps of 10 random seeds side by side, to pick from" }, "Compare 10 seeds");

  // --- world-generation mods
  const list = h("div", { class: "browse-results" });
  const q = h("input", { type: "search", placeholder: plugins ? "Search world generation plugins…" : "Search world generation mods…", "aria-label": "Search" });
  const inServer = h("span", { class: "grow muted small" });
  let timer;
  const countMods = () => {
    const all = [...st.mods.values()];
    const n = all.filter((m) => m.explicit).length, needed = all.length - n;
    inServer.textContent = !n ? t("No mods yet: the map shows plain Minecraft.")
      : needed ? (plugins ? tf("The map is made with all {n} of the server's plugins and the {needed} they need.", { n, needed })
        : tf("The map is made with all {n} of the server's mods and the {needed} they need.", { n, needed }))
        : plugins ? tf("The map is made with all {n} of the server's plugins.", { n }) : tf("The map is made with all {n} of the server's mods.", { n });
  };
  // A tick changed the server's mods (and perhaps the ones they need): the rows' ticks follow, in place.
  const syncTicks = () => list.querySelectorAll("input[data-mod]").forEach((b) => { b.checked = st.mods.has(b.dataset.mod); });
  // The results keep coming as the list scrolls (pager.js), like the mod browser's.
  const pager = searchPager({
    list,
    url: "/api/hub/browse/search",
    row: (m) => {
      const key = setupModKey(m);
      const box = h("input", { type: "checkbox", checked: st.mods.has(key), "data-mod": key, "aria-label": tf("Use {name}", { name: m.name }), onchange: async (e) => {
        if (e.target.checked) {
          if (!(await confirmEarly([m]))) { e.target.checked = false; return; }
          await setupAddMod(key, m.name, m.channel && m.channel !== "release" ? m.channel : null);
          setupAlsoForFriends(key);
        } else await setupRemoveServerMod(key);
        syncTicks();
        countMods();
        host.changed();
      } });
      return h("label", { class: "result" }, box,
        m.icon ? h("img", { src: m.icon, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
        h("div", { class: "info" }, h("div", { class: "name", translate: "no" }, m.name, " ", channelTag(m.channel)), h("div", { class: "desc", translate: "no" }, m.summary),
          h("a", { class: "small", href: m.url || `https://modrinth.com/mod/${m.slug || m.id}`, target: "_blank", rel: "noopener noreferrer",
            onclick: (e) => e.stopPropagation() }, "About it ↗")));
    },
    empty: () => h("p", { class: "empty" }, "Nothing found for this Minecraft version. Try other words."),
    failed: (e) => !(e instanceof Unauthorized),
  });
  const search = () => {
    if (!moddable) {
      pager.stop();
      fill(list, h("p", { class: "empty" }, "Vanilla servers don't run mods. Pick Fabric, NeoForge, Forge, Quilt or Paper under 1. Server type to add world generation mods."));
      return;
    }
    pager.search({ type: "mod", q: q.value.trim(), source: "modrinth", sort: q.value.trim() ? "relevance" : "downloads",
      category: "worldgen", version: setupModVersion(), loader: st.loader });
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 350); });

  // --- the map
  const right = h("div", { class: "browse-right world-map-pane" });
  const empty = () => h("div", { class: "empty-map" },
    h("h2", {}, "See the world before you make it"),
    h("p", {}, "Pick a seed (empty for a random one) and press Preview map. Craft Conductor makes the world with the server's mods and draws it from above."),
    h("p", { class: "muted small" }, "It takes a minute or two, longer with many mods or a big map. Nothing is installed for the server until you create it."));
  const strip = () => st.galleryDone && st.galleryDone.maps.length && !st.galleryJob ? h("div", { class: "mt" },
    h("button", { type: "button", class: "btn small", onclick: () => gallery(st.galleryDone) }, "← Back to the seeds compared"))
    : st.previews.length > 1 ? h("div", { class: "mt" }, h("h3", {}, "Earlier maps"),
    h("div", { class: "map-strip" }, st.previews.map((m) => h("button", { type: "button", class: "map-thumb" + (shown === m.id ? " selected" : ""),
      title: tf("Seed {seed}", { seed: m.seed }), onclick: () => showMap(m) },
      h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: "" }), h("span", { class: "small" }, m.seed))))) : null;
  const showMap = (m) => {
    shown = m.id;
    const meta = m.map;
    const readout = h("div", { class: "map-readout small" }, "Point at the map to see where it is.");
    const img = h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: tf("Map of seed {seed}", { seed: m.seed }), class: "world-map" });
    const pct = (v) => `${Math.max(0, Math.min(100, v * 100))}%`;
    const spawn = h("span", { class: "map-spawn", title: "Spawn" });
    const inside = (v, o) => v >= o && v < o + meta.size;
    if (meta.spawn && inside(meta.spawn.x, meta.x) && inside(meta.spawn.z, meta.z)) {
      spawn.style.left = pct((meta.spawn.x - meta.x) / meta.size);  // (styles set here: the page's CSP allows no inline ones)
      spawn.style.top = pct((meta.spawn.z - meta.z) / meta.size);
    } else spawn.classList.add("hidden");
    const poi = poiLayer(m);  // (hidden unless asked for: see poiLayer)
    poi.attach((l, el) => {
      el.style.left = pct((l.x - meta.x) / meta.size);
      el.style.top = pct((l.z - meta.z) / meta.size);
    });
    const frame = h("div", { class: "map-frame" }, img, poi.layer, spawn);
    frame.addEventListener("mousemove", (e) => {
      const r = img.getBoundingClientRect();
      const bx = Math.floor(meta.x + (e.clientX - r.left) / r.width * meta.size);
      const bz = Math.floor(meta.z + (e.clientY - r.top) / r.height * meta.size);
      const b = meta.biomes, row = b.grid[(bz >> 4) - b.chunk_z];
      const i = row ? row[(bx >> 4) - b.chunk_x] : -1;
      readout.textContent = `x ${bx}, z ${bz}` + (i >= 0 ? ` · ${biomeLabel(b.names[i])}` : "");
    });
    const same = (P["level-seed"] || "") === m.seed && (P["level-type"] || "minecraft:normal") === m.level_type;
    const typeName = (WORLD_TYPES.find(([v]) => v === m.level_type) || [, m.level_type])[1];
    const biomes = meta.biomes.names.length;
    fill(right,
      h("div", { class: "row" }, h("div", { class: "grow" }, h("h2", {}, tf("Seed {seed}", { seed: m.seed })),
        h("div", { class: "muted small" }, [t(typeName), m.mods.length ? tf("{n} mod(s)", { n: m.mods.length }) : t("no mods"), tf("{n} biome(s) in view", { n: biomes })].join(" · "))),
        same ? h("span", { class: "tag" }, "✓ The server's seed") : h("button", { type: "button", class: "btn primary", onclick: () => {
          seed.value = P["level-seed"] = m.seed; type.value = P["level-type"] = m.level_type;
          host.changed(); toast(tf("The server will use seed {seed}", { seed: m.seed })); showMap(m);
        } }, "Use this seed")),
      frame, poi.controls, readout,
      h("p", { class: "muted small", id: "map-note" }, "North is up; one pixel is one block, around the spawn point (★)."),
      strip());
    // The world is still here (the newest preview): make the map explorable.
    api(`/api/hub/map?id=${m.id}`).then((info) => {
      if (shown !== m.id || !frame.isConnected) return;
      const ex = mapExplorer(m, info, readout, poi);
      frame.replaceWith(ex.el);
      const note = document.getElementById("map-note");
      if (note) note.textContent = t("Drag to move; scroll (or + and −) to zoom. Make this area makes the land in view.");
    }).catch(() => null);
  };
  const showJob = (job) => {
    const bar = h("div", { class: "bar" + (job.progress === null ? " indeterminate" : "") }, h("span", { class: "bar-fill" }));
    if (job.progress !== null) bar.firstChild.style.width = `${Math.round(job.progress * 100)}%`;
    fill(right, h("h2", {}, tf("Seed {seed}", { seed: job.seed })),
      h("div", { class: "row mt-s" }, h("span", { class: "grow" }, job.step, job.progress !== null ? ` ${Math.round(job.progress * 100)}%` : ""),
        h("span", { class: "muted small" }, `${Math.floor(job.elapsed / 60)}:${String(job.elapsed % 60).padStart(2, "0")}`)),
      bar, h("p", { class: "muted small" }, "You can close this and keep setting up the server: the map carries on, and it's here when you come back."),
      strip());
  };
  // --- the seed gallery: 10 random seeds, one after another
  let gpoll = null;
  const gallery = (g) => {
    const cur = g.current;
    const tiles = g.maps.map((m) => h("button", { type: "button", class: "map-thumb gallery-thumb", title: tf("Seed {seed}", { seed: m.seed }), onclick: () => {
      st.previews = [m, ...st.previews.filter((x) => x.id !== m.id)].slice(0, 14); showMap(m); } },
      h("img", { src: `/api/hub/preview/map?id=${m.id}`, alt: tf("Map of seed {seed}", { seed: m.seed }) }),
      h("span", { class: "small" }, m.seed), h("span", { class: "muted small" }, tf("{n} biome(s)", { n: m.map.biomes.names.length }))));
    for (let i = g.maps.length + (cur ? 1 : 0); i < (g.state === "running" ? g.count : 0); i++) tiles.push(h("div", { class: "gallery-wait" }, "…"));
    if (cur) tiles.splice(g.maps.length, 0, h("div", { class: "gallery-wait" }, h("span", { class: "spinner" }),
      h("span", { class: "small" }, `${t(cur.step)}${cur.progress !== null ? ` ${Math.round(cur.progress * 100)}%` : ""}`)));
    fill(right,
      h("div", { class: "row" }, h("h2", { class: "grow" }, "Compare seeds"),
        g.state === "running" ? h("span", { class: "muted small" }, `${Math.min(g.index, g.count)} / ${g.count} · ${Math.floor(g.elapsed / 60)}:${String(g.elapsed % 60).padStart(2, "0")}`) : null),
      g.state === "running" ? h("p", { class: "muted small" }, "Pick one when you see one you like: press it to look closer and use its seed. You can close this panel meanwhile.")
        : g.state === "failed" ? h("div", { class: "notice bad" }, h("strong", {}, "The maps couldn't be made"), h("div", { class: "pre-line" }, g.error))
          : h("p", { class: "muted small" }, g.maps.length ? "Press a map to look closer and use its seed." : "Stopped before the first map."),
      h("div", { class: "gallery-grid" }, tiles),
      g.failed ? h("p", { class: "muted small" }, tf("{failed} map(s) couldn't be made and were skipped.", { failed: g.failed })) : null);
  };
  const watchGallery = () => {
    clearInterval(gpoll);
    compare.textContent = t("Stop comparing");
    compare.onclick = () => api("/api/hub/preview/gallery/cancel", { method: "POST", body: { id: st.galleryJob } }).catch(() => null);
    go.disabled = true;
    const tick = async () => {
      if (!el.isConnected) { clearInterval(gpoll); return; }
      const g = await api(`/api/hub/preview/gallery?id=${st.galleryJob}`).catch(() => null);
      if (!g) { clearInterval(gpoll); st.galleryJob = null; galleryIdle(); return; }
      gallery(g);
      if (g.state !== "running") { clearInterval(gpoll); st.galleryDone = g; st.galleryJob = null; galleryIdle(); }
    };
    tick();
    gpoll = setInterval(tick, 1500);
  };
  const galleryIdle = () => {
    compare.textContent = t("Compare 10 seeds");
    compare.onclick = startGallery;
    go.disabled = false;
  };
  async function startGallery() {
    const times = st.previews.map((m) => m.elapsed).filter((x) => x > 0);
    const each = times.length ? Math.max(30, times.reduce((a, b) => a + b, 0) / times.length) : 90;
    const mins = Math.max(5, Math.round(each * 10 / 60));
    if (!(await ask(tf("Make maps of 10 random seeds? It takes about {mins} minutes (each map is a fresh world), and the computer works hard the whole time: the fans may spin up and games may run slower. You can keep setting up the server meanwhile.", { mins }),
      { id: "seed-gallery", ok: "Make 10 maps" }))) return;
    const body = { loader: st.loader, minecraft: st.minecraft, level_type: type.value, structures: true,
      radius: Number(size.value), mods: [...st.mods].filter(([, m]) => m.explicit).map(([k]) => k), channels: earlyChannels(), datapacks: setupDatapacks(), count: 10 };
    const r = await act(() => api("/api/hub/preview/gallery", { method: "POST", body }), null);
    if (!r) return;
    st.galleryJob = r.id;
    watchGallery();
  }
  galleryIdle();

  const running = () => {
    compare.disabled = true;
    go.textContent = t("Stop");
    go.classList.remove("primary");
    go.onclick = async () => { if (st.previewJob) await api("/api/hub/preview/cancel", { method: "POST", body: { id: st.previewJob } }).catch(() => null); };
  };
  const idle = () => {
    compare.disabled = false;
    go.textContent = t("🗺️ Preview map");
    go.classList.add("primary");
    go.onclick = start;
  };
  const watch = () => {
    clearInterval(poll);
    running();
    const tick = async () => {
      if (!el.isConnected) { clearInterval(poll); return; }  // (the panel was closed; the map carries on)
      const job = await api(`/api/hub/preview?id=${st.previewJob}`).catch(() => null);
      if (!job) { clearInterval(poll); st.previewJob = null; idle(); return; }
      if (job.state === "running") { showJob(job); return; }
      clearInterval(poll);
      st.previewJob = null;
      idle();
      if (job.state === "done") { st.previews = [job, ...st.previews.filter((m) => m.id !== job.id)].slice(0, 12); showMap(job); }
      else if (job.state === "failed") fill(right, h("div", { class: "notice bad" }, h("strong", {}, "The map couldn't be made"), h("div", { class: "pre-line" }, job.error)), strip());
      else fill(right, empty(), strip());
    };
    tick();
    poll = setInterval(tick, 1000);
  };
  async function start() {
    const body = { loader: st.loader, minecraft: st.minecraft, seed: seed.value.trim(), level_type: type.value, structures: true,
      radius: Number(size.value), mods: [...st.mods].filter(([, m]) => m.explicit).map(([k]) => k), channels: earlyChannels(), datapacks: setupDatapacks() };
    const r = await act(() => api("/api/hub/preview", { method: "POST", body }), null);
    if (!r) return;
    st.previewJob = r.id;
    if (!seed.value.trim()) toast(tf("A random seed: {seed}", { seed: r.seed }));
    watch();
  }
  idle();

  const el = h("div", { class: "browse" },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, "World generation"),
          st.loader ? h("span", { class: "tag" }, st.loader) : null,
          h("button", { class: "btn ghost small", onclick: () => host.close() }, "Close")),
        h("label", {}, "Seed", h("div", { class: "row" }, seed, dice)),
        h("div", { class: "row" }, type, size),
        noStructures,
        h("div", { class: "row" }, go, compare),
        h("h3", { class: "mt-s" }, plugins ? "World generation plugins" : "World generation mods"),
        moddable ? q : null),
      list,
      h("div", { class: "browse-footer" }, inServer)),
    right);
  return { el, start: () => {
    if (!st.loader) { fill(right, h("div", { class: "notice warn" }, "Pick a server type first (1. Server type)."));  go.disabled = true; }
    else if (st.previewJob) watch();
    else if (st.galleryJob) watchGallery();
    else if (st.galleryDone && st.galleryDone.maps.length) gallery(st.galleryDone);
    else if (st.previews.length) showMap(st.previews[0]);
    else fill(right, empty());
    search();
    countMods();
  }, stop: () => pager.stop() };
}

function browserPanel(params, host) {
  const kind = params.get("type") === "modpack" ? "modpack" : "mod";
  const target = params.get("target") || "setup";
  const loader = params.get("loader") || "";
  const noun = runsPlugins(loader) ? "plugin" : kind;
  const byNoun = (mod, modpack, plugin) => ({ mod, modpack, plugin })[noun];  // (whole sentences: a word put into one doesn't translate)
  const forPlayers = params.get("side") === "client";  // the Friends page: mods for players' computers
  // One mod list: every mod in one search, each saying where it goes (Server, Players, Both).
  const anySide = kind === "mod" && !forPlayers;
  const base = target === "setup" ? "/api/hub/browse" : `/api/servers/${encodeURIComponent(target)}/browse`;
  const st = { q: "", source: "modrinth", sort: "relevance", category: "", env: "", version: params.get("version") || "",
    selected: new Map(), active: null, early: false, hidden: 0, earlyHidden: 0, addedHidden: 0 };
  // Mods already on the server or in friends' mods ("source:id" or "source:slug"): left out of the results.
  let added = new Set();
  const isAdded = (m) => added.has(`${m.source}:${m.id}`) || (!!m.slug && added.has(`${m.source}:${m.slug}`));
  const loadAdded = async () => {
    if (kind !== "mod") return;
    if (target === "setup") { added = setupAddedKeys(); return; }
    const r = await api(`/api/servers/${encodeURIComponent(target)}/browse/added`).catch(() => null);
    added = new Set((r && r.keys) || []);
  };
  const earlyBox = h("input", { type: "checkbox", onchange: (e) => { st.early = e.target.checked; search(); } });
  const earlyRow = kind === "mod" && !forPlayers ? h("label", { class: "row small early-opt", title: EARLY_WARNING }, earlyBox,
    h("span", {}, "Also show mods with only alpha/beta builds (less stable)")) : null;
  const list = h("div", { class: "browse-results" });
  const details = h("div", { class: "browse-right" }, h("p", { class: "empty" }, byNoun(t("Pick a mod on the left to read about it here."), t("Pick a modpack on the left to read about it here."), t("Pick a plugin on the left to read about it here."))));
  const count = h("span", { class: "grow muted small" });
  const addBtn = h("button", { class: "btn primary" + (kind === "modpack" ? " hidden" : ""), disabled: true }, byNoun(t("Add selected mods"), t("Add selected modpacks"), t("Add selected plugins")));
  guardLeave(addBtn, () => st.selected.size > 0);  // picked, not added yet
  const q = h("input", { type: "search", placeholder: byNoun(t("Search mods…"), t("Search modpacks…"), t("Search plugins…")), "aria-label": "Search" });
  const sort = h("select", { "aria-label": "Sort by" }, [["relevance", "Best match"], ["downloads", "Most downloaded"],
    ["follows", "Most followed"], ["newest", "Newest"], ["updated", "Recently updated"]].map(([v, l]) => h("option", { value: v }, l)));
  const source = h("select", { "aria-label": "Source" }, h("option", { value: "modrinth" }, "Modrinth"),
    (kind === "mod" || kind === "modpack") && noun !== "plugin" && !forPlayers ? h("option", { value: "curseforge" }, "CurseForge") : null,
    kind === "mod" && noun === "plugin" && !forPlayers ? h("option", { value: "hangar" }, "Hangar (PaperMC)") : null);
  // Modrinth's environment tags: where each mod runs (every mod, or one side's).
  const envSel = kind === "mod" && noun !== "plugin" ? h("select", { "aria-label": "Runs on", title: "Where the mods run (Modrinth's environment tags)" },
    forPlayers ? [["", "Client-side and both"], ["only", "Client-side only"], ["both", "Both (client and server)"]].map(([v, l]) => h("option", { value: v }, l))
      : [["", "All sides"], ["server", "Server only"], ["players", "Players only"], ["both", "Both"]].map(([v, l]) => h("option", { value: v }, l))) : null;
  // Where it will go once added; CurseForge doesn't say (a guess: Both).
  const envTag = (m) => kind !== "mod" || noun === "plugin" ? null
    : m.environment ? sideTag({ server: "server", client: "players", both: "both" }[m.environment] || "both")
      : m.source === "curseforge" ? sideTag("both", { guessed: true }) : null;
  let cfKey = null;  // whether a CurseForge API key is set (asked once)
  const category = h("select", { "aria-label": "Category" }, h("option", { value: "" }, "All categories"));
  const version = h("input", { value: st.version, placeholder: "Any version", "aria-label": "Minecraft version", class: "narrow" });
  let timer;

  const fmtNum = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n);
  // What a ticked mod brings along (the page adds those too).
  const needs = async (m) => {
    if (m.source !== "modrinth" || m.deps || forPlayers || m.environment === "client") return;
    const reqBase = target === "setup" ? "/api/hub/mods/requires" : `/api/servers/${encodeURIComponent(target)}/mods/requires`;
    const p = new URLSearchParams({ id: m.id });
    if (m.channel && m.channel !== "release") p.set("channel", m.channel);
    if (target === "setup" && loader) p.set("loader", loader);
    if (st.version || target === "setup") p.set("version", st.version);
    const r = await api(`${reqBase}?${p}`).catch(() => null);
    if (!r) return;
    m.deps = r.deps.map((d) => d.name);
    m.bad = r.compatible ? "" : r.reason;
    updateFooter();
  };
  const updateFooter = () => {
    const n = st.selected.size;
    const extra = [...new Set([...st.selected.values()].flatMap((m) => m.deps || []))];
    const bad = [...st.selected.values()].filter((m) => m.bad);
    count.textContent = kind === "modpack" ? (st.active ? "" : t("Pick a modpack to see its versions."))
      : n ? tf("{n} selected: {names}", { n, names: [...st.selected.values()].map((m) => m.name).slice(0, 3).join(", ") + (n > 3 ? "…" : "") }) +
        (extra.length ? " · " + tf("also adds {names} (needed)", { names: extra.join(", ") }) : "") + (bad.length ? ` · ⚠ ${bad.map((m) => t(m.bad)).join("; ")}` : "")
        : byNoun(t("Tick the mods you want."), t("Tick the modpacks you want."), t("Tick the plugins you want."));
    addBtn.disabled = kind === "modpack" ? true : n === 0;
  };
  // CurseForge only answers apps with an API key (free); explain and take one here (it's the owner's to add).
  const keyPanel = () => {
    if (!isOwner()) {
      fill(list, h("div", { class: "notice" }, h("strong", {}, "CurseForge needs an API key"),
        h("p", { class: "small" }, "Only the owner of this Craft Conductor can add one: ask them to do it in Craft Conductor settings, under Connections.")));
      return;
    }
    const input = h("input", { type: "password", placeholder: "Paste your CurseForge API key", autocomplete: "off", "aria-label": "CurseForge API key" });
    const empty = h("p", { class: "error", role: "alert" });
    const save = h("button", { class: "btn primary", onclick: async () => {
      empty.textContent = input.value.trim() ? "" : t("Paste your CurseForge API key first.");  // (sent empty, it removes a saved one: #762)
      if (empty.textContent) { input.focus(); return; }
      save.disabled = true;
      try {
        await api("/api/hub/curseforge", { method: "POST", body: { key: input.value } });
        cfKey = true;
        toast("CurseForge key saved. It works for all your servers.");
        loadCategories();
        search();
      } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); save.disabled = false; }
    } }, "Save key");
    fill(list, h("div", { class: "notice key-panel" },
      h("strong", {}, "CurseForge needs an API key"),
      h("p", { class: "small" }, "CurseForge only lets apps search it with a key. It's free and takes a minute:"),
      h("ol", { class: "small" },
        h("li", {}, "Open ", h("a", { href: "https://console.curseforge.com/", target: "_blank", rel: "noopener noreferrer" }, "console.curseforge.com ↗"), " and sign in (a CurseForge or Google account works)."),
        h("li", {}, "Go to ", h("strong", {}, "API keys"), " and copy your key."),
        h("li", {}, "Paste it here. Craft Conductor checks it with CurseForge and keeps it in Craft Conductor settings.")),
      h("div", { class: "row" }, input, save), empty));
  };
  // The results keep coming as the list scrolls (pager.js): each change of words or filters
  // starts again from the first page.
  const query = () => {
    const p = new URLSearchParams({ type: kind, q: st.q, source: st.source, sort: st.sort });
    if (st.category) p.set("category", st.category);
    if (st.early) p.set("early", "1");
    if (forPlayers) p.set("side", "client");
    else if (anySide && noun !== "plugin") p.set("side", "any");
    if (st.env && st.source === "modrinth") p.set("env", st.env);
    p.set("version", st.version);
    if (loader) p.set("loader", loader);
    return p;
  };
  const pager = searchPager({
    list,
    url: `${base}/search`,
    row: (m) => resultRow(m),
    leaveOut: isAdded,
    empty: () => h("p", { class: "empty" }, "Nothing found. Try other words or fewer filters."),
    onPage: (r, first) => {
      st.hidden = (first ? 0 : st.hidden) + (r.hidden || 0);
      st.earlyHidden = (first ? 0 : st.earlyHidden) + (r.early_hidden || 0);
      st.addedHidden = (first ? 0 : st.addedHidden) + (r.left_out || 0);
      hiddenNote();
    },
    failed: (e) => !(e instanceof Unauthorized),
  });
  // Whether CurseForge can be searched. The key itself is the owner's to ask about: anyone else asks which sites work (with the
  // categories; Hangar's are known without asking the site, #768).
  const hasKey = () => isOwner() ? api("/api/hub/curseforge").then((r) => r.set, () => false)
    : api(`${base}/categories?type=${kind}&source=hangar`).then((r) => r.sources.includes("curseforge"), () => true);  // (no answer: the search says why)
  const search = async () => {
    if (st.source === "curseforge") {
      if (cfKey === null || (!cfKey && !isOwner())) cfKey = await hasKey();  // (the owner may add one meanwhile)
      if (!cfKey) { pager.stop(); keyPanel(); updateFooter(); return; }
    }
    st.hidden = st.earlyHidden = st.addedHidden = 0;
    pager.search(query());
    updateFooter();
  };
  // Search results the chosen version can't run, and mods already added, are left out; say so
  // (counting every batch).
  const hiddenNote = () => {
    const where = `${loader ? loader + " " : ""}Minecraft ${st.version}`;
    const builds = st.version && (st.hidden || st.earlyHidden);
    pager.head.replaceChildren(...(builds || st.addedHidden ? [h("p", { class: "muted small hidden-note" },
      st.addedHidden ? tf("{addedHidden} already added, hidden. ", { addedHidden: st.addedHidden }) : "",
      builds && st.hidden ? tf("{hidden} result(s) hidden: no build for {where}. ", { hidden: st.hidden, where }) : "",
      builds && st.earlyHidden ? [tf(st.earlyHidden === 1 ? "{n} only has alpha/beta builds. " : "{n} only have alpha/beta builds. ", { n: st.earlyHidden }),
        h("button", { class: "link-btn", onclick: () => { earlyBox.checked = st.early = true; search(); } }, "Show them")] : null)] : []));
  };
  const resultRow = (m) => {
    const key = `${m.source}:${m.id}`;
    const box = kind === "mod" ? h("input", { type: "checkbox", checked: st.selected.has(key), "aria-label": tf("Select {name}", { name: m.name }),
      onclick: (e) => e.stopPropagation(),
      onchange: (e) => { if (e.target.checked) { st.selected.set(key, m); needs(m); } else st.selected.delete(key); updateFooter(); } }) : null;
    return h("div", { class: "result" + (st.active === key ? " active" : ""), tabindex: "0", role: "button",
      onclick: () => showDetails(m), onkeydown: (e) => { if (e.key === "Enter") showDetails(m); } },
      box || h("span"),
      m.icon ? h("img", { src: m.icon, alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
      h("div", { class: "info" },
        h("div", { class: "name", translate: "no" }, m.name, m.author ? h("span", { class: "muted small" }, tf(" by {author}", { author: m.author })) : null, " ", channelTag(m.channel), " ", envTag(m)),
        h("div", { class: "desc", translate: "no" }, m.summary),
        h("div", { class: "muted small" }, `⬇ ${fmtNum(m.downloads)}`, m.follows ? ` · ♥ ${fmtNum(m.follows)}` : "",
          m.updated ? tf(" · updated {date}", { date: new Date(m.updated).toLocaleDateString() }) : "")));
  };
  // A row's tick and highlight, changed in place (the list isn't drawn again).
  const tick = (key) => {
    const box = pager.el(key) && pager.el(key).querySelector("input[type=checkbox]");
    if (box) box.checked = st.selected.has(key);
  };
  const highlight = (key) => {
    list.querySelectorAll(".result.active").forEach((el) => el.classList.remove("active"));
    if (pager.el(key)) pager.el(key).classList.add("active");
  };
  const showDetails = async (m) => {
    st.active = `${m.source}:${m.id}`;
    highlight(st.active);
    el.classList.add("showing");  // (a phone: the mod's page over the list)
    fill(details, toList(), h("p", { class: "empty" }, tf("Loading {name}…", { name: m.name })));
    const p = await api(`${base}/project?source=${m.source}&id=${encodeURIComponent(m.id)}`).catch((e) => { toast(e.message, true); return null; });
    if (!p || st.active !== `${m.source}:${m.id}`) return;
    const key = `${p.source}:${p.id}`;
    const pick = kind === "mod" ? h("button", { class: "btn" + (st.selected.has(key) ? "" : " primary"), onclick: () => {
      if (st.selected.has(key)) st.selected.delete(key); else { st.selected.set(key, m); needs(m); }
      st.picked();
      tick(key); updateFooter();
    } }, st.selected.has(key) ? "✓ Selected" : "Select") : null;
    st.picked = () => {
      if (!pick) return;
      pick.classList.toggle("primary", !st.selected.has(key));
      pick.textContent = t(st.selected.has(key) ? "✓ Selected" : "Select");
    };
    const versionSel = kind === "modpack" && p.versions.length ? h("select", { "aria-label": "Modpack version" },
      p.versions.map((v) => h("option", { value: v.id, translate: "no" }, `${v.name} · Minecraft ${v.minecraft.join(", ")} · ${v.loaders.join(", ")}`))) : null;
    // The pack is read (downloaded, its mods looked up) while the browser stays open, which takes
    // a while for a big one; setup comes back once it's loaded, with the pack's own loader and
    // Minecraft version (a CurseForge file's tags often leave the loader out: RLCraft doesn't say Forge).
    const usePack = kind === "modpack" ? h("button", { class: "btn primary", disabled: !versionSel, onclick: async () => {
      const v = p.versions.find((x) => x.id === versionSel.value);
      usePack.disabled = versionSel.disabled = true;
      usePack.textContent = t("Loading modpack…");
      toast(tf("Loading {name}: please wait until the modpack is loaded", { name: p.name }));
      const info = await api(`/api/hub/modpack/preview?version=${encodeURIComponent(v.id)}`).catch((err) => {
        if (!(err instanceof Unauthorized)) toast(err.message, true);
        return null;
      });
      usePack.disabled = versionSel.disabled = false;
      usePack.textContent = t("Use this modpack");
      if (!info || !usePack.isConnected) return;  // (failed, or another pack was opened meanwhile)
      const tagged = v.loaders.find((l) => ["fabric", "neoforge", "forge", "quilt"].includes(l));
      const pack = { project: p.id, source: p.source, version_id: v.id, name: p.name, version: v.name, icon: p.icon,
        minecraft: info.minecraft || v.minecraft[0] || "", loader: info.loader || tagged || "vanilla" };
      if (params.get("card") && setupState.presetName) presetMods([]);  // (Quick start's own card for one: the card before it doesn't count)
      if (host) host.pickPack(pack, info);
      else {
        setupChoosePack(pack);
        Object.assign(setupState, { loader: pack.loader, minecraft: pack.minecraft });
        loadSetupModpack(pack, info);
        location.hash = "#new";
      }
    } }, "Use this modpack") : null;
    fill(details, toList(),
      h("div", { class: "browse-head" },
        p.icon ? h("img", { src: p.icon, alt: "", referrerpolicy: "no-referrer" }) : h("div", { class: "noicon" }),
        h("div", { class: "grow" }, h("h2", { translate: "no" }, p.name), h("div", { class: "muted", translate: "no" }, p.summary),
          h("div", { class: "muted small" }, `⬇ ${fmtNum(p.downloads)}`, p.follows ? ` · ♥ ${fmtNum(p.follows)}` : "",
            p.license ? ` · ${p.license}` : "", p.updated ? tf(" · updated {date}", { date: new Date(p.updated).toLocaleDateString() }) : "")),
        h("div", { class: "row" }, pick,
          h("a", { class: "btn ghost", href: p.url, target: "_blank", rel: "noopener noreferrer" }, tf("Open on {site} ↗", { site: { curseforge: "CurseForge", hangar: "Hangar" }[p.source] || "Modrinth" })))),
      kind === "modpack" ? h("div", { class: "card mt-s" }, h("label", {}, "Version", versionSel || h("p", { class: "empty" }, "No versions.")),
        h("p", { class: "muted small" }, t("The new server is set up with this pack's Minecraft version, mod loader, server mods and configs, and stays on that Minecraft version.") +
          (p.source === "curseforge" ? " " + t("CurseForge packs don't say which mods are only for players: when the author publishes a server pack, the mods it leaves out go in your friends' download instead.") : "")),
        h("div", { class: "row mt-s" }, usePack)) : null,
      p.categories.length ? h("div", { class: "mt-s" }, p.categories.map((c) => h("span", { class: "tag", translate: "no" }, categoryText(c)))) : null,
      p.gallery.length ? h("div", { class: "gallery mt" }, p.gallery.map((g) => h("a", { href: g.url, target: "_blank", rel: "noopener noreferrer" },
        h("img", { src: g.url, alt: g.title || "", loading: "lazy", referrerpolicy: "no-referrer" })))) : null,
      Object.keys(p.links).length ? h("div", { class: "row mt-s small" }, Object.entries(p.links).map(([k, v]) =>
        h("a", { href: v, target: "_blank", rel: "noopener noreferrer", translate: "no" }, PROJECT_LINKS[k] ? t(PROJECT_LINKS[k]) : k + " ↗"))) : null,
      h("div", { class: "mt" }, richText(p.body, p.body_format)));
    details.scrollTop = 0;
  };

  addBtn.addEventListener("click", async () => {
    const mods = [...st.selected.values()].map((m) => ({ source: m.source, id: m.id, slug: m.slug, name: m.name,
      environment: m.environment, channel: m.channel && m.channel !== "release" ? m.channel : null }));
    if (!(await confirmEarly(mods))) return;
    if (forPlayers && target === "setup") {  // a new server: kept with the setup form until it's created
      for (const m of mods) {
        const key = m.slug || m.id;
        setupState.clientMods.set(key, m.name);
        setupState.clientMeta.set(key, { channel: m.channel, environment: m.environment });
      }
      setupState.friends = true;
      toast(tf("Added {x} to your friends' download", { x: mods.map((m) => m.name).join(", ") }));
      // The ones that also run on the server go in the server's mods too, with what they need.
      for (const m of mods.filter((x) => x.environment === "both" && !setupHasServerMod(setupModKey(x)))) {
        const needs = await setupAddAlsoOnServer(setupModKey(m), m.name, m.channel);
        toast(alsoOnServerMessage(m.name, needs));
      }
      if (host) host.changed(); else location.hash = "#new";
      return;
    }
    if (forPlayers) {  // extras in the friends' download (their dependencies come along there)
      const cur = await api(`/api/servers/${encodeURIComponent(target)}/client`).catch(() => null);
      if (!cur) return;
      const r = await act(() => api(`/api/servers/${encodeURIComponent(target)}/client`, { method: "POST",
        body: { mods: [...new Set([...cur.mods, ...mods.map((m) => m.slug || m.id)])], was: cur.mods,
          // (early builds agreed to here hold for the friends' download and the server's copy too, #165)
          channels: Object.fromEntries(mods.filter((m) => m.channel && m.channel !== "release").map((m) => [m.slug || m.id, m.channel])) } }),
        tf("Added {x} for players", { x: mods.map((m) => m.name).join(", ") }));
      if (r) announceAlsoOnServer(r);
      if (r && host) host.changed();
      return;
    }
    if (target === "setup") {
      if (host) { host.addMods(mods); return; }
      setupAddFromBrowser(mods);
      location.hash = "#new";
      return;
    }
    let r = await act(() => api(`/api/servers/${encodeURIComponent(target)}/mods/add-many`, { method: "POST", body: { mods } }));
    if (!r) return;
    r = await addManyEarly(target, mods, r);
    // (each reason once, after all of its mods: a pop-up is short, and has to name each of them, #835)
    const reasons = new Map();
    for (const x of r.skipped) reasons.set(x.reason, [...(reasons.get(x.reason) || []), x.name]);
    toast(tf("Added {n} mod(s)", { n: r.added.length }) + (r.skipped.length ? "; " + tf("skipped {mods}", {
      mods: [...reasons].map(([reason, names]) => `${names.join(", ")} (${t(reason)})`).join(", ") }) : ""), r.skipped.length > 0);
    if ((r.players || []).length) toast(`${listNames(r.players)}: ${t("Players")}. ${t("Only players' computers run it: it's in friends' download.")}`);
    announceForPlayers(r);
    const later = new Set(r.skipped.filter((x) => x.later).map((x) => x.name));  // (its site gave no answer)
    for (const [key, m] of [...st.selected.entries()]) {  // the ones added leave the list (still open on its own page)
      if (!r.added.includes(m.name) && later.has(m.name)) continue;
      st.selected.delete(key);
      if (!r.added.includes(m.name)) { tick(key); continue; }
      added.add(key);
      if (pager.el(key)) { pager.el(key).remove(); st.addedHidden++; }
    }
    updateFooter();
    if (st.picked) st.picked();
    hiddenNote();
    if (host) host.changed(st.selected.size > 0);  // (still ticked: Add takes them once the site answers)
  });
  q.addEventListener("input", () => { st.q = q.value.trim(); clearTimeout(timer); timer = setTimeout(() => search(), 350); });
  sort.addEventListener("change", () => { st.sort = sort.value; search(); });
  source.addEventListener("change", () => {
    st.source = source.value; st.category = "";
    if (envSel) envSel.classList.toggle("hidden", st.source !== "modrinth");  // CurseForge has no such tags
    loadCategories(); search();
  });
  category.addEventListener("change", () => { st.category = category.value; search(); });
  if (envSel) envSel.addEventListener("change", () => { st.env = envSel.value; search(); });
  version.addEventListener("change", () => { st.version = version.value.trim(); search(); });
  const loadCategories = async () => {
    const r = await api(`${base}/categories?type=${kind}&source=${st.source}`).catch(() => null);
    fill(category, h("option", { value: "" }, "All categories"), r ? r.categories.map((c) => h("option", { value: c.id, translate: "no" }, categoryText(c.name))) : []);
  };

  // On a phone the results get the screen (#331): the filters other than the search fold into Filters, the
  // Add selected bar stays at the bottom, and a mod's page opens over the list (Back to the list).
  const phoneWide = window.matchMedia("(max-width: 760px)");
  const filters = h("details", { class: "browse-more", open: !phoneWide.matches }, h("summary", {}, "Filters"),
    h("div", { class: "browse-more-rows" },
      h("div", { class: "row" }, source, sort),
      envSel ? h("div", { class: "row" }, envSel) : null,
      h("div", { class: "row" }, category, version),
      earlyRow));
  phoneWide.addEventListener("change", () => { if (filters.isConnected && !phoneWide.matches) filters.open = true; });
  const el = h("div", { class: "browse mod-browser" },
    h("div", { class: "browse-left" },
      h("div", { class: "browse-filters" },
        h("div", { class: "row" }, h("strong", { class: "grow" }, forPlayers ? "Mods for players" : { modpack: "Modpacks", plugin: "Plugins", mod: "Mods" }[noun]),
          loader ? h("span", { class: "tag" }, loader) : null,
          host ? null : h("a", { class: "btn ghost small", href: target === "setup" ? "#new" : `#s/${target}/mods` }, "Back")),  // (in a side pane: its "Back to …" bar)
        q,
        filters),
      list,
      h("div", { class: "browse-footer" }, count, addBtn)),
    details);
  const toList = () => h("button", { type: "button", class: "btn small browse-back", onclick: () => {
    el.classList.remove("showing");
    const active = list.querySelector(".result.active");
    if (active) active.focus();
  } }, "← Back to the list");
  return { el, start: () => { q.focus(); loadCategories(); loadAdded().then(search); }, stop: () => pager.stop() };
}

// ------------------------------------------------------------ advanced settings
// Every other server.properties setting, grouped; edits `values` (key -> string) in place.
const WORLD_CARD_PROPS = ["level-seed", "level-type", "generate-structures", "hardcore"];
// `off`: the ones that can't be changed now, each with why (key -> text): greyed out, and saying so.
function propsEditor(schema, values, off = {}) {
  const pretty = (c) => c.replace(/^minecraft:/, "").replace(/_/g, " ").replace(/^./, (x) => x.toUpperCase());
  const choice = (c) => (WORLD_TYPES.find(([v]) => v === c) || [c, pretty(c)])[1];  // (a world type by its name, as on New server)
  const field = (p) => {
    const set = (v) => { values[p.key] = String(v); };
    const why = off[p.key], help = why || p.help;
    const hint = help ? h("span", { class: "muted small" }, help) : null;
    if (p.kind === "bool") {
      const box = h("input", { type: "checkbox", checked: values[p.key] === "true", disabled: !!why, onchange: (e) => set(e.target.checked) });
      box.indeterminate = !!why && values[p.key] === undefined;  // (not known: neither on nor off)
      return h("label", { class: "row prop-bool" }, box,
        h("span", {}, why ? h("span", { class: "not-yours" }, p.label) : p.label, hint ? h("br") : null, hint));
    }
    let input;
    if (p.kind === "int") input = h("input", { type: "number", min: p.min, max: p.max, value: values[p.key], oninput: (e) => set(e.target.value) });
    else if (p.kind === "choice") {
      input = h("select", { onchange: (e) => set(e.target.value) }, p.choices.map((c) => h("option", { value: c }, choice(c))));
      input.value = values[p.key];
    } else input = h("input", { value: values[p.key], maxlength: p.max_len || null, oninput: (e) => set(e.target.value) });
    return h("label", {}, p.label, input, hint);
  };
  const groups = [...new Set(schema.map((p) => p.group))];
  return h("div", { class: "props" }, groups.map((g) => h("fieldset", {},
    h("legend", {}, g), h("div", { class: "grid" }, schema.filter((p) => p.group === g).map(field)))));
}
const GONE_SETTING = "Does nothing any more in this Minecraft version.";
const goneSettings = (minecraft) => minecraftSince(minecraft, [1, 21, 2]) ? { "spawn-animals": GONE_SETTING, "spawn-npcs": GONE_SETTING } : {};
// Whether a Minecraft version (as on New server: "latest" too) is this release or newer.
function minecraftSince(version, release) {
  const m = /^(\d+)\.(\d+)(?:\.(\d+))?/.exec(version || "");
  if (!m) return version === "latest";
  const v = [m[1], m[2], m[3] || 0].map(Number), i = v.findIndex((x, n) => x !== release[n]);
  return i < 0 || v[i] > release[i];
}
// Only the settings that differ from `base`, so untouched ones keep Minecraft's own defaults.
function changedProps(values, base) {
  return Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== base[k]));
}
