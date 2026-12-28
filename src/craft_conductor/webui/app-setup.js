"use strict";
// The control panel: making a server: the choices. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------- setup
// Kept outside the view so choices survive re-renders and a failed attempt.
// The setup form's choices. One form at a time: `target` is what it's filling in ("new", or a
// server's id), and it starts fresh when that changes, so a new server never inherits the
// choices of the last one set up.
const freshSetup = () => ({ target: null, setupTab: "quick", presetName: null, friends: true, reach: "playit", loader: null, minecraft: "latest", mods: new Map(), motd: "A Minecraft server",
  properties: null, advancedOpen: false, max_players: 20, difficulty: "normal", gamemode: "survival", port: 25565, portChosen: false, portTyped: false, memory_gb: null,
  network_access: null, accept_eula: false, submitted: false, prefilled: false, modpack: null, localMods: [], world: null, showBetas: false,
  aikar: false, clientMods: new Map(), clientMeta: new Map(), clientLocal: [], companionsSeen: new Set(),  // friends' download: slug -> name; staged files
  hand: [], handKey: "", handError: "", handCheck: null, handGot: new Map(),  // mods to download by hand: the files; filename -> staging id
  handPlaces: null, handOnce: null, handClicked: new Set(), handWrong: new Map(), handTold: new Set(), handAsk: false, handBusy: null, handShown: "",  // ...found where they were saved
  pins: new Map(), fileCheck: null, fileCheckFor: "" });  // held versions (the mod's own key -> {version, number, minecraft}); the file check
const setupState = freshSetup();
function resetSetup() {
  const keep = { friendsFor: setupState.friendsFor, remoteAfterCreate: setupState.remoteAfterCreate };
  for (const k of Object.keys(setupState)) delete setupState[k];
  Object.assign(setupState, freshSetup(), keep);
}

// A mod picked in setup brings the mods it needs along (marked "needed by ..."). Entries:
// key -> { name, required, explicit (picked by you), by: Set(keys of mods that need it), bad }.
// Removing a mod removes the dependencies nothing else needs; removing a dependency removes
// the mods that need it (after asking).
const setupModKey = (m) => (m.source === "curseforge" ? `curseforge:${m.id}` : m.slug || m.id);
function setupChanged() { if (setupState.onChange) setupState.onChange(); setupScheduleCheck(); }
const earlyChannels = () => Object.fromEntries([...setupState.mods].filter(([, m]) => m.channel).map(([k, m]) => [k, m.channel]));
// What the new server is made with: the early builds agreed to for the mods picked, the players' too (#585).
const setupModChannels = () => Object.fromEntries([
  ...[...setupState.clientMods.keys()].map((k) => [k, (setupState.clientMeta.get(k) || {}).channel]),
  ...[...setupState.mods].filter(([, m]) => m.explicit).map(([k, m]) => [k, m.channel]),
].filter(([, c]) => c && c !== "release"));
// The mods picked to use as their datapack build (in the world, not the mods folder).
const setupDatapacks = () => [...setupState.mods].filter(([, m]) => m.explicit && m.datapack).map(([k]) => k);
// A world from a newer Minecraft than the server's (#233): its version, or null. Releases only (26.2, 1.21.1).
function setupWorldNewer() {
  const st = setupState, world = st.world && st.world.version, server = setupModVersion();
  const key = (v) => /^\d{1,3}(\.\d{1,3}){1,2}$/.test(v || "") ? v.split(".").map(Number) : null;
  const a = key(world), b = key(server);
  if (!a || !b) return null;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0) ? world : null;
  }
  return null;
}
function setupModVersion() {
  const st = setupState;
  return st.minecraft === "latest" ? (st.newest || "") : st.minecraft;
}
// The mods a world to import was played with (its level.dat's data packs, world.py) that this server won't
// have: none at all on a server type without mods, else those not among the mods chosen (#234).
function setupWorldModsMissing(hasMods) {
  const st = setupState;
  const worldMods = (st.world && st.world.mods) || [];
  if (!worldMods.length) return [];
  if (!hasMods) return worldMods;
  const plain = (x) => String(x || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const have = new Set();
  for (const [key, m] of st.mods) {
    for (const x of [key.replace(/^curseforge:/, ""), m.name, m.slug]) if (x) have.add(plain(x));
  }
  if (have.has("fabricapi")) have.add("fabric");  // (Fabric API's own data is named "fabric")
  // (a mod's parts are named after it: Fabric API's "fabric-convention-tags-v2")
  return worldMods.filter((x) => !have.has(plain(x)) && ![...have].some((h) => h.length >= 4 && plain(x).startsWith(h)));
}
const LOADER_LABELS = { fabric: "Fabric", neoforge: "NeoForge", forge: "Forge", quilt: "Quilt", paper: "Paper", purpur: "Purpur", vanilla: "Vanilla" };
const setupLoaderLabel = () => LOADER_LABELS[setupState.loader] || setupState.loader || "";
// Mods with only alpha/beta builds for this version: shown on request, added after a warning.
const EARLY_WARNING = "Early builds (alpha and beta) are unfinished: they can crash the server, break other mods " +
  "or damage your world. Back up before you rely on them.";
const channelTag = (c) => (c && c !== "release" ? h("span", { class: "tag warn", title: EARLY_WARNING }, t(c === "alpha" ? "alpha only" : "beta only")) : null);
// The mod browser's Add selected mods, for a server: the ones skipped because what they need only has
// early builds are asked about once, then added with that channel (#133). One picked by itself is asked about
// too when the server has a mod of that name from the other site: it can be another mod (#717).
const askSameName = (reason) => ask(`${t(reason)}.` + "\n\n" + t("Add it anyway?"), { ok: "Add anyway" });
async function addManyEarly(target, mods, r) {
  const same = mods.length === 1 && r.skipped.find((x) => x.same_name);
  if (same) {
    if (!(await askSameName(same.reason))) return r;
    const it = [{ ...mods[0], same_name: true }];
    const now = await api(`/api/servers/${encodeURIComponent(target)}/mods/add-many`, { method: "POST", body: { mods: it } })
      .catch((e) => { toast(e.message, true); return null; });
    return now ? addManyEarly(target, it, now) : r;
  }
  const early = r.skipped.filter((x) => x.early);
  if (!early.length || !(await ask(`${early.map((x) => t(x.reason)).join(". ")}.` + "\n\n" + EARLY_WARNING + "\n\n"
    + t(early.length === 1 ? "Add it anyway?" : "Add them anyway?"), { id: "early-builds", ok: "Add anyway" }))) return r;
  const again = mods.map((m) => [m, early.find((x) => x.name === (m.name || m.id))]).filter(([, x]) => x)
    .map(([m, x]) => ({ ...m, channel: x.early }));
  const more = await api(`/api/servers/${encodeURIComponent(target)}/mods/add-many`, { method: "POST", body: { mods: again } })
    .catch((e) => { toast(e.message, true); return null; });
  if (!more) return r;
  return { ...r, ...more, added: [...r.added, ...more.added], skipped: [...r.skipped.filter((x) => !x.early), ...more.skipped],
    for_players: [...(r.for_players || []), ...(more.for_players || [])] };
}
// One mod on the server whose page is open; null when the person says no to that question.
async function addServerMod(body) {
  try { return await api("/api/mods/add", { method: "POST", body }); }
  catch (e) {
    if (e.confirm !== "same-name") throw e;
    return (await askSameName(e.message)) ? api("/api/mods/add", { method: "POST", body: { ...body, same_name: true } }) : null;
  }
}
async function confirmEarly(mods) {
  const early = mods.filter((m) => m.channel && m.channel !== "release");
  const one = early.length === 1;
  return !early.length || ask(tf(one ? "{names} only has alpha or beta builds for this Minecraft version." : "{names} only have alpha or beta builds for this Minecraft version.",
    { names: early.map((m) => m.name).join(", ") }) + "\n\n" + EARLY_WARNING + "\n\n" + t(one ? "Add it anyway?" : "Add them anyway?"), { id: "early-builds", ok: "Add anyway" });
}
async function setupAddMod(key, name, channel = null, quiet = false) {
  const st = setupState;
  const e = st.mods.get(key);
  if (e) {
    e.explicit = true;
    if (channel && channel !== "release") e.channel = channel;
    if (channel) e.resolvedChannel = channel;
  } else st.mods.set(key, { name, required: true, explicit: true, by: new Set(), bad: "",
    channel: channel && channel !== "release" ? channel : null, resolvedChannel: channel || null });
  setupChanged();
  return setupCheckMod(key, quiet);
}
// A mod picked for friends that runs on both sides is also one of the server's mods: the toast
// (here and on the Friends page) says so, and what came along with it.
const alsoOnServerMessage = (name, needs) => needs && needs.length
  ? tf("{name} also runs on the server, so it was added there too, with {needs}", { name, needs: listNames(needs) })
  : tf("{name} also runs on the server, so it was added there too", { name });
function announceAlsoOnServer(r) {
  for (const x of r.also_on_server || []) toast(alsoOnServerMessage(x.name, x.deps));
  for (const x of r.server_skipped || []) toast(tf("{name} runs on the server too, but couldn't be added there: {reason}", { name: x.name, reason: t(x.reason) }), true);
}
// And the other way: a mod picked for the server (mod browser, World step) that runs on both sides
// goes in friends' mods too, with the mods it needs that also run on both sides. It's added even
// while the friends' download is off, so it's there when that's switched on.
const alsoForFriendsMessage = (name, needs, off) => (needs && needs.length
  ? tf("{name} also runs on players' computers, so it was added to your friends' mods too, with {needs}", { name, needs: listNames(needs) })
  : tf("{name} also runs on players' computers, so it was added to your friends' mods too", { name })) + (off ? " " + t("(the friends' download is off)") : "");
function announceForPlayers(r) {
  for (const x of r.for_players || []) toast(alsoForFriendsMessage(x.name, x.deps, !r.friends_on));
}
function setupAlsoForFriends(key) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e || !e.explicit || e.environment !== "both" || key.startsWith("curseforge:") || !st.loader || runsPlugins(st.loader)) return;
  const put = (k, name, projectKey, resolvedChannel) => {
    if (st.clientMods.has(k)) return false;
    st.clientMods.set(k, name);
    st.clientMeta.set(k, { channel: e.channel, resolvedChannel, environment: "both", projectKey });  // (what it needs: its early builds too)
    return true;
  };
  const picked = put(key, e.name, e.projectKey, e.resolvedChannel);
  const needs = (e.bothDeps || []).filter((d) => put(d.slug || d.id, d.name, `modrinth:${d.id}`, d.channel)).map((d) => d.name);
  if (picked || needs.length) toast(alsoForFriendsMessage(e.name, needs, !st.friends));
}
// Mods from the mod browser's "Add selected": each checked (as it always is), then into friends'
// mods too when it runs on both sides.
function setupAddFromBrowser(mods) {
  const st = setupState;
  const players = mods.filter((m) => m.environment === "client" && m.source === "modrinth" && st.loader && !runsPlugins(st.loader));
  for (const m of players) {
    const key = m.slug || m.id;
    st.clientMods.set(key, m.name);
    st.clientMeta.set(key, { channel: m.channel, environment: "client" });
    st.friends = true;
  }
  if (players.length) { toast(`${listNames(players.map((m) => m.name))}: ${t("Players")}. ${t("Only players' computers run it: it's in friends' download.")}`); setupChanged(); }
  return Promise.all(mods.filter((m) => !players.includes(m)).map(async (m) => {
    const key = setupModKey(m);
    await setupAddMod(key, m.name, m.channel);
    setupAlsoForFriends(key);
  }));
}
// Taking a mod off the server (with the mods only it needed): any of them in friends' mods too are
// asked about, in one question.
async function setupRemoveServerMod(key) {
  const st = setupState;
  const before = [...st.mods.keys()];
  await setupRemoveMod(key);
  const gone = before.filter((k) => !st.mods.has(k) && st.clientMods.has(k));
  if (!gone.length) return;
  const names = gone.map((k) => st.clientMods.get(k));
  const one = gone.length === 1;
  if (!(await ask(tf(one ? "{names} is also in your friends' mods. Remove it from their download too?" : "{names} are also in your friends' mods. Remove them from their download too?",
    { names: listNames(names) }) + "\n\n" + t(one ? "Cancel keeps it for friends." : "Cancel keeps them for friends."),
    { ok: "Remove from friends' mods" }))) return;
  for (const k of gone) { st.clientMods.delete(k); st.clientMeta.delete(k); }
  toast(tf("{x} removed from your friends' mods", { x: listNames(names) }));
  setupChanged();
}
// "A, B and C", in the language (English as "A, B and C", with no comma before "and")
const listNames = (names) => names.length < 2 ? names.join("") : typeof Intl !== "undefined" && Intl.ListFormat
  ? new Intl.ListFormat(LANG === "en" ? "en-GB" : LANG, { type: "conjunction" }).format(names) : names.join(", ");
// "A or B", in the language
const listOr = (names) => typeof Intl !== "undefined" && Intl.ListFormat
  ? new Intl.ListFormat(LANG === "en" ? "en-GB" : LANG, { type: "disjunction" }).format(names) : names.join(" / ");
// Everything already on the new server or in friends' mods, for the mod browser to leave out.
function setupAddedKeys() {
  const st = setupState;
  const out = new Set();
  const add = (source, id) => { if (id) out.add(`${source}:${id}`); };
  const addKey = (k) => { if (k.includes(":")) out.add(k); else { add("modrinth", k); add("hangar", k); } };
  for (const [k, m] of st.mods) {
    addKey(k);
    if (m.projectKey) out.add(m.projectKey);
    if (m.from) { add(m.from.source, m.from.id); add(m.from.source, m.from.slug); }
  }
  for (const meta of st.clientMeta.values()) if (meta.projectKey) out.add(meta.projectKey);
  for (const k of [...st.clientMods.keys(), ...setupCompanions().keys()]) addKey(k);
  const pack = st.modpack;
  if (pack && Array.isArray(pack.mods)) {
    const removed = pack.removed instanceof Set ? pack.removed : new Set();
    for (const m of pack.mods) if (!removed.has(m.path)) { add(m.source, m.project_id); add(m.source, m.slug); }
  }
  return out;
}
const setupHasServerMod = (key) => { const e = setupState.mods.get(key); return !!(e && e.explicit); };
async function setupAddAlsoOnServer(key, name, channel) {
  const added = await setupAddMod(key, name, channel, true);  // (quietly: the one toast says what came along)
  setupAnnounceCompanions();
  return (added || []).map((d) => d.name);
}
async function setupCheckMod(key, quiet = false) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e || !st.loader || !isOwner()) return;  // (looking mods up before there's a server is the owner's, here and below: setup itself checks them, #763)
  const v = setupModVersion();
  const url = `/api/hub/mods/requires?id=${encodeURIComponent(key)}&loader=${encodeURIComponent(st.loader)}` +
    (v ? `&version=${encodeURIComponent(v)}` : "") + (e.datapack ? "&datapack=1" : "");
  let r = await api(url + (e.channel ? `&channel=${e.channel}` : "")).catch((err) => {
    e.bad = tf("Couldn't check required mods: {error}", { error: t(err.message) }); setupChanged(); return null;
  });
  if (!r || st.mods.get(key) !== e) return;
  if (!r.compatible && !quiet) {
    for (const channel of ["beta", "alpha"].filter((c) => c !== e.channel)) {
      const candidate = await api(url + `&channel=${channel}`).catch(() => null);
      if (st.mods.get(key) !== e || setupModVersion() !== v) return;
      if (!candidate || !candidate.compatible) continue;
      const needed = candidate.deps.filter((d) => d.channel && d.channel !== "release");
      if (await confirmEarly(needed.length ? needed : [{ name: e.name, channel }])) {
        e.channel = channel; r = candidate;
      }
      break;
    }
  }
  e.name = r.project.name;
  e.projectKey = r.project.id ? `${key.startsWith("curseforge:") ? "curseforge" : "modrinth"}:${r.project.id}` : null;
  e.resolvedChannel = r.channel || null;
  e.bad = r.compatible ? "" : r.reason;
  // What's missing for this Minecraft version and server type (which are left as they are), and
  // the versions that appear to work instead: only offered, never switched to by itself.
  e.conflict = r.compatible || !r.minecraft || !(r.chain && r.chain.length) ? null : { minecraft: r.minecraft, loader: r.loader,
    chain: r.chain, checked: r.checked || [], suggestions: r.suggestions || [],
    builds: r.builds || [], datapack: !!r.datapack };  // (the other server types with a build, and a datapack build)
  e.from = r.from || null;  // (no build where it was picked: the same mod from the other site)
  e.where = `${r.loader} ${r.minecraft || ""}`.trim();
  e.needs = r.deps.map((d) => d.name);  // (what it needs here: "What changed" compares them)
  // Where it runs, and the mods it needs that run on both sides: what goes in friends' mods with it.
  e.environment = r.project.environment || "";
  e.bothDeps = r.deps.filter((d) => d.source !== "curseforge" && d.environment === "both" && d.id);
  e.companions = r.companions || [];  // what players need on their computers for it
  if (!quiet) setupAnnounceCompanions();
  const added = [];
  for (const d of r.deps) {
    const dk = d.source === "curseforge" ? `curseforge:${d.id}` : d.slug || d.id;
    if (!st.mods.has(dk)) {
      st.mods.set(dk, { name: d.name, required: e.required, explicit: false, by: new Set(), bad: "",
        channel: e.channel, resolvedChannel: d.channel || null });
      added.push(d);
    }
    const dep = st.mods.get(dk);
    dep.by.add(key);
    dep.projectKey = d.id ? `${d.source || "modrinth"}:${d.id}` : dep.projectKey || null;
    dep.resolvedChannel = d.channel || null;
    dep.bad = d.compatible ? "" : d.checked && d.checked.length ? tf("No compatible release for Minecraft {v} on {sites}", { v, sites: listOr(d.checked) })
      : tf("No compatible release for Minecraft {v}", { v });
    if (!dep.explicit) dep.channel = d.channel && d.channel !== "release" ? d.channel : e.channel;
  }
  if (added.length && !quiet) {
    toast(tf(added.length === 1 ? "Added {names} because it's needed by {by}." : "Added {names} because they're needed by {by}.",
      { names: added.map((d) => d.name).join(", "), by: listNames([...new Set(added.map((d) => d.needed_by))]) }));
  }
  setupChanged();
  return added;
}
// Mods the picked server mods need on players' computers: they go in the friends' download
// by themselves. Each one is announced once.
function setupCompanions() {
  const out = new Map();
  for (const m of setupState.mods.values()) for (const c of m.companions || []) {
    const k = c.slug || c.id;
    if (!out.has(k) && !setupState.mods.has(k)) out.set(k, { name: c.name, needed_by: c.needed_by, channel: c.channel || null });
  }
  return out;
}
// `loaded`: the pack's preview, when the mod browser already read it.
async function loadSetupModpack(pack, loaded = null) {
  const st = setupState;
  if (!pack || pack.loading || Array.isArray(pack.mods) || !isOwner()) return;
  pack.loading = true;
  pack.error = "";
  if (st.rerender && !loaded) st.rerender();
  const r = loaded || await api(`/api/hub/modpack/preview?version=${encodeURIComponent(pack.version_id)}`).catch((e) => {
    if (st.modpack === pack) { pack.error = e.message; pack.loading = false; if (st.rerender) st.rerender(); }
    return null;
  });
  if (!r || st.modpack !== pack) return;
  pack.mods = r.mods || [];
  pack.pack_count = r.count || pack.mods.length;
  pack.client_only = r.client_only || 0;
  pack.removed = pack.removed instanceof Set ? pack.removed : new Set(pack.removed || []);
  // A failed setup opened again: the pack's mods removed by hand then (remembered by their mod key) stay removed (#395).
  if (Array.isArray(pack.removedKeys)) {
    const keys = new Set(pack.removedKeys);
    for (const m of pack.mods) if (m.path && m.project_id && keys.has(`${m.source === "curseforge" ? "curseforge" : "modrinth"}:${m.project_id}`)) pack.removed.add(m.path);
    delete pack.removedKeys;
  }
  // A CurseForge pack's mods that its server pack leaves out are for players: they go in the
  // friends' download (and leave it again with the pack).
  pack.friendKeys = [];
  const friendKey = (m) => `curseforge:${m.project_id}`, forFriends = pack.mods.filter((x) => x.for_friends);
  // (a failed setup opened again has the ones it was sent with: those are the pack's, and one taken out stays out, #613)
  for (const m of forFriends) {
    const key = friendKey(m);
    if (st.clientMods.has(key) !== !!pack.again) continue;
    st.clientMods.set(key, m.name);
    st.clientMeta.set(key, { fromPack: pack.name });
    pack.friendKeys.push(key);
  }
  if (pack.friendKeys.length) {
    st.friends = true;
    toast(t("{count} of {pack}'s mods are only for players: they're in your friends' download").replace("{count}", pack.friendKeys.length).replace("{pack}", () => pack.name));
  }
  pack.loading = false;
  if (st.rerender) st.rerender();
}
// Mods whose authors don't let other apps download them (CurseForge's terms): found as soon as a
// modpack or mods are chosen, so each can be downloaded from its CurseForge page and loaded here
// before the server is created (handdownload.py). `hand` is null while it's being checked.
function setupHandQuery() {
  const st = setupState;
  const pack = st.modpack && /^curseforge:/.test(st.modpack.version_id || "") && Array.isArray(st.modpack.mods) ? st.modpack : null;
  const removed = pack && pack.removed instanceof Set ? pack.removed : new Set();
  const packHas = pack && pack.mods.some((m) => m.manual && m.included_on_server !== false && !removed.has(m.path));
  const mods = [...st.mods.entries()].filter(([k]) => k.startsWith("curseforge:"))
    .map(([k, m]) => ({ id: k.slice("curseforge:".length), channel: m.channel || null }));
  if (!packHas && !mods.length) return null;
  return { loader: st.loader, minecraft: pack ? pack.minecraft || st.minecraft : setupModVersion(), mods,
    modpack_version: packHas ? pack.version_id : "", modpack_exclude: packHas ? [...removed] : [] };
}
const setupHandMissing = () => (setupState.hand || []).filter((m) => !setupState.handGot.has(m.filename));
function setupHandCheck(again = false) {
  const st = setupState;
  const body = setupHandQuery();
  const key = body ? JSON.stringify(body) : "";
  if (key === st.handKey) return;
  st.handKey = key;
  st.handError = "";
  if (!body || !isOwner()) { st.hand = []; st.handCheck = null; return; }  // (setup asks for them while it creates the server)
  st.hand = null;
  st.handCheck = api("/api/hub/manual/needed", { method: "POST", body }).then((r) => {
    if (st.handKey !== key) return;
    st.hand = r.mods || [];
    const left = setupHandMissing().length;
    if (left && !again) toast(t("{count} mod(s) must be downloaded from CurseForge by hand: see Manage Mods").replace("{count}", left));
    if (left) setupHandLook();  // (maybe they're in Downloads already)
  }).catch((e) => {
    if (st.handKey !== key || e instanceof Unauthorized) return;
    st.hand = [];
    st.handError = e.message;
  }).finally(() => { if (st.handKey === key && st.onHand) st.onHand(); });
}
// While the page waits for them, Craft Conductor looks for them where the browser saved them
// (every 5 s, and at once when the page is seen again, as after downloading one on CurseForge's
// page): each one found is loaded as if it had been dropped here. `chosen`: a folder was just picked.
function setupHandLook(chosen = false) {
  const st = setupState;
  if (st.handBusy) return chosen ? st.handBusy.then(() => setupHandLook(true)) : st.handBusy;
  const missing = setupHandMissing().map((m) => m.filename);
  if (!missing.length || st.submitted || !isOwner()) return Promise.resolve(null);
  st.handBusy = api("/api/hub/manual/look", { method: "POST", body: { filenames: missing, ...(st.handOnce ? { folder: st.handOnce } : {}) } }).then((r) => {
    for (const x of r.found) { st.handGot.set(x.filename, x.id); st.handWrong.delete(x.filename); }
    // Craft Conductor was restarted since it said which files to download (#243): it's asked again, once.
    if ((r.unknown || []).length && st.handAgain !== st.handKey) { st.handAgain = st.handKey; st.handKey = null; setupHandCheck(true); }
    for (const w of r.wrong) st.handWrong.set(w.filename, w.where);
    handWrongToasts(r.wrong, st.handTold);
    handFoundToast(r.found, setupHandMissing().length);
    st.handPlaces = { downloads: r.downloads, folders: r.folders };
    st.handAsk = setupHandMissing().some((m) => st.handClicked.has(m.filename));
    const shown = JSON.stringify([st.handPlaces, st.handAsk, [...st.handWrong]]);
    if ((r.found.length || shown !== st.handShown) && st.onHand) st.onHand();  // (the warnings go once they're in)
    st.handShown = shown;
    return r;
  }).catch((e) => { if (chosen && !(e instanceof Unauthorized)) toast(e.message, true); return null; })
    .finally(() => { st.handBusy = null; });
  return st.handBusy;
}
function setupChooseHandFolder() {
  const st = setupState;
  chooseHandFolder(st.handPlaces, {
    once: (path) => { st.handOnce = path; setupHandLook(true).then((r) => handNoneIn(path, r)); },
    always: (path, places) => { st.handPlaces = places; setupHandLook(true).then((r) => handNoneIn(path, r)); } });
}
// "Load downloaded mods": a file picker that opens on the Downloads folder (where the browser has
// one that can), each file checked against CurseForge's checksum as it's loaded.
async function setupLoadHand(files = null) {
  const st = setupState;
  if (!files && window.showOpenFilePicker) {
    try {
      const picked = await window.showOpenFilePicker({ startIn: "downloads", multiple: true,
        types: [{ description: "Minecraft mods (.jar)", accept: { "application/java-archive": [".jar"] } }] });
      files = await Promise.all(picked.map((x) => x.getFile()));
    } catch (e) {
      if (e.name === "AbortError") return;  // (closed without choosing)
    }
  }
  if (!files) {
    files = await new Promise((done) => {
      const input = h("input", { type: "file", accept: ".jar", multiple: true, class: "hidden" });
      input.addEventListener("change", () => { done([...input.files]); input.remove(); });
      input.addEventListener("cancel", () => { done([]); input.remove(); });
      document.body.append(input);
      input.click();
    });
  }
  for (const f of files) {
    if (!/\.jar$/i.test(f.name)) { toast(tf("{name} isn't a mod (.jar) file", { name: f.name }), true); continue; }
    try {
      const r = await api(`/api/hub/manual/stage?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: f });
      st.handGot.set(r.filename, r.id);
      toast(tf("{name} is in", { name: r.name }));
    } catch (e) { if (!(e instanceof Unauthorized)) toast(e.message, true); }
  }
  if (st.onHand) st.onHand();
}
// Choose another modpack (or none): the old one's mods for players leave the friends' download.
// As in explain.py: a mod that reached for parts of Minecraft only players' computers have (CLIENT_ONLY), and a mod's own
// "Good Mod is a client-side only mod" (SAYS_CLIENT_ONLY, by its name).
const CLIENT_ONLY_CRASH = /invalid dist DEDICATED_SERVER|in environment type SERVER|(?:NoClassDefFoundError|ClassNotFoundException|Attempted to load class)[^\n]*net[/.]minecraft[/.]client[/.]/i;
const BEFORE_ITS_NAME = /^(?:(?:\[[^\]\n]*\]|\([^)\n]*\)|:) *)*(?:the )?(?:mod )?["'`]?/;
const AFTER_ITS_NAME = /["'`]?(?: \([\w.-]+\))?(?: v?\d[\w.+-]*)? (?:is an? client[- ]?(?:side[- ]?)?only mod\b|only (?:works|runs) on (?:the )?client(?:[- ]?side)?\s*(?:[.,;:!(]|$))/;
const saysPlayersOnly = (text, names) => new RegExp(`${BEFORE_ITS_NAME.source}(?:${
  names.filter(Boolean).map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})${AFTER_ITS_NAME.source}`, "im").test(text);
// ... and what the start failed over (_messages and _ended_by there): where a message begins, what belongs to an error, the
// words that the start failed (NeoForge and Forge name each mod that did, and list them at the end), what's printed on the way out.
const MESSAGE_BEGINS = /^(?:\[(?=[^\]\n]*(?:\d\d:\d\d:\d\d|\/(?:INFO|WARN|ERROR|FATAL|DEBUG|TRACE)\b))|Exception in thread )/;
const OF_AN_ERROR = /^(?:\s+at |\s*\.\.\. \d+ |\s*(?:Caused by|Suppressed): |\s*$)/;
const LISTED_AS_FAILED = /^(?!\[[^\]\n]*(?:\d\d:\d\d:\d\d|\/(?:INFO|WARN|ERROR|FATAL|DEBUG|TRACE)\b))[^\n]*\([\w.-]+\) has failed to load correctly/;  // (not a log line; a mod's name can have brackets: "[Let's Do] Vinery")
const A_MOD_FAILED = /(?:^\s*|\]: )Failed to create mod instance\. ModID: /;
const THE_START_FAILED = /(?:^|\]: )(?:Failed to start the minecraft server|Encountered an unexpected exception)\s*(?:\n|$)|^Exception in thread "main" |Could not execute entrypoint stage '(?:main|server|preLaunch|init|server_init|pre_launch)' due to errors, provided by /;
const ON_THE_WAY_OUT = /^[^\n]*(?:crash report|Stopping (?:the )?server|Saving (?:players|worlds|chunks)|(?:chunks|dimensions) are saved|Closing FML Loader|Clearing ModLoader)/i;
const ALONG_WITH_IT = /\n[ \t]+Suppressed: [^\n]*(?:\n[ \t]+[^\n]*)*/g;  // (Fabric: another mod's error, without its name)
const WHOSE_MESSAGE = /ModID: ([\w.-]+)|provided by '([\w.-]+)'|\(([\w.-]+)\) has failed to load|from mod ([\w.-]+)|apply for mod ([\w.-]+) failed/gi;
const OF_THE_TRACE = /^\s+at .*$/gm;  // (NeoForge writes behind these whose changes are in that class: "{neoforge:mixin[... from mod x]}", #812)
const TOLD_LINES = 20;  // (Minecraft's last ones, in start_server's message; the line it's about comes before them when it's older)
function setupStartFailedOver(lines) {
  const said = [];
  let fresh = true, trace = false;
  lines.forEach((line, i) => {
    if (/\bError loading class: /.test(line)) { fresh = true; return; }  // (HARMLESS)
    if (fresh || (i === 1 && lines.length > TOLD_LINES) || MESSAGE_BEGINS.test(line) || LISTED_AS_FAILED.test(line) || (trace && !OF_AN_ERROR.test(line))) {
      said.push(line);
      fresh = trace = false;
    } else said[said.length - 1] += `\n${line}`;
    trace = trace || /^\s+at /.test(line);
  });
  const each = (x) => A_MOD_FAILED.test(x) || LISTED_AS_FAILED.test(x), own = said.filter((x) => each(x) || THE_START_FAILED.test(x));
  if (own.length) return { said, over: each(own[own.length - 1]) ? own.filter(each) : own.slice(-1) };
  const out = said.findIndex((x) => ON_THE_WAY_OUT.test(x));  // (its first words can be older than what's here)
  return { said, over: (out < 0 ? said : said.slice(0, out)).slice(-1) };
}
// Setup's test start failed on a mod that may be one only players run: the mod on this page that the message names (one of
// the modpack's, or one you picked), so it can be moved to players' mods or left out. ``says``: it says so itself.
// None when the Dashboard wouldn't say that of it: another mod's error, or one that a mod got over, is no reason (#654).
function setupPlayersOnlyMod(message) {
  const st = setupState;
  const [, named, text] = /did not finish starting\. ([^\n]+) stopped the server:\n([^]*)/.exec(String(message || "").split("\nThe details are in ")[0]) || [];  // (manager.py's start_server)
  if (!named) return null;
  const norm = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  const removed = st.modpack && st.modpack.removed instanceof Set ? st.modpack.removed : new Set();
  const all = [...((st.modpack && Array.isArray(st.modpack.mods) && st.modpack.mods) || []).filter((m) => m.included_on_server !== false && !removed.has(m.path))
    .map((m) => ({ name: m.name, slug: m.slug || "", pack: m, key: m.source === "curseforge" ? `curseforge:${m.project_id}` : (m.slug || m.project_id) })),
  ...[...st.mods].map(([key, m]) => ({ name: m.name || key, slug: key.replace(/^(modrinth|curseforge):/, ""), key, needed: !m.explicit }))];
  // (its whole name; its short one while the page doesn't know the name yet)
  const mine = all.filter((m) => m.name === named || (m.name === m.slug && norm(m.slug) && norm(m.slug) === norm(named)));
  const mod = mine.find((m) => !m.needed);
  if (!mod || mine.some((m) => m.key !== mod.key)) return null;  // (two of that name: it could be either)
  const is = (id, m) => id === m.slug.toLowerCase() || (!!norm(id) && norm(id) === norm(m.name));
  const anothers = (id) => !is(id, mod) && all.some((m) => is(id, m));
  const ids = (x) => [...x.replace(OF_THE_TRACE, "").matchAll(WHOSE_MESSAGE)].map((m) => m.slice(1).find(Boolean).toLowerCase());
  const lines = text.split("\n"), { said, over } = setupStartFailedOver(lines);
  // (whose error it was, as far as that's said: no name's in it when its first words are too old, or when this mod is blamed for another message)
  const reached = (lines.length > TOLD_LINES && CLIENT_ONLY_CRASH.test(lines[0])) || over.some((x) => CLIENT_ONLY_CRASH.test(x.replace(ALONG_WITH_IT, ""))
    && (ids(x).length ? !ids(x).some(anothers) : !said.some((y) => ids(y).length && !ids(y).some(anothers))));
  const says = saysPlayersOnly(text, [mod.name, mod.slug]);
  const { slug, needed, ...found } = mod;
  return says || reached ? { ...found, says } : null;
}
function setupChoosePack(pack) {
  const st = setupState;
  for (const key of (st.modpack && st.modpack.friendKeys) || []) { st.clientMods.delete(key); st.clientMeta.delete(key); }
  st.modpack = pack;
  if (pack) { st.setupTab = "custom"; st.presetName = null; }
}
function setupServerModItems() {
  const st = setupState;
  const items = [];
  const directAliases = new Set();
  for (const [key] of st.mods) {
    directAliases.add(key.replace(/^curseforge:/, ""));
    directAliases.add(key.replace(/^modrinth:/, ""));
  }
  if (st.modpack && Array.isArray(st.modpack.mods)) {
    const removed = st.modpack.removed instanceof Set ? st.modpack.removed : new Set();
    for (const m of st.modpack.mods) {
      // If the same project was also explicitly picked, craft-conductor.toml already owns it;
      // modpack.apply deliberately doesn't add it twice.
      if (m.project_id && (directAliases.has(m.project_id) || (m.slug && directAliases.has(m.slug)))) continue;
      const onServer = m.included_on_server !== false;
      items.push({
        key: `pack:${m.path}`, name: m.name, version: m.version, minecraft: m.minecraft, loader: m.loaders,
        source: m.source, channel: m.channel, origin: st.modpack.name + " modpack", removed: removed.has(m.path),
        versions: onServer && m.project_id ? setupVersions(`pack:${m.path}`, `${m.source}:${m.project_id}`, m.source) : null,
        held: m.project_id ? setupHeld(`${m.source}:${m.project_id}`) : null,
        problems: m.project_id ? problemsFor(st.fileCheck && st.fileCheck.result, `${m.source}:${m.project_id}`, "server") : [],
        excludedFromCount: !onServer, side: m.gone ? null : { value: onServer ? "both" : "players", guessed: onServer && m.source === "curseforge" },
        tags: [...(m.manual ? ["manual download"] : [])],
        detail: onServer ? "" : m.gone
          ? "It's gone from CurseForge, so the server and your friends go without it."
          : m.side_from === "modrinth"
          ? "No server pack, and Modrinth says it runs only on players' computers: it goes in friends' download, not on the server."
          : m.for_friends
          ? "The pack's server pack leaves it out, so it goes in your friends' download instead of on the server."
          : "This modpack marks it client-only, so Craft Conductor already leaves it off the server.",
        // (no question: removing ten pack mods took ten pop-ups; an Undo bar shows instead, see undoToast)
        undoNote: "The modpack stays selected, but leaving out one of its mods can change gameplay or break other pack mods. Craft Conductor still checks the final set before creating the server.",
        remove: onServer ? async () => { removed.add(m.path); st.modpack.removed = removed; setupScheduleCheck(); return true; } : null,  // (the pack is checked again without it, #471)
        restore: onServer ? async () => { removed.delete(m.path); st.modpack.removed = removed; setupScheduleCheck(); return true; } : null,
      });
    }
  }
  for (const m of st.localMods) items.push({
    key: `local:${m.id}`, name: m.name, source: "local", origin: "selected by you", tags: ["local file"], side: { value: "server" },
    remove: async () => { st.localMods = st.localMods.filter((x) => x !== m); return true; },
  });
  for (const [key, m] of st.mods) {
    const needers = [...m.by].map((k) => (st.mods.get(k) || {}).name).filter(Boolean);
    items.push({
      key, name: m.name, source: key.startsWith("curseforge:") ? "curseforge" : "modrinth",
      channel: m.resolvedChannel || "release", minecraft: setupModVersion(), loader: st.loader,
      dependency: !m.explicit, neededBy: needers.join(", "), origin: m.explicit ? "selected by you" : "",
      warning: m.bad && !(m.explicit && m.conflict) ? m.bad : "",
      tags: [m.datapack ? "datapack" : null, m.from ? tf("from {site}", { site: m.from.site }) : null].filter(Boolean),
      side: m.datapack ? null : { value: m.environment === "server" ? "server" : "both", guessed: !m.environment && key.startsWith("curseforge:") },
      versions: m.datapack ? null : setupVersions(key, m.projectKey, key.startsWith("curseforge:") ? "curseforge" : "modrinth"),
      held: setupHeld(m.projectKey), problems: problemsFor(st.fileCheck && st.fileCheck.result, m.projectKey, "server"),
      detail: m.datapack ? "Its datapack build, in the world's datapacks folder: the world is made with it."
        : m.from ? tf("{picked} has no build for {where}, so it comes from {site}.", { picked: m.from.picked, where: m.where, site: m.from.site }) : "",
      content: () => m.explicit && m.bad && m.conflict ? setupConflict(key, m) : null,
      controls: m.explicit ? () => h("label", { class: "row small", title: "Required mods hold back Minecraft upgrades until they support the new version." },
        h("input", { type: "checkbox", checked: m.required, onchange: (e) => { m.required = e.target.checked; } }), "required") : null,
      remove: async () => { const before = st.mods.has(key); await setupRemoveServerMod(key); return before && !st.mods.has(key); },
    });
  }
  return items;
}
// One mod list: the server's mods and the ones only players get, each with where it goes.
function setupAllModItems() {
  const st = setupState;
  if (!st.loader || runsPlugins(st.loader)) return setupServerModItems().map((m) => ({ ...m, side: null }));  // (plugins: the server only)
  return [...setupServerModItems(), ...setupFriendModItems().filter((m) => !st.mods.has(m.key))];
}
function setupFriendModItems() {
  const st = setupState;
  const items = [];
  for (const [key, name] of st.clientMods) {
    const meta = st.clientMeta.get(key) || {};
    items.push({
      key, name, source: key.startsWith("curseforge:") ? "curseforge" : "modrinth", channel: meta.resolvedChannel || meta.channel || "release",
      minecraft: setupModVersion(), loader: st.loader,
      origin: meta.fromPack ? tf("{name} modpack", { name: meta.fromPack }) : "selected by you", side: { value: st.mods.has(key) ? "both" : "players" },
      warning: meta.bad || "",
      versions: setupVersions(key, meta.projectKey, key.startsWith("curseforge:") ? "curseforge" : "modrinth"),
      held: setupHeld(meta.projectKey), problems: problemsFor(st.fileCheck && st.fileCheck.result, meta.projectKey, "client"),
      remove: async () => {
        st.clientMods.delete(key); st.clientMeta.delete(key);
        // (and then about the mods only it needed that are in friends' mods too)
        if (setupHasServerMod(key) && await ask(tf("{name} is also one of the server's mods. Remove it from the server too?", { name }) + "\n\n" + t("Cancel keeps it on the server."), { ok: "Remove from the server" })) await setupRemoveServerMod(key);
        return true;
      },
    });
  }
  for (const m of st.clientLocal) items.push({
    key: `local:${m.id}`, name: m.name, source: "local", origin: "selected by you", tags: ["local file"], side: { value: "players" },
    remove: async () => { st.clientLocal = st.clientLocal.filter((x) => x !== m); return true; },
  });
  for (const [key, c] of setupCompanions()) items.push({
    key: `dependency:${key}`, name: c.name, source: "modrinth", dependency: true, neededBy: c.needed_by, side: { value: "players" },
    channel: c.channel || "release", minecraft: setupModVersion(), loader: st.loader,
    versions: c.id ? setupVersions(`dependency:${key}`, `modrinth:${c.id}`, "modrinth") : null,
    held: c.id ? setupHeld(`modrinth:${c.id}`) : null,
    problems: c.id ? problemsFor(st.fileCheck && st.fileCheck.result, `modrinth:${c.id}`, "client") : [],
  });
  return items;
}

function setupAnnounceCompanions() {
  const st = setupState;
  if (!st.friends) return;
  const byMod = new Map();
  for (const [k, c] of setupCompanions()) {
    if (st.companionsSeen.has(k)) continue;
    st.companionsSeen.add(k);
    byMod.set(c.needed_by, [...(byMod.get(c.needed_by) || []), c.name]);
  }
  for (const [by, names] of byMod) {
    toast(tf(names.length === 1 ? "Added {names} to your friends' download, because {by} needs it on players' computers."
      : "Added {names} to your friends' download, because {by} needs them on players' computers.", { names: names.join(", "), by }));
  }
}
async function setupRemoveMod(key) {
  const st = setupState;
  const e = st.mods.get(key);
  if (!e) return;
  const needers = [...e.by].filter((k) => st.mods.has(k));
  if (needers.length && !(await ask(tf(needers.length === 1 ? "{name} is needed by {x}. Remove that too?" : "{name} is needed by {x}. Remove those too?",
    { name: e.name, x: needers.map((k) => st.mods.get(k).name).join(", ") }), { id: "remove-needed-mods", ok: "Remove them" }))) return;
  const stays = new Map();  // dependency name -> the mods that still need it
  const drop = (k) => {
    const x = st.mods.get(k);
    if (!x) return;
    st.mods.delete(k);
    stays.delete(x.name);
    for (const n of x.by) drop(n);  // what needs it goes with it
    for (const [ok, o] of [...st.mods]) {
      if (!o.by.delete(k)) continue;
      if (!o.explicit && o.by.size === 0) drop(ok);  // nothing needs it any more
      else if (!o.explicit) stays.set(o.name, [...o.by].map((b) => (st.mods.get(b) || {}).name).filter(Boolean));
    }
  };
  drop(key);
  for (const [name, needers] of stays) {
    if (needers.length) toast(tf(needers.length === 1 ? "{name} stays: {names} needs it too." : "{name} stays: {names} need it too.", { name, names: listNames(needers) }));
  }
  setupChanged();
}
// "Newest release" for the server type picked: the version a new server is made on (the mods are
// checked against it, and never change it).
async function setupFindNewest(loader, then) {
  const st = setupState;
  st.newestFor = loader;
  if (!isOwner()) return;
  const r = await api(`/api/hub/setup/newest?loader=${encodeURIComponent(loader)}`).catch(() => null);
  if (!r || st.loader !== loader || r.minecraft === st.newest) return;
  st.newest = r.minecraft;
  if (st.minecraft === "latest") setupRecheckMods();
  then();
}
// A picked mod that can't be used on the chosen Minecraft version and server type: what it needs,
// where Craft Conductor looked, and what you can do. Changing the version is only ever your choice.
function setupConflict(key, m) {
  const st = setupState;
  const c = m.conflict;
  const versions = st.modpack ? [] : c.suggestions;  // (a modpack decides its own version)
  const useVersion = async (v) => {
    if (!(await ask(tf("Change the new server's Minecraft version from {minecraft} to {v}?", { minecraft: c.minecraft, v }) + "\n\n" + tf("Your other mods are checked again for Minecraft {v}.", { v }), { ok: "Change Minecraft version" }))) return;
    st.minecraft = v;
    setupRecheckMods();
    if (st.rerender) st.rerender();
  };
  const chooseVersion = () => {
    closeModManager(true);  // (this notice is in Manage Mods, over the page the version is on)
    const select = document.getElementById("setup-version");
    if (select) { select.scrollIntoView({ block: "center" }); select.focus(); }
  };
  // The mod itself has no build here: which server types have one, and its datapack build (no mods needed).
  const own = c.chain.length === 1;
  const loaders = own && !st.modpack ? c.builds.filter((l) => LOADER_LABELS[l]) : [];
  const useLoader = async (l) => {
    if (!(await ask(tf("Change the new server's type from {loader} to {l}?", { loader: c.loader, l: LOADER_LABELS[l] }) + "\n\n" + tf("Your mods are checked again for {l}.", { l: LOADER_LABELS[l] }), { ok: tf("Use {loader}", { loader: LOADER_LABELS[l] }) }))) return;
    st.loader = l;
    setupRecheckMods(true);
    if (st.rerender) st.rerender();
  };
  const useDatapack = async () => {
    m.datapack = true;
    await setupCheckMod(key, true);
    const unneeded = (m.neededBefore || []).filter((d) => !(m.needs || []).includes(d));  // (e.g. Lithostitched, on Fabric)
    // (the note that it has no build here goes: found by its words around the server type, in any language)
    const [before, after] = t("{name} has no build for {where}, so nothing needs it now").replaceAll("{name}", m.name).split("{where}");
    st.modChanges = [...(st.modChanges || []).filter((x) => !(x.includes(before) && x.includes(after || before))),
      unneeded.length ? tf("{name} uses its datapack build on {loader}, in the world's datapacks folder: it doesn't need {mods}.", { name: m.name, loader: c.loader, mods: listOr(unneeded) })
        : tf("{name} uses its datapack build on {loader}, in the world's datapacks folder.", { name: m.name, loader: c.loader })];
    setupChanged();
  };
  const builds = { loaders: listNames(loaders.map((l) => LOADER_LABELS[l])), minecraft: c.minecraft };
  const exists = own && c.datapack
    ? loaders.length ? tf("It has {loaders} builds for Minecraft {minecraft} and a datapack build, which works on any server type and needs no other mods.", builds)
      : t("It has a datapack build, which works on any server type and needs no other mods.")
    : loaders.length ? tf("It has {loaders} builds for Minecraft {minecraft}.", builds) : "";
  return h("div", { class: "notice warn mt-s", role: "status" },
    h("strong", {}, !own ? "Dependency unavailable" : tf("No {loader} build for Minecraft {minecraft}", { loader: c.loader, minecraft: c.minecraft })),
    own ? null : h("div", { class: "small" }, m.bad),  // (the heading says it for the mod itself)
    exists ? h("div", { class: "small" }, exists) : null,
    h("div", { class: "small" }, "Craft Conductor will not change your server type or Minecraft version automatically."),
    versions.length ? h("div", { class: "small" }, (own ? tf("On {loader}, it appears to work on Minecraft {versions}.", { loader: c.loader, versions: versions.join(", ") }) : tf("It appears to work on Minecraft {versions}.", { versions: versions.join(", ") }))) : null,
    h("div", { class: "row mt-s" },
      loaders.map((l) => h("button", { type: "button", class: "btn small", onclick: () => useLoader(l) }, tf("Use {loader}", { loader: LOADER_LABELS[l] }))),
      own && c.datapack ? h("button", { type: "button", class: "btn small primary", onclick: useDatapack }, tf("Stay on {loader}: use its datapack", { loader: c.loader })) : null,
      versions.map((v) => h("button", { type: "button", class: "btn small", onclick: () => useVersion(v) }, tf("Use Minecraft {v}", { v }))),
      st.modpack ? null : h("button", { type: "button", class: "btn small", onclick: chooseVersion }, "Choose another Minecraft version"),
      // (as the row's own Remove: asks about the ones also in friends' mods, #147)
      h("button", { type: "button", class: "btn small danger", onclick: () => setupRemoveServerMod(key) }, tf("Remove {name}", { name: m.name }))));
}
// The Minecraft version or server type changed (`loaderChanged`: the server type): dependencies and
// compatibility may differ. Once every mod is checked again, Manage Mods says what changed (the
// mods that came or went, and why) and the mod managers that need you are pointed out.
function setupRecheckMods(loaderChanged = false, point = true) {
  const st = setupState;
  // (a recheck still on its way, e.g. the server type's newest Minecraft just found: compared from before that one)
  const before = st.recheckBefore = st.recheckBefore || new Map([...st.mods].filter(([, e]) => e.explicit).map(([k, e]) => [k, e.needs || []]));
  for (const [k, e] of [...st.mods]) {
    if (!e.explicit) st.mods.delete(k);
    else {
      e.by.clear();
      if (loaderChanged) e.datapack = false;  // (a datapack build was picked for the other server type)
      if ((before.get(k) || []).length) e.neededBefore = before.get(k);  // (for "it doesn't need …" with its datapack)
    }
  }
  const gen = st.recheckGen = (st.recheckGen || 0) + 1;
  Promise.all([...st.mods.keys()].map((k) => setupCheckMod(k, true)).concat(setupCheckFriendMods())).then(() => {
    if (gen !== st.recheckGen) return;  // (changed again meanwhile)
    st.recheckBefore = null;
    st.modChanges = setupModChanges(before);
    setupChanged();
    if (st.rerender) st.rerender();  // (the players' mods card too)
    if (point) setupAttention({ changed: true });
  });
}
// "What changed" in Manage Mods: for each mod picked, the mods it brought that it no longer needs,
// and the new ones it needs, here (e.g. "Lithostitched was removed: Terralith doesn't need it on Forge 1.21.11").
function setupModChanges(before) {
  const out = [];
  for (const [k, was] of before) {
    const e = setupState.mods.get(k);
    if (!e) continue;
    const now = e.needs || [];
    const how = e.datapack ? tf("{name}'s datapack doesn't need it", { name: e.name })
      : e.bad && !now.length ? tf("{name} has no build for {where}, so nothing needs it now", { name: e.name, where: e.where })
        : tf("{name} doesn't need it on {where}", { name: e.name, where: e.where });
    for (const d of was.filter((x) => !now.includes(x))) out.push(tf("{mod} was removed: {why}.", { mod: d, why: how }));
    for (const d of now.filter((x) => !was.includes(x))) out.push(tf("{mod} was added: {name} needs it on {where}.", { mod: d, name: e.name, where: e.where }));
  }
  return out;
}
// A mod picked for players: whether it has a build for this server type and Minecraft version (checked
// again when either changes; a modpack's own mods for players come with the pack and aren't).
function setupCheckFriendMods() {
  const st = setupState;
  const v = setupModVersion();
  if (!isOwner()) return Promise.resolve();
  return Promise.all([...st.clientMods.keys()].filter((k) => !(st.clientMeta.get(k) || {}).fromPack).map(async (key) => {
    const meta = st.clientMeta.get(key) || {};
    st.clientMeta.set(key, meta);
    const r = await api(`/api/hub/mods/requires?id=${encodeURIComponent(key)}&loader=${encodeURIComponent(st.loader)}` +
      (v ? `&version=${encodeURIComponent(v)}` : "") + (meta.channel && meta.channel !== "release" ? `&channel=${meta.channel}` : "")).catch(() => null);
    if (r && st.clientMods.has(key)) {
      if (meta.unnamed && r.project && r.project.name) { st.clientMods.set(key, r.project.name); meta.unnamed = false; }
      meta.bad = r.compatible ? "" : r.reason;
      meta.resolvedChannel = r.channel || null;
      meta.projectKey = r.project && r.project.id ? `${key.startsWith("curseforge:") ? "curseforge" : "modrinth"}:${r.project.id}` : null;
    }
  }));
}
// The mod managers that need you, and why ("" when nothing does): a mod that can't be used as it is
// (no build for this server type and version, or what it needs has none), a mod to download by
// hand; for players, one of their mods with no build. Its button glows while it does.
function setupServerAttention() {
  const st = setupState;
  const bad = [...st.mods.values()].filter((m) => m.bad).length, hand = setupHandMissing().length;
  return [bad ? tf("{n} mod(s) can't be used as they are", { n: bad }) : "", hand ? tf("{n} mod(s) must be downloaded from CurseForge", { n: hand }) : "",
    fileCheckBad(st.fileCheck, "server") ? t("the server wouldn't start with these mods") : "",
    setupFriendsAttention()].filter(Boolean).join("; ");  // (one mod list: the players' mods are in it too)
}
function setupFriendsAttention() {
  const st = setupState;
  const bad = [...st.clientMods.keys()].filter((k) => (st.clientMeta.get(k) || {}).bad).length;
  return [bad ? tf("{n} of the players' mods can't be used as they are", { n: bad }) : "",
    fileCheckBad(st.fileCheck, "client") ? t("players' Minecraft wouldn't start with these mods") : ""].filter(Boolean).join("; ");
}
// After a change of server type or version (`changed`), or when Manage Mods is closed: the page
// scrolls to the mod manager that needs you, the server's first, then the players'.
// Change version on the setup page: held versions are kept here (by the mod's own key) and go in
// the new server's settings. `projectKey` is the mod's own key ("modrinth:<id>"), once looked up.
function setupVersions(rowKey, projectKey, source) {
  const st = setupState;
  if ((source !== "modrinth" && source !== "curseforge") || !isOwner()) return null;
  let own = projectKey;
  const pin = own ? st.pins.get(own) : null;
  const lookup = projectKey || (source === "curseforge" || rowKey.startsWith("curseforge:") ? rowKey : `modrinth:${rowKey}`);
  return {
    key: projectKey, held: pin ? pin.version : projectKey ? null : undefined,
    cacheKey: `${lookup}|${st.loader}|${setupModVersion() || ""}`,
    load: async () => {
      const d = await api(`/api/hub/mods/versions?key=${encodeURIComponent(lookup)}&loader=${encodeURIComponent(st.loader)}` +
        (setupModVersion() ? `&minecraft=${encodeURIComponent(setupModVersion())}` : ""));
      own = d.key;
      const held = st.pins.get(d.key);
      return { ...d, held: held ? held.version : null };
    },
    apply: async (version, label) => {
      if (!own) return false;
      if (version) st.pins.set(own, { version, number: label, minecraft: setupModVersion() || "" });
      else st.pins.delete(own);
      toast(version ? tf("Version {label} picked: the server is made with it, and updates leave it there.", { label }) : "It follows the newest build again.");
      setupChanged();
      return true;
    },
  };
}
const setupHeld = (projectKey) => { const p = projectKey && setupState.pins.get(projectKey); return p ? p.number || t("a picked version") : null; };
const setupPins = () => Object.fromEntries([...setupState.pins].map(([k, p]) => [k, { version: p.version, minecraft: p.minecraft || "" }]));

// Will the new server's mods start, and players' (the mod loader's own check, on the files): checked
// again a moment after each change. Create my server waits for it; when something's wrong, the mod
// manager that has it glows and the page goes there.
// Creating a server, step by step (Daemon.run_setup's job.progress): what each step is called, and
// how far along it is for the steps list and the progress bar.
const SETUP_STEP_TEXT = {
  pack: "Downloading the modpack", plan: "Choosing the mods' files", manual: "Waiting for mods you download by hand",
  java: "Getting Java", mods: "Downloading the mods", runtime: "Downloading the Minecraft server",
  boot: "Starting the server once to check it works",
};
function setupSteps(progress) {
  const p = progress || {};
  const steps = (Array.isArray(p.steps) ? p.steps : []).filter((s) => SETUP_STEP_TEXT[s]);
  const at = steps.indexOf(p.step);
  const items = steps.map((key, i) => ({ key, text: t(SETUP_STEP_TEXT[key]),
    state: at < 0 || i > at ? "later" : i < at ? "done" : "now" }));
  const counted = at >= 0 && p.total > 0;
  const part = counted ? Math.min(1, Math.max(0, (Number(p.done) || 0) / p.total)) : 0;
  return {
    items,
    value: steps.length && at >= 0 ? (at + part) / steps.length : 0,
    label: at < 0 ? "" : items[at].text + (counted ? ": " + t("{0} of {1}").replace("{0}", Number(p.done) || 0).replace("{1}", p.total) : ""),
  };
}
function drawSetupSteps(box, progress) {
  const s = setupSteps(progress);
  refill(box, JSON.stringify(s), s.items.length ? [
    h("progress", { class: "setup-bar", max: "1", value: String(s.value), "aria-valuetext": s.label, "aria-label": t("Creating your server") }),
    h("p", { class: "small", role: "status" }, s.label),
    h("ol", { class: "setup-steps" }, s.items.map((x) => h("li", { class: x.state, ...(x.state === "now" ? { "aria-current": "step" } : {}) },
      h("span", { class: "step-mark" }, x.state === "done" ? "✓" : ""), x.text))),
  ] : null);
}

function setupCheckBody() {
  const st = setupState;
  const body = { loader: st.loader, minecraft: st.minecraft, friends: !!st.friends,
    mods: [...st.mods].filter(([, m]) => m.explicit && m.required).map(([k]) => k),
    optional_mods: [...st.mods].filter(([, m]) => m.explicit && !m.required).map(([k]) => k),
    client_mods: st.friends ? [...st.clientMods.keys()] : [],
    mod_channels: setupModChannels(),
    datapacks: setupDatapacks(), pins: setupPins() };
  if (st.modpack) {
    body.modpack_version = st.modpack.version_id;
    body.modpack_exclude = [...(st.modpack.removed instanceof Set ? st.modpack.removed : [])];
  }
  return body;
}
let setupCheckTimer = null;
function setupScheduleCheck() {
  clearTimeout(setupCheckTimer);
  setupCheckTimer = setTimeout(setupFileCheck, 900);
}
async function setupFileCheck() {
  const st = setupState;
  const body = setupCheckBody();
  const moddable = st.loader && st.loader !== "vanilla" && !runsPlugins(st.loader);
  if (!moddable || !isOwner() || (!body.mods.length && !body.optional_mods.length && !body.client_mods.length && !body.modpack_version)) {
    if (st.fileCheck) { st.fileCheck = null; st.fileCheckFor = ""; setupCheckShown(); }
    return;
  }
  const sig = JSON.stringify(body);
  if (sig === st.fileCheckFor) return;  // (each set of choices is checked once)
  st.fileCheckFor = sig;
  st.fileCheck = { running: true };
  setupCheckShown();
  let found;
  try {
    const result = await runFileCheck("setup", "/api/hub/mods/filecheck", body, (j) => {
      if (st.fileCheck && st.fileCheck.running) {
        st.fileCheck.progress = j.total ? tf("{done} of {total}", { done: j.done, total: j.total }) : "";
        refreshModManager("setup-server-mods"); refreshModManager("setup-friend-mods");
      }
    });
    if (result === null || st.fileCheckFor !== sig) return;
    found = { result };
  } catch (e) {
    if (st.fileCheckFor !== sig) return;
    found = { error: e.message };
  }
  st.fileCheck = found;
  setupCheckShown();
  if (fileCheckBad(found)) setupAttention({ changed: true });
}
function setupCheckShown() {
  const st = setupState;
  const players = fileCheckBad(st.fileCheck, "client");
  if (players !== !!st.playersShownBad && st.rerender) {  // (the friends' card, and its button, are drawn with the form)
    st.playersShownBad = players;
    st.rerender();
  } else if (st.renderCreate) st.renderCreate();
  if (st.onChange) st.onChange();
  refreshModManager("setup-server-mods");
}
function setupAttention({ changed = false } = {}) {
  const which = changed && setupServerAttention() ? "setup-manage-mods" : null;
  if (!which) return;
  requestAnimationFrame(() => {
    const b = document.getElementById(which);
    if (b && !browserOpen && !modManagerOpen) b.scrollIntoView({ block: "center", behavior: lessMotion() ? "auto" : "smooth" });
  });
}

// A failed job's message, with where its details were written (and a button to open that folder).
function failureText(message, sid) {
  const [what, where] = String(message || "").split("\nThe details are in ");
  if (!where) return what;
  return h("span", {}, what, h("div", { class: "small mt-s" }, "The details are in ", h("code", { class: "path" }, where),
    isOwner() && hubInfo && hubInfo.local && sid ? [" ", h("button", { type: "button", class: "link-btn", onclick: () =>
      api(`/api/servers/${sid}/open`, { method: "POST", body: { what: "reports" } }).catch((e) => toast(e.message, true)) }, "Open the folder")] : null));
}

// Aikar's flags: tuned garbage collection so big heaps don't cause lag spikes. Offered when a
// server gets more than 16 GB.
const AIKAR_ABOVE_GB = 16;
const memoryGb = (text) => { const m = /^(\d+)([MG])$/i.exec(String(text || "").trim()); return m ? Number(m[1]) / (m[2].toUpperCase() === "M" ? 1024 : 1) : 0; };
function offerAikar(gb, accept, decline = () => {}) {
  closeToast("aikar-offer");
  if (skippedWarnings().includes("aikar")) { decline(); return; }  // "No thanks, don't ask again"
  const again = h("input", { type: "checkbox" });
  stickyToast("aikar-offer", [
    h("strong", {}, tf("{gb} GB: use Aikar's flags?", { gb })),
    h("span", { class: "small" }, "With this much memory, Java's default garbage collection can pause the server for long enough to cause lag spikes. " +
      "Aikar's flags are widely used settings that keep those pauses short. Recommended."),
    h("div", { class: "row mt-s" },
      h("button", { class: "btn small primary", onclick: () => { closeToast("aikar-offer"); accept(); } }, "Use them"),
      h("button", { class: "btn small ghost", onclick: () => { if (again.checked) skipWarning("aikar"); closeToast("aikar-offer"); decline(); } }, "No thanks"),
      h("a", { class: "small", href: "https://docs.papermc.io/paper/aikars-flags", target: "_blank", rel: "noopener noreferrer" }, "What are they? ↗")),
    h("label", { class: "row small mt-s dont-ask" }, again, "Don't ask me again (No thanks)")]);
}

// A new server is ready: its dashboard, or the friends' invite when it was made with friends.
const SETUP_FOLLOWUP_KEY = "craft-conductor-setup-followup";
let setupFollowup = (() => { try { return JSON.parse(sessionStorage.getItem(SETUP_FOLLOWUP_KEY)) || null; } catch (_) { return null; } })();
function saveSetupFollowup(value) {
  setupFollowup = value;
  try { if (value) sessionStorage.setItem(SETUP_FOLLOWUP_KEY, JSON.stringify(value)); else sessionStorage.removeItem(SETUP_FOLLOWUP_KEY); } catch (_) { /* private mode */ }
}
// A modpack's own server settings count over what was chosen: said once it's made, with the way to them (#632).
const PLAY_WORDS = { peaceful: "Peaceful", easy: "Easy", normal: "Normal", hard: "Hard",
  survival: "Survival", creative: "Creative", adventure: "Adventure", spectator: "Spectator" };
const SETTING_NAMES = { "server-port": "Port", motd: "Server name", "max-players": "Max players", difficulty: "Difficulty", gamemode: "Game mode" };
// It's said once: by the setup page, or when the server is next opened by whoever pressed Create my server and left that
// page (#658). This browser keeps, for each server, that it's still to be said ("due"), or that it was ("said": a setup page
// that's open in another tab doesn't say it again).
function packsSettingsNote(sid, value) {
  const key = `craft-conductor-packs-settings:${sid}`;
  try {
    if (value === undefined) return localStorage.getItem(key);
    if (value) localStorage.setItem(key, value); else localStorage.removeItem(key);
  } catch (_) { /* private mode: only the setup page says it */ }
  return null;
}
async function tellPacksSettings(opened = false) {
  const sid = server, settings = link("settings"), note = packsSettingsNote(sid);
  if (note === "said" || (opened && !(note === "due" && can("runtime.configure")))) return;
  const r = await api("/api/setup").catch(() => null);  // (not for everyone who may see the page)
  if (!r || packsSettingsNote(sid) === "said" || (opened && server !== sid)) return;
  const any = (r.replaced || []).length > 0;
  packsSettingsNote(sid, any ? "said" : null);
  if (!any) return;
  const line = ({ key, chosen, now, used_by: server }) => {
    if (key === "server-ip" && server) return tf("server-ip: the modpack has {now}, an address that this computer doesn't have, so it's left out.", { now });
    if (server === true) return tf("Port: the modpack wants {now}, which is already used here, so yours stays: {chosen}.", { now, chosen });  // (not said to them whose)
    if (server) return tf("Port: the modpack wants {now}, which {server} uses, so yours stays: {chosen}.", { now, server, chosen });
    if (key === "online-mode" && now === "false") return t("online-mode is off: anyone can join with any name.");  // (as Check my setup says it)
    const p = r.properties_schema.find((x) => x.key === key);
    if (!p && !Object.hasOwn(SETTING_NAMES, key)) return tf(now ? "{setting}: the modpack sets {now}." : "{setting}: the modpack has its own.", { setting: key, now });  // (no page has it, #731)
    const shown = (v) => (p && p.kind === "bool" ? t(v === "true" ? "On" : "Off")
      : key === "difficulty" || key === "gamemode" ? t(PLAY_WORDS[v] || v)
        : key === "level-type" ? t((WORLD_TYPES.find(([w]) => w === `minecraft:${v}`) || [v, v])[1]) : v);
    return tf(!now ? "{setting}: the setup page had {chosen}, the modpack leaves it empty."
      : chosen ? "{setting}: the setup page had {chosen}, the modpack sets {now}." : "{setting}: it was empty on the setup page, the modpack sets {now}.",
      { setting: t(p ? p.label : SETTING_NAMES[key]), chosen: shown(chosen), now: shown(now) });
  };
  stickyToast("pack-settings", [h("strong", {}, "The modpack has its own server settings"),
    h("ul", r.replaced.length > 6 ? { class: "small wl-scroll", tabindex: "0" } : { class: "small" }, r.replaced.map((x) => h("li", {}, line(x)))),
    h("div", { class: "row mt-s" },
      h("button", { class: "btn small primary", onclick: () => { closeToast("pack-settings"); location.hash = settings; } }, "Server settings"),
      h("button", { class: "btn small ghost", onclick: () => closeToast("pack-settings") }, "Got it"))]);
}
let finishingSetup = false;
async function setupFinished() {
  if (!location.hash.endsWith("/setup")) return;  // already on its way (status and job-done both call this)
  if (finishingSetup) return;
  tellPacksSettings();
  const job = status && status.last_job;
  if (job && job.name === "set up server" && !job.ok) {  // (it failed, though everything is installed: only its message, and the Dashboard, #623)
    if (setupFollowup && setupFollowup.id === server) {
      saveSetupFollowup(null);
      setupState.remoteAfterCreate = false;
    }
    setupState.friendsFor = null;
    location.hash = link("dashboard");
    return;
  }
  if (setupFollowup && setupFollowup.id === server && setupFollowup.remote) {
    finishingSetup = true;
    saveSetupFollowup({ ...setupFollowup, phase: "phones" });
    await act(() => api("/api/hub/network/apply", { method: "POST" }));
    location.hash = link("dashboard");
    resumeSetupFollowup();
    finishingSetup = false;
    return;
  }
  if (setupFollowup && setupFollowup.id === server) {
    setupState.friendsFor = setupFollowup.friends ? server : null;
    saveSetupFollowup(null);
  }
  if (setupState.friendsFor !== server) { location.hash = link("dashboard"); return; }  // the job's toast says it's ready
  setupState.friendsFor = null;
  toast("Your server is ready. Here's your friends' invite.");
  location.hash = link("friends");
}
function resumeSetupFollowup() {
  const next = setupFollowup;
  if (!next || next.phase !== "phones" || next.id !== server || PHONE) return;
  openRemoteAccess({ setup: false, doneLabel: next.friends ? "Continue to Friends" : "Finish setup", onDone: () => {
    saveSetupFollowup(null);
    setupState.remoteAfterCreate = false;
    setupState.friendsFor = null;
    location.hash = `#s/${next.id}/${next.friends ? "friends" : "dashboard"}`;
  } });
}
