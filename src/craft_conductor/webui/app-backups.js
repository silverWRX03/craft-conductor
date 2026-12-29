"use strict";
// The control panel: the Backups and Java pages. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

views.backups = () => {
  const list = h("div");
  const cloudBox = h("div");
  // Cloud backups (cloud.py): how each backup's copy is going (asked with the page's status), and what's
  // in the cloud (asked of the cloud only at first, after a copy finished, and on Try again).
  // (cloudList: null until it's known; `again`: Try again was pressed)
  let cloud = null, cloudList = null, wantList = true, doneKey = null, looking = false, again = false;
  const loadCloud = async () => {
    const r = await api("/api/backups/cloud").catch(() => null);
    if (!r) return null;
    const done = Object.entries(r.copies).filter(([, c]) => c.state === "done").map(([n]) => n).sort().join("|");
    if (doneKey !== null && done !== doneKey) wantList = true;
    doneKey = done;
    cloud = r;
    if (wantList && r.connected) lookInCloud();
    return r;
  };
  // The cloud's own answer can take minutes, without the internet say: nothing else on the page waits for it (#843).
  const lookInCloud = async () => {
    if (looking) return;  // (wantList stays: asked once more after this one)
    looking = true; wantList = false;
    const r = await api("/api/backups/cloud?list=1").catch(() => null);
    looking = false;
    if (!r) wantList = true;
    else if (r.connected) { cloudList = r.error ? { error: r.error } : r.backups || []; again = false; }
    if (r && list.isConnected) load();
  };
  const label = h("input", { placeholder: "label (optional)", "aria-label": t("Backup label (optional)") });
  const settingsBody = h("div");
  // Asked again when a job finished, when the server stopped or started (Restore… is for a stopped server), and
  // while a copy goes to the cloud; not with every status: the list was rebuilt each time, and the keyboard
  // focus (on Restore…, say) was lost every few seconds.
  // (`shownStopped`: whether the server was stopped at the last status seen here; null before the page's first
  // status. Only a stop or a start matters, so starting → running, or the page's first status, asks nothing, #474)
  let shownStopped = null, copying = false, asked = 0;
  // Restore… is for a stopped server: set on the buttons there, not by drawing the list again. A list drawn
  // before the page's first status came was drawn again when it came, and the focus on it was lost (#505).
  const restoreFor = (stopped) => {
    for (const b of list.querySelectorAll('button[data-fkey^="restore:"]')) {
      b.disabled = !stopped || !can("backups.restore");
      b.title = !can("backups.restore") ? t("Restoring backups is the owner's (or someone they gave it to).") : stopped ? "" : t("Stop the server first");
    }
  };
  const makes = can("backups.make");  // (the list and a new backup; keeping fewer and an export are permissions of their own)
  const load = async () => {
    if (!makes) return;
    const mine = ++asked;  // (only the latest answer is shown: an older one arriving late doesn't undo it)
    const [r, c] = await Promise.all([api("/api/backups").catch(() => null), loadCloud()]);
    if (!r || mine !== asked || !list.isConnected) return;
    copying = !!(c && Object.values(c.copies || {}).some((x) => x.state === "uploading" || x.state === "waiting"));
    const stopped = !!(status && status.state === "stopped");
    if (status) shownStopped = stopped;
    const inCloud = new Set(Array.isArray(cloudList) ? cloudList.map((x) => x.name) : []);
    const own = Array.isArray(cloudList) ? cloudList.filter((x) => x.own !== false).map((x) => x.name).sort() : [];
    // (the Cloud column: for a server that copies there, or has copies there)
    const on = c && c.connected && (c.on || inCloud.size || Object.keys(c.copies).length) ? c : null;
    const copyNow = (b) => act(() => api("/api/backups/cloud/copy", { method: "POST", body: { name: b.name } }).then(load));
    const cloudCell = (b) => {
      const st = on.copies[b.name];
      if (st && st.state === "uploading") return h("div", { class: "cloud-st up" },
        h("span", {}, ccSvg("cloudUp", "cc-inline-icon"), t("Uploading {pct}%").replace("{pct}", st.pct || 0)), pctBar(st.pct || 0, "bar cloud-mini"));
      if (st && st.state === "waiting") return h("span", { class: "cloud-st muted" }, ccSvg("lag", "cc-inline-icon"), "Waiting");
      if (st && st.state === "failed") return h("div", { class: "cloud-st stack" },
        h("div", { class: "row" }, h("span", { class: "tag warn" }, ccSvg("warn", "cc-inline-icon"), "Not copied"),
          h("button", { type: "button", class: "link-btn small", "data-fkey": "copy:" + b.name, onclick: () => copyNow(b) }, "Try again")),
        h("div", { class: "small muted cloud-why" }, st.error));
      // (#404: its copy there was deleted to keep the number of copies, now or before: older than every copy it has there itself,
      // not another computer's: #781)
      if ((st && st.state === "pruned") || (!inCloud.has(b.name) && own.length && b.name < own[0] && own.length >= (on.keep || Infinity)))
        return h("span", { class: "cloud-st muted", title: t("Only the newest {n} copies are kept in {cloud}").replace("{n}", on.keep).replace("{cloud}", on.label) }, "Not kept there");
      if ((st && st.state === "done") || inCloud.has(b.name)) return h("span", { class: "cloud-st ok-text" }, ccSvg("cloudCheck", "cc-inline-icon"), t("In {cloud}").replace("{cloud}", on.label));
      if (cloudList === null) return h("span", { class: "cloud-st muted" }, "Looking…");
      return h("button", { type: "button", class: "link-btn small", "data-fkey": "copy:" + b.name, title: t("Copy this backup to {cloud} now").replace("{cloud}", on.label), onclick: () => copyNow(b) }, "Copy now");
    };
    renderCloud(r.backups);
    const checked = (c) => !c ? h("span", { class: "muted small" }, "not checked")
      : c.ok ? h("span", { class: "small ok-text", title: c.detail }, "✓ checked")
        : h("span", { class: "small bad-text", title: c.detail }, "✗ ", t(c.detail));
    const rollBack = async (b) => {
      const c = await api(`/api/backups/changes?name=${encodeURIComponent(b.name)}`).catch(() => null);
      const undo = c && c.undo, noWorld = !!b.holds && !b.holds.includes("world");
      // (what the backup doesn't hold stays, and Minecraft's version goes back all the same: said here, #704)
      const others = BACKUP_PARTS.filter(([key]) => b.holds && !b.holds.includes(key) && !(c ? ["world", "mods", "secrets", "logs"] : ["secrets", "logs"]).includes(key));
      const stays = [...((c && c.stays) || []).map((x) => t(x)),
        others.length ? tf("Not in this backup, so it stays as it is now: {parts}", { parts: others.map(([, text]) => t(text)).join(", ") }) : null]
        .filter(Boolean).map((x) => "\n\n" + x).join("");
      const msg = !c || !c.snapshot
        ? tf("Replace the server's files with {name}? Anything since then is lost. (An older backup: afterwards, run an update check to put the mod list right.)", { name: b.name })
        : undo.length ? tf("Roll the whole server back to {time}? This undoes:", { time: fmtTime(b.time) }) + "\n\n" + undo.slice(0, 12).map((x) => "• " + t(x)).join("\n")
          + (undo.length > 12 ? "\n• " + tf("…and {n} more", { n: undo.length - 12 }) : "") + (noWorld ? "" : "\n\n" + t("World changes since then are lost too."))
          : noWorld ? tf("Roll the whole server back to {time}? Nothing that this backup holds has changed since then.", { time: fmtTime(b.time) })
          : tf("Roll the whole server back to {time}? Nothing but the world has changed since then; world changes since then are lost.", { time: fmtTime(b.time) });
      if (!can("backups.restore")) { toast("Restoring backups is the owner's (or someone they gave it to).", true); return; }
      if (await ask(msg + stays, { ok: c && c.snapshot ? "Roll back" : "Restore", danger: true }))
        act(() => api("/api/backups/restore", { method: "POST", body: { name: b.name } }), "Rolling back…");
    };
    const openRestoreChoice = (b) => {
      if ($("#restore-choice")) return;
      const noWorld = !!b.holds && !b.holds.includes("world"), noMods = !!b.holds && !b.holds.includes("mods");
      const close = () => { document.removeEventListener("keydown", onKey, true); const el = $("#restore-choice"); if (el) el.remove(); };
      const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } };
      document.addEventListener("keydown", onKey, true);
      const modal = h("div", { class: "modal-backdrop", id: "restore-choice", role: "dialog", "aria-modal": "true",
        "aria-labelledby": "restore-choice-title", onclick: (e) => { if (e.target === modal) close(); } },
        h("div", { class: "modal" },
          h("h2", { id: "restore-choice-title" }, "Restore from backup"),
          h("p", { class: "muted small" }, h("code", { translate: "no" }, b.name), ` · ${fmtTime(b.time)}`),
          h("div", { class: "choices two mt-s" },
            h("button", { type: "button", class: "choice", onclick: () => { close(); rollBack(b); } },
              h("strong", {}, b.snapshot ? "Roll back the whole server" : "Restore the whole server"),
              h("span", { class: "small muted" }, noWorld || noMods ? "Put back what this backup holds; the rest stays as it is now."
                : "Put the whole server (world, mods and settings) back to how it was in this backup.")),
            h("button", { type: "button", class: "choice", disabled: noWorld,
              onclick: () => { close(); openAreaRestore(b); } },
              h("strong", {}, "Put back an area…"),
              h("span", { class: "small muted" }, noWorld ? "This backup doesn't hold the world." : "Put back only part of the world; everything else stays as it is now."))),
          h("div", { class: "row mt" }, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
      document.body.append(modal);
      modal.querySelector(".choice").focus();
    };
    const openBackupDetails = (b) => {
      if ($("#backup-details")) return;
      const close = () => { document.removeEventListener("keydown", onKey, true); const el = $("#backup-details"); if (el) el.remove(); };
      const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); close(); } };
      document.addEventListener("keydown", onKey, true);
      const lockedSet = new Set(b.locked || []);
      const includedList = !b.holds
        ? h("p", { class: "small muted" }, "Full server backup (created before per-item tracking).")
        : h("ul", { class: "list small" }, BACKUP_PARTS.map(([key, text]) => {
            const isLocked = key === "secrets" || key === "logs";
            const has = isLocked ? lockedSet.has(key) : b.holds.includes(key);
            return h("li", {}, h("span", { class: has ? "ok-text" : "muted" }, has ? "✓" : "—"), " ",
              h("span", { class: has ? "" : "muted" }, text));
          }));
      const changesBlock = b.changes === null || b.changes === undefined ? null : [
        h("h4", { class: "mt" }, "Changes since the previous backup"),
        b.changes.length
          ? h("ul", { class: "list snapshot-changes small" }, b.changes.map((line) => h("li", { class: line.startsWith("+") ? "change-add" : line.startsWith("−") ? "change-rm" : "" }, line)))
          : h("p", { class: "small muted" }, "Only the world changed since the previous backup."),
      ];
      const modal = h("div", { class: "modal-backdrop", id: "backup-details", role: "dialog", "aria-modal": "true",
        "aria-labelledby": "backup-details-title", onclick: (e) => { if (e.target === modal) close(); } },
        h("div", { class: "modal" },
          h("div", { class: "row modal-head" },
            h("h2", { id: "backup-details-title", class: "grow" }, "What was backed up?"),
            h("button", { type: "button", class: "btn ghost small", onclick: close }, "Close")),
          h("p", { class: "muted small" }, h("code", { translate: "no" }, b.name), ` · ${fmtTime(b.time)} · ${fmtBytes(b.size)}`,
            b.snapshot ? tf(" · Minecraft {version} · {n} mod(s)", { version: b.minecraft || "—", n: b.mods }) : ""),
          h("h4", { class: "mt" }, "Included"),
          includedList,
          changesBlock,
          h("h4", { class: "mt" }, "Integrity check"),
          h("p", { class: "small" }, checked(b.check), b.check && b.check.detail ? h("span", { class: "muted" }, " · ", t(b.check.detail)) : null)));
      document.body.append(modal);
      modal.querySelector("button").focus();
    };
    const rowMeta = (b) => {
      const parts = [];
      if (b.snapshot) parts.push(`Minecraft ${b.minecraft || "—"} · ${tf("{n} mod(s)", { n: b.mods })}`);
      if (b.changes && b.changes.length) parts.push(tf(b.changes.length === 1 ? "{n} change" : "{n} changes", { n: b.changes.length }));
      return h("div", { class: "small muted" },
        parts.length ? parts.join(" · ") + " · " : "",
        h("button", { type: "button", class: "link-btn small", "data-fkey": "details:" + b.name, onclick: () => openBackupDetails(b) }, "What was backed up?"));
    };
    const key = JSON.stringify([r.backups, on && [on.label, on.keep, on.copies, cloudList === null], [...inCloud], LANG]);
    refill(list, key, r.backups.length ? h("table", { class: "backup-table" },
      h("thead", {}, h("tr", {}, h("th", {}, "Backup"), h("th", {}, "Created"), h("th", {}, "Size"), h("th", {}, "Can be restored"),
        on ? h("th", {}, "Cloud") : null, h("th", {}))),
      h("tbody", {}, r.backups.map((b) => h("tr", {},
        h("td", {}, h("code", { translate: "no" }, b.name), rowMeta(b)),
        h("td", {}, fmtTime(b.time)), h("td", {}, fmtBytes(b.size)),
        h("td", {}, checked(b.check), " ", h("button", { class: "link-btn small", "data-fkey": "check:" + b.name, title: "Read the whole backup to make sure it can be restored",
          onclick: () => act(() => api("/api/backups/check", { method: "POST", body: { name: b.name } }), "Checking the backup…") }, b.check ? "Check again" : "Check")),
        on ? h("td", {}, cloudCell(b)) : null,
        h("td", {}, h("button", {
          class: "btn small", disabled: !stopped, title: stopped ? "" : "Stop the server first", "data-fkey": "restore:" + b.name,
          onclick: () => openRestoreChoice(b),
        }, "Restore…")))))) : h("p", { class: "empty" }, "No backups yet."));
    restoreFor(stopped);  // (the list kept: as the server is now)
  };
  // In <cloud>: this server's backups there, older ones too; Download puts one back here (then Restore…).
  const renderCloud = (here) => {
    const c = cloud && cloud.connected ? cloud : null;
    // (a server that doesn't copy there: shown once something of it is found there)
    if (!c || (!c.on && (cloudList === null ? !again : Array.isArray(cloudList) && !cloudList.length))) { refill(cloudBox, ""); return; }
    const local = new Set(here.map((b) => b.name));
    // (rebuilt only when it changed: the page's status comes every few seconds)
    const key = JSON.stringify([c.label, c.problem, cloudList, [...local], can("backups.restore")]);
    if (cloudBox._key === key) return;
    const items = Array.isArray(cloudList) ? cloudList : [];
    const when = (x) => { const d = new Date(x.time); return isNaN(d) ? "" : d.toLocaleString(); };
    const body = cloudList === null ? h("p", { class: "muted small" }, "Looking…")
      : cloudList.error ? [h("p", { class: "small bad-text" }, cloudList.error),
        h("button", { type: "button", class: "btn small", onclick: () => { wantList = again = true; cloudList = null; load(); } }, "Try again")]
      : !items.length ? h("p", { class: "empty" }, "No copies there yet.")
      : [h("p", { class: "muted small" }, t("Stored in {cloud}, including older copies no longer on this computer. Download puts a copy back in Backups above so you can restore it.").replace("{cloud}", c.label)),
        h("table", { class: "backup-table" },
          h("thead", {}, h("tr", {}, h("th", {}, "Backup"), h("th", {}, "Date"), h("th", {}, "Size"), h("th", {}))),
          h("tbody", {}, items.map((x) => h("tr", {},
            h("td", {}, h("code", { translate: "no" }, x.name), " ", local.has(x.name) ? h("span", { class: "tag" }, "Also on this computer") : h("span", { class: "tag ok" }, "Cloud only")),
            h("td", {}, when(x)), h("td", {}, fmtBytes(x.size)),
            h("td", {}, local.has(x.name) || !can("backups.restore") ? null : h("button", { type: "button", class: "btn small",
              onclick: () => act(() => api("/api/backups/cloud/fetch", { method: "POST", body: { name: x.name } }), "Downloading…") },
            ccSvg("download", "cc-btn-icon"), "Download"))))))];
    const total = items.reduce((n, x) => n + x.size, 0);
    refill(cloudBox, key, h("div", { class: "card" },
      h("div", { class: "row" }, h("h3", { class: "grow" }, ccSvg("cloud", "cc-inline-icon"), t("In {cloud}").replace("{cloud}", c.label)),
        items.length ? h("span", { class: "muted small" }, `${items.length === 1 ? t("1 copy") : t("{n} copies").replace("{n}", items.length)} · ${fmtBytes(total)}`) : null),
      c.problem ? h("p", { class: "small bad-text" }, c.problem) : null,
      body));
  };
  // Backup settings: what backups hold, how many are kept, and a copy somewhere else.
  const loadSettings = async () => {
    if (!isOwner()) {  // (how many are kept is all that someone else can be given)
      const s = await api("/api/settings").catch(() => null);
      if (!s) return;
      const keep = h("input", { type: "number", min: 1, value: s.backups_keep });
      fill(settingsBody, h("div", { class: "grid" }, h("label", {}, "Backups to keep", keep)),
        h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: () => act(() => api("/api/settings", { method: "POST",
          body: { backups_keep: Number(keep.value) || s.backups_keep } }), "Saved").then(loadSettings) }, "Save backup settings")));
      return;
    }
    const [s, c] = await Promise.all([api("/api/settings").catch(() => null), api("/api/backups/cloud").catch(() => null)]);
    if (!s) return;
    const cloudOn = h("input", { type: "checkbox", checked: !!s.backup_cloud });
    const cloudKeep = h("input", { type: "number", min: 1, value: s.backup_cloud_keep, class: "cloud-keep" });
    const cloudRow = c && c.connected
      ? h("div", { class: "cloud-setting" },
        h("label", { class: "row check-row grow" }, cloudOn, h("strong", {}, t("Also copy to {cloud}").replace("{cloud}", c.label))),
        h("label", { class: "row cloud-keep-row" }, h("span", { class: "small" }, "Copies to keep there"), cloudKeep))
      : c ? h("div", { class: "cloud-setting muted small" }, ccSvg("cloud", "cc-inline-icon"), h("span", {}, "No cloud backup connected."), " ",
        h("a", { href: "#craft-conductor", onclick: () => { preferencesSection = "Folders"; } }, "Connect in Craft Conductor settings → Folders"))
        : null;
    const include = new Set(s.backup_include || []);
    const boxes = BACKUP_PARTS.map(([key, text]) => [key, h("input", { type: "checkbox", checked: include.has(key) }), text]);
    const keep = h("input", { type: "number", min: 1, value: s.backups_keep });
    const copyTo = h("input", { value: s.backup_copy_to || "", placeholder: "e.g. E:\\craft-conductor-backups, or a OneDrive / Google Drive folder",
      "aria-label": t("Also copy every backup to") });
    const copyKeep = h("input", { type: "number", min: 1, value: s.backup_copy_keep });
    fill(settingsBody,
      h("div", {}, boxes.map(([, box, text]) => h("label", { class: "row check-row small" }, box, h("span", {}, text)))),
      cloudRow,
      h("div", { class: "grid mt-s" },
        h("label", {}, "Backups to keep", keep),
        h("label", {}, h("span", {}, "Also copy every backup to", infoTip("A USB drive or a folder that syncs to the cloud, so a broken disk doesn't take the backups with it. Empty: no copies.")), copyTo,
          s.backup_copy_ok ? null : h("span", { class: "small bad-text" }, "That folder isn't there right now (is the drive plugged in?). Copies are skipped until it is.")),
        h("label", { class: "self-start" }, "Copies to keep there", copyKeep)),
      h("p", { class: "muted small" }, t("Scheduled backups:") + " ", h("a", { href: link("schedule") }, "Schedule")),
      h("div", { class: "row mt-s" }, h("button", { class: "btn primary", onclick: () => act(() => api("/api/settings", { method: "POST", body: {
        backup_include: boxes.filter(([, box]) => box.checked).map(([key]) => key),
        backups_keep: Number(keep.value) || 10, backup_copy_to: copyTo.value.trim(), backup_copy_keep: Number(copyKeep.value) || 10,
        ...(c && c.connected ? { backup_cloud: cloudOn.checked, backup_cloud_keep: Number(cloudKeep.value) || 10 } : {}),
      } }), "Saved").then(loadSettings) }, "Save backup settings")));
  };
  fill($("#main"),
    h("h1", { class: "view-title" }, "Backups"),
    !makes ? null : card(["Create backup", infoTip("A backup is the whole server: the world, the mods and all the settings. One is made before every update. What goes in: Backup settings, below.")],
      h("div", { class: "row" }, label, h("button", { class: "btn primary", onclick: () => act(() => api("/api/backups/create", { method: "POST", body: { label: label.value } }), "Backing up…") }, "Back up now"))),
    !makes ? null : card("Backups", h("div", { class: "row" }, h("p", { class: "muted small grow" }, "Stop the server before restoring."), folderBtn("backups", "Backups folder")), list),
    cloudBox,
    isOwner() ? card(["Backup settings", infoTip("What the backups you make, and the scheduled ones, hold. Backups made before an update or a new world always hold everything a roll back needs. Restoring a backup that left something out keeps the server's own copy of it.")], settingsBody) : can("backups.delete") ? card("Backup settings", settingsBody) : null,
    !can("server.export") ? null : card(["Moving the server to a different PC", infoTip("Backups are for this computer: what's locked in them only opens here, for your account. Export puts the server in one file, and you pick what goes in.")],
      h("p", { class: "muted small" }, "Use Export to move this server to another PC."),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: startExport }, "Export server…"))),
  );
  load();
  if (maySet("backups_keep")) loadSettings();
  const onStatus = (s) => {
    const stopped = !!(s && s.state === "stopped");
    const stoppedOrStarted = shownStopped !== null && stopped !== shownStopped;
    if (stopped !== shownStopped) restoreFor(stopped);
    shownStopped = stopped;
    // (wantList: a copy just finished, so the cloud's list is asked for once more, after the last copy too, #512)
    if (stoppedOrStarted || copying || (wantList && cloud && cloud.connected)) load();
  };
  return { onJobDone: load, onStatus };
};

views.java = () => {
  const body = h("div");
  // (`others`: servers this person wasn't invited to, which have no name here)
  const names = (list, others) => listNames([...list, ...(others ? [others === 1 ? t("another server") : tf("{n} other servers", { n: others })] : [])]);
  const use = (b, okMessage = "Saved. Applies at the next start.") => act(() => api("/api/java/use", { method: "POST", body: b }), okMessage).then(load);
  // A newer Java than Minecraft asks for: used only when you say so (some loaders and older mods break on one).
  const useNewer = async (major, path) => {
    if (await ask(tf("Use Java {major} for this server?", { major }) + "\n\n" + t("Minecraft asks for an older Java. A newer one works for most servers, but some server types and older mods break on one: if the server doesn't start, choose \"auto\" again."), { ok: tf("Use Java {major}", { major }) }))
      use(path ? { version: String(major), path } : { version: String(major) });
  };
  async function load() {
    const r = await api("/api/java").catch(() => null);
    if (!r) return;
    const c = r.choice;
    const pick = h("select", {}, h("option", { value: "auto" }, "auto (what Minecraft needs)"),
      [8, 11, 16, 17, 21, 25].map((v) => h("option", { value: String(v) }, `Java ${v}`)));
    pick.value = r.forced ? String(r.forced) : "auto";
    const major = h("input", { type: "number", min: 8, max: 99, value: r.required || 21, class: "narrow", "aria-label": "Java version to install" });
    const others = c && c.also && c.also.length + (c.others || 0) ? h("span", { class: "muted" }, " · also used by ", h("span", { translate: "no" }, names(c.also, c.others))) : null;
    // (a folder in a sentence: the whole sentence is translated; the word before the folder alone read as a time, "a las": #535)
    const ownJava = (path) => tfNodes("{java} at {path}", { java: h("strong", {}, "Your own Java"), path: h("code", {}, path) });
    const using = !c ? "—"
      : c.source === "shared" ? h("span", {}, h("strong", {}, tf("Shared Java {major}", { major: c.major })), " ", h("span", { class: "tag" }, c.release), others || h("span", { class: "muted" }, " · only this server uses it"))
      : c.source === "configured" ? h("span", {}, ownJava(c.binary), others)
      : c.source === "found" ? h("span", {}, ownJava(c.binary), h("span", { class: "muted" }, " · found on this computer; used from the next start"))
      : c.source === "default" ? h("span", {}, h("strong", {}, "This computer's Java"), " ", h("code", {}, c.binary), others)
      : c.source === "download" ? h("span", {}, h("strong", {}, "Nothing yet:"), tf(" Java {wanted} will be downloaded (Eclipse Temurin) into the shared Java folder at the next start.", { wanted: c.wanted }))
      : h("span", { class: "bad" }, c.note);
    const newer = c && c.newer && c.newer.length ? h("div", { class: "notice small mt-s" },
      c.newer.map((n) => h("div", { class: "row" },
        h("span", { class: "grow" }, n.source === "shared" ? tf("Java {major} is already on this computer (shared)", { major: n.major })
          : tfNodes("Java {major} is already on this computer at {path}", { major: n.major, path: h("code", {}, n.path) }),
          tf(". Minecraft asks for Java {wanted}: a newer Java works for most servers, but some server types and older mods break on one.", { wanted: c.wanted })),
        h("button", { class: "btn small", onclick: () => useNewer(n.major, n.source === "shared" ? null : n.path) }, tf("Use Java {major}", { major: n.major }))))) : null;
    const runtime = card("This server's Java", h("dl", { class: "kv" },
      h("dt", {}, "Needs"), h("dd", {}, r.required ? `Java ${r.required}` : "—", r.forced ? h("span", { class: "muted" }, tf(" (set to Java {forced})", { forced: r.forced })) : null),
      h("dt", {}, "Uses"), h("dd", {}, using),
      c && c.note && !["missing", "shared", "download"].includes(c.source) ? [h("dt", {}, "Why"), h("dd", { class: "small muted" }, c.note)] : null,
      h("dt", {}, "Auto-install"), h("dd", {}, r.auto_install ? "on" : "off")),
      c && c.source === "download" ? h("div", { class: "row mt-s" }, h("button", { class: "btn small", onclick: () => act(() => api("/api/java/install", { method: "POST", body: { major: c.wanted } }), "Downloading…") }, tf("Download Java {wanted} now", { wanted: c.wanted }))) : null,
      c && (c.source === "configured" || c.source === "found") ? h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: () => use({ version: "shared" }) }, "Use the shared Java instead")) : null,
      newer,
      h("label", { class: "mt-s" }, "Run the server on",
        h("div", { class: "row" }, pick, h("button", { class: "btn primary", onclick: () => (pick.value !== "auto" && r.required && Number(pick.value) > r.required ? useNewer(Number(pick.value)) : use({ version: pick.value })) }, "Save"))));
    const releases = r.shared.flatMap((s) => s.releases.map((j) => h("tr", {},
      h("td", {}, String(s.major)),
      h("td", {}, h("span", { class: "tag" }, j.release), j.newest ? null : h("span", { class: "small muted" }, j.running ? " older: a running server still uses it (removed after it restarts)" : " older: removed soon")),
      h("td", {}, j.bytes ? fmtBytes(j.bytes) : "—"),
      h("td", {}, j.newest ? (s.used_by.length + (s.others || 0) ? names(s.used_by, s.others) : h("span", { class: "muted" }, "no server")) : ""),
      h("td", {}, j.newest && !s.used_by.length && !s.others ? h("button", { class: "btn small ghost", onclick: async () => {
        if (await ask(tf("Remove the shared Java {major}?", { major: s.major }), { ok: "Remove", danger: true })) act(() => api("/api/java/remove", { method: "POST", body: { major: s.major } }), "Removed").then(load);
      } }, "Remove") : null))));
    const savedBytes = r.shared.reduce((sum, s) => sum + (s.releases[0].bytes || 0) * Math.max(0, s.used_by.length + (s.others || 0) - 1), 0);
    const shared = card(["Shared Java", infoTip("One copy of each Java version for every server on this computer. A running server keeps its Java until it restarts; an older release is removed once no server runs on it.")],
      h("p", { class: "muted small" }, h("code", {}, r.store), " ", folderBtn("java", "Open it")),
      r.shared.length ? h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Java"), h("th", {}, "Release"), h("th", {}, "Size"), h("th", {}, "Used by"), h("th", {}, ""))),
        h("tbody", {}, releases)) : h("p", { class: "muted" }, "Nothing downloaded yet."),
      savedBytes ? h("p", { class: "small" }, tf("Shared instead of one copy per server: {size} saved.", { size: fmtBytes(savedBytes) })) : null,
      h("div", { class: "row mt-s" },
        h("button", { class: "btn small", onclick: () => act(() => api("/api/java/update", { method: "POST" }), "Checking for new Java releases…") }, "Update shared Java"),
        major, h("button", { class: "btn small", onclick: () => act(() => api("/api/java/install", { method: "POST", body: { major: Number(major.value) } }), "Downloading…") }, "Install")));
    const usable = (f) => !f.problem && f.major && r.required && f.major >= r.required && !(c && c.binary === f.path);
    const found = card(["Found on this computer", infoTip("Java you installed yourself, from your settings, java on the PATH, JAVA_HOME and the usual install folders. Each is only asked its version until a server is set to use it.")],
      r.found.length ? h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Java"), h("th", {}, "Kind"), h("th", {}, "Where"), h("th", {}, ""))),
        h("tbody", {}, r.found.map((f) => h("tr", {},
          h("td", {}, f.major ? String(f.major) : "?"),
          h("td", {}, [f.arch, f.vendor].filter(Boolean).join(" · ") || "—"),
          h("td", {}, h("code", {}, f.path), f.problem ? h("div", { class: "small muted" }, f.problem) : null),
          h("td", {}, usable(f) ? h("button", { class: "btn small ghost", onclick: () => f.major === r.required ? use({ version: "auto", path: f.path }) : useNewer(f.major, f.path) }, f.major === r.required ? "Use this one" : tf("Use Java {major}", { major: f.major })) : null))))) : h("p", { class: "muted" }, "None found."),
      h("div", { class: "row mt-s" }, h("button", { class: "btn small ghost", onclick: () => act(() => api("/api/java/scan", { method: "POST" })).then(load) }, "Look again")));
    const old = r.old_folder ? h("div", { class: "notice small" },
      h("strong", {}, "An old Java folder: "), "before version 0.23 this server kept its own copy of Java in ", h("code", {}, r.old_folder),
      tf(" ({size}). It isn't used any more: delete that folder by hand to free the space. ", { size: fmtBytes(r.old_bytes) }), folderBtn("old-java", "Open it")) : null;
    fill(body, old, h("div", { class: "grid" }, runtime, shared), found);
  }
  fill($("#main"), h("h1", { class: "view-title" }, "Java"), body);
  load();
  return { onJobDone: load };
};
