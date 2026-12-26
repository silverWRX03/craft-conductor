"use strict";
// The control panel: Uninstall Craft Conductor. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// ------------------------------------------------------------------- Uninstall Craft Conductor… (roadmap 38)
// Craft Conductor settings → About & updates. The plan (uninstall.py's: what goes, what stays, what's left
// for you) with every box off; Delete my servers and worlds asks again, naming how many; Uninstall, with the
// password typed again, shows each step and then the report, which stays on the page after Craft Conductor
// has closed. The request carries only the tick boxes: every path comes from Craft Conductor itself.
const UNINSTALL_BOXES = [["servers", "Delete my servers and worlds"], ["backups", "Delete my backups"],
  ["exports", "Delete my exports"], ["games", "Delete the games it set up in launchers"], ["keep_lockbox_key", "Keep the backup lock key"]];
const UNINSTALL_MARK = { working: "› ", done: "✓ ", failed: "⚠ ", left: "ℹ ", kept: "– " };
const howMany = (n, one, many) => (n === 1 ? t(one) : t(many)).replace("{n}", n);

function openUninstall() {
  if ($("#uninstall")) return;
  const ticks = Object.fromEntries(UNINSTALL_BOXES.map(([key]) => [key, false]));
  let plan = null, error = "", busy = false, stopPlayers = false;
  let asked = 0, current = false, agreed = false;  // (current: the list on the screen is the one for these boxes)
  const pin = !!(hubInfo && hubInfo.auth && hubInfo.auth.mode === "pin");
  const box = h("div", { class: "modal uninstall" });
  const close = () => { const m = $("#uninstall"); if (m) m.remove(); };
  const password = h("input", { type: "password", id: "uninstall-password", autocomplete: "current-password", inputmode: pin ? "numeric" : null });
  password.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); start(); } });
  const load = async () => {
    const mine = ++asked;
    current = false;  // (Uninstall is off until the new list is there: it does what the boxes say, and that has to be read first)
    render();
    const q = UNINSTALL_BOXES.filter(([key]) => ticks[key]).map(([key]) => `&${key}=1`).join("");
    let next;
    try { next = await api(`/api/hub/uninstall?lang=${LANG}${q}`); } catch (e) {
      if (mine !== asked) return;
      if (e instanceof Unauthorized) { close(); return; }
      error = e.message;
      render();
      return;
    }
    if (mine !== asked || !box.isConnected) return;  // (another box was ticked meanwhile: its list is on the way; or the window was closed)
    if (ticks.servers && !agreed && next.servers) {  // (how many go is only known with the box ticked)
      const yes = await ask(t("Delete {servers} and {worlds} for good?")
        .replace("{servers}", howMany(next.servers, "1 server", "{n} servers")).replace("{worlds}", howMany(next.worlds, "1 world", "{n} worlds"))
        + "\n\n" + t("That's {names}, with their worlds and everything Craft Conductor put in their folders. Their backups stay unless you tick Delete my backups too.").replace("{names}", next.server_ids.join(", ")),
      { ok: "Delete them", cancel: "Keep them", danger: true, safe: true });
      if (!yes) { ticks.servers = false; await load(); return; }
      agreed = true;
      if (mine !== asked) return;
    }
    plan = next;
    error = "";
    current = true;
    render();
  };
  const tick = async (key, input) => {
    ticks[key] = input.checked;
    if (key === "servers") agreed = false;
    await load();
  };
  const start = async () => {
    if (busy || !plan || !current) return;
    if (!password.value) { error = pin ? "Type your PIN again" : "Type your password again"; render(); password.focus(); return; }
    busy = true;
    render();
    let started = null;
    try {
      started = await api(`/api/hub/uninstall?lang=${LANG}`, { method: "POST", body: { ...ticks, stop_players: stopPlayers, password: password.value } });
    } catch (e) {
      busy = false;
      if (e instanceof Unauthorized) { close(); return; }
      if (e.confirm === "players") await load();  // (someone joined: the list says who, and the box to stop them anyway)
      error = e.message;
      render();
      return;
    }
    uninstallProgress(box, started.id);
  };
  // Each part in three groups, by what happens to it (kept, as uninstall.py says; "listed…", in every language, for
  // what it can't remove; the rest removes, deletes or switches off): one line each, the details and folders behind its ⓘ.
  const fate = (p) => p.kept ? "kept" : p.action.startsWith("listed") ? "listed" : "goes";
  const details = (p) => infoTip(p.action,
    p.paths.length ? h("span", { class: "uninstall-paths" }, p.paths.map((x) => h("code", {}, x)),
      p.more ? h("span", { class: "muted" }, t("…and {n} more").replace("{n}", p.more)) : null) : null);
  const part = (p) => h("li", {}, h("strong", {}, p.label), " ", details(p));
  const todo = (p) => p.manual ? h("li", {}, p.manual)  // (it names the part itself: "Remove the program: …")
    : h("li", {}, h("strong", {}, p.label), ": ", p.action.replace(/^listed( for you)?: /, ""));
  // The dialog is drawn once. A refresh of the plan (a box ticked, a player joining) changes only the parts
  // that show it, in place: the Uninstall button, the password and the boxes are never replaced under the
  // pointer or the keyboard focus, which lost a click (#477).
  const runningBox = h("div"), planBox = h("div"), errorBox = h("div");
  const stop = h("input", { type: "checkbox" });
  stop.addEventListener("change", () => { stopPlayers = stop.checked; });
  const stopWords = h("span");
  const stopRow = h("label", { class: "row check-row small hidden" }, stop, stopWords);
  const tickBoxes = UNINSTALL_BOXES.map(([key, label]) => {
    const input = h("input", { type: "checkbox" });
    input.addEventListener("change", () => tick(key, input));
    return { key, input, row: h("label", { class: "row check-row small" }, input, h("span", {}, label)) };
  });
  const lockWarning = h("p", { class: "small warn-text hidden" }, "Without the backup lock key, the locked parts of your backups (passwords, keys, IP bans, logs) won't open. The rest still restores. To keep the key, tick Keep the backup lock key.");
  const startButton = h("button", { class: "btn danger", onclick: start }, "Uninstall");
  const cancelButton = h("button", { class: "btn ghost", onclick: close }, "Cancel");
  let built = false;
  const render = () => {
    if (!plan) {
      built = false;
      fill(box, h("h2", { id: "uninstall-title" }, "Uninstall Craft Conductor"),
        error ? h("p", { class: "bad-text", role: "alert" }, error) : h("p", { class: "muted" }, "Looking at what Craft Conductor added to this computer…"),
        h("div", { class: "row mt-s" }, h("button", { class: "btn ghost", onclick: close }, "Cancel")));
      return;
    }
    if (!built) {
      built = true;
      fill(box,
        h("h2", { id: "uninstall-title" }, "Uninstall Craft Conductor"),
        h("p", {}, "This removes the program, its settings and its changes to this computer and your router. Nothing is removed until you press Uninstall."),
        runningBox, stopRow, planBox,
        h("h3", {}, "What goes too"),
        h("div", { class: "uninstall-boxes" }, tickBoxes.map((x) => x.row)),
        lockWarning,
        h("label", { for: "uninstall-password", class: "mt" }, pin ? "Type your PIN again" : "Type your password again"), password,
        errorBox,
        h("div", { class: "row mt-s" }, startButton, cancelButton));
    }
    const absent = [...new Set(plan.parts.filter((p) => !p.present).map((p) => t(p.label)))];
    const here = plan.parts.filter((p) => p.present);
    // (what stays of the servers or backups, behind a link, is for them too: said before Uninstall is pressed, #643)
    const kept = here.filter((p) => fate(p) === "kept"), listed = here.filter((p) => fate(p) === "listed" || fate(p) === "goes" && p.manual);
    const players = plan.running.filter((s) => s.players !== 0);  // (null: left running from before, not known, #609)
    refill(runningBox, JSON.stringify([plan.running, LANG]), plan.running.length ? h("div", { class: "notice warn" },
      h("p", { class: "small" }, plan.running.some((s) => s.left)
        ? "First, the running servers are stopped cleanly (players on them are told in game and given a minute, except where it says they can't be told):"
        : "First, the running servers are stopped cleanly (players on them are told in game and given a minute):"),
      h("ul", { class: "small" }, plan.running.map((s) => h("li", {}, h("span", { translate: "no" }, s.name), s.left ? ` (${t("still running from before: its players can't be told first")})` : s.players ? ` (${howMany(s.players, "1 player on", "{n} players on")})` : "")))) : null);
    stopRow.classList.toggle("hidden", !players.length);
    stopWords.textContent = t(players.some((s) => s.left) ? "Stop them anyway, also where players can't be told first" : "Stop them anyway: the players are told in game and given a minute");
    stop.checked = stopPlayers;
    stop.disabled = busy;
    refill(planBox, JSON.stringify([plan.parts, LANG]), [
      h("h3", {}, "Removed", absent.length ? infoTip(t("Not here, nothing to do: ") + absent.join(", ")) : null),
      h("ul", { class: "uninstall-plan small" }, here.filter((p) => fate(p) === "goes").map(part)),
      kept.length ? [h("h3", {}, "Kept, unless you tick it below"),
        h("ul", { class: "uninstall-plan small" }, kept.map(part))] : null,
      listed.length ? [h("h3", {}, "For you to do"),
        h("ul", { class: "uninstall-plan small" }, listed.map(todo))] : null]);
    for (const x of tickBoxes) { if (x.input.checked !== ticks[x.key]) x.input.checked = ticks[x.key]; x.input.disabled = busy; }
    lockWarning.classList.toggle("hidden", !plan.lockbox_warning);
    refill(errorBox, error, error ? h("p", { class: "bad-text", role: "alert" }, error) : null);
    startButton.disabled = busy || !current;
    startButton.textContent = t(busy ? "Uninstalling…" : "Uninstall");
    cancelButton.disabled = busy;
  };
  document.body.append(h("div", { class: "modal-backdrop", id: "uninstall", role: "dialog", "aria-modal": "true", "aria-labelledby": "uninstall-title" }, box));
  render();
  load();
}

// Uninstall pressed: from here on the page asks Craft Conductor only how it's going (uninstalling), and
// keeps what it was told: the report is drawn from the last answer, never asked for again.
function uninstallProgress(box, id) {
  uninstalling = true;
  clearTimers();
  hideGuide();
  const steps = h("ul", { class: "update-steps uninstall-steps small", role: "status", "aria-live": "polite" });
  const drawSteps = (list) => fill(steps, (list || []).map((s) => h("li", { class: s.status }, UNINSTALL_MARK[s.status] || "· ", t(s.label))));
  fill(box, h("h2", { id: "uninstall-title" }, "Uninstalling Craft Conductor…"),
    h("progress", { "aria-label": "Uninstalling Craft Conductor" }), steps,
    h("p", { class: "small muted" }, "Keep this page open: the report shows here when it's done, and stays after Craft Conductor has closed."));
  let misses = 0;
  const tick = async () => {
    let d = null;
    try {
      const res = await fetch(`/api/hub/uninstall/progress?id=${encodeURIComponent(id)}`,
        { credentials: "same-origin", cache: "no-store", headers: { "X-CRAFT-CONDUCTOR": "1" } });
      if (res.ok) d = await res.json();
    } catch (_) { /* not answering */ }
    if (!d) {
      if (++misses >= 10) {
        fill(box, h("h2", { id: "uninstall-title" }, "Craft Conductor closed before this page got the report"),
          h("p", {}, "If anything was left for you to do, the report is in your Downloads folder: Craft Conductor uninstall report.txt."), steps);
        return;
      }
      setTimeout(tick, 1000);
      return;
    }
    misses = 0;
    drawSteps(d.steps);
    if (d.state === "running") { setTimeout(tick, 1000); return; }
    uninstallReport(box, d, steps);
  };
  tick();
}

function uninstallReport(box, d, steps) {
  const r = d.report;
  if (!r) {
    fill(box, h("h2", { id: "uninstall-title" }, "The uninstall stopped"), h("p", { class: "bad-text" }, d.error), steps);
    return;
  }
  const section = (title, items) => items.length ? [h("h3", {}, title), h("ul", { class: "uninstall-report small" }, items.map((x) => h("li", {}, x)))] : [];
  fill(box,
    h("h2", { id: "uninstall-title" }, r.failed.length ? "Craft Conductor has been removed, but not everything could be" : "Craft Conductor has been removed from this computer"),
    h("p", { class: "small muted" }, "Craft Conductor closes now. This report stays here: close the page when you're done with it."),
    steps,
    ...section("Removed", r.removed), ...section("Kept", r.kept), ...section("Couldn't be removed", r.failed),
    ...section("Left for you to do", r.manual),
    r.removed.length ? null : h("p", {}, "Nothing was removed."),
    r.saved ? h("p", { class: "small" }, t("This report is saved in {path}").replace("{path}", r.saved))
      : r.save_error ? h("p", { class: "small bad-text" }, r.save_error) : null);
}
