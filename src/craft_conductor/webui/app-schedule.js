"use strict";
// The control panel: the Schedule and Settings pages. One of its scripts, loaded in index.html's order
// (they share one scope: a top-level name in one is seen in all); app.js goes last.

// A schedule as simple choices (off, every day at…, every week on…, every few hours), stored as a
// cron expression; "Custom" shows the expression itself, for anything else.
// ------------------------------------------------------------------ Schedule (roadmap 45)
// A server's hours, a week of windows it runs in ("mon 18:00-23:00", half hours: schedule.py), set on its
// Schedule page: a timeline per day on a computer (drag a bar's ends, click a rail to add, click a bar or a
// day for its sheet), a list of days on a phone, each day's sheet with drum pickers; and the scheduled
// restart and backups (cron underneath, simple choices on top). Times follow this computer's clock and the
// browser's 12- or 24-hour habit.
const HOURS_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const HOURS_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const HOURS_FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const HOUR12 = (() => {
  try { return !!new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12; } catch (_) { return false; }
})();
function slotTime(slot) {  // "6:00 PM" or "18:00"; 48 is the day's end (12:00 AM, 24:00)
  const hr = Math.floor(slot / 2) % 24, mi = slot % 2 ? "30" : "00";
  if (!HOUR12) return `${String(slot === 48 ? 24 : hr).padStart(2, "0")}:${mi}`;
  return `${hr % 12 || 12}:${mi} ${hr < 12 ? "AM" : "PM"}`;
}
function slotShort(slot) {  // "6p", "6:30p" or "18", "18:30" (the timeline)
  const hr = Math.floor(slot / 2) % 24, half = slot % 2 ? ":30" : "";
  if (!HOUR12) return `${slot === 48 ? 24 : hr}${half}`;
  return `${hr % 12 || 12}${half}${hr < 12 ? "a" : "p"}`;
}
function parseWindow(text) {
  const m = /^(mon|tue|wed|thu|fri|sat|sun) (\d{1,2}):(00|30)-(\d{1,2}):(00|30)$/.exec(String(text).trim().toLowerCase());
  return m ? [HOURS_KEYS.indexOf(m[1]), Number(m[2]) * 2 + (m[3] === "30" ? 1 : 0), Number(m[4]) * 2 + (m[5] === "30" ? 1 : 0)] : null;
}
function windowText(d, a, b) {
  const hm = (s) => `${String(Math.floor(s / 2)).padStart(2, "0")}:${s % 2 ? "30" : "00"}`;
  return `${HOURS_KEYS[d]} ${hm(a)}-${hm(b)}`;
}
// Sorted, with windows that touch or overlap joined.
function normalizeDay(list) {
  const out = [];
  for (const [a, b] of [...list].filter(([x, y]) => x < y).sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a <= last[1]) last[1] = Math.max(last[1], b); else out.push([a, b]);
  }
  return out;
}
function hoursWeek(items) {
  const days = HOURS_KEYS.map(() => []);
  for (const x of items || []) { const w = parseWindow(x); if (w) days[w[0]].push([w[1], w[2]]); }
  return days.map(normalizeDay);
}
const weekItems = (week) => week.flatMap((day, d) => day.map(([a, b]) => windowText(d, a, b)));
const dayText = (day) => (day.length ? day.map(([a, b]) => `${slotTime(a)} – ${slotTime(b)}`).join(", ") : t("Off"));
function hoursSummary(week) {  // "Mon–Fri 6:00 PM – 11:00 PM · Sat 10:00 AM – 12:00 AM"
  const parts = [];
  for (let d = 0; d < 7;) {
    const text = week[d].length ? dayText(week[d]) : "";
    let e = d;
    while (e + 1 < 7 && (week[e + 1].length ? dayText(week[e + 1]) : "") === text) e++;
    if (text) parts.push(`${t(HOURS_DAYS[d])}${e > d ? "–" + t(HOURS_DAYS[e]) : ""} ${text}`);
    d = e + 1;
  }
  return parts.join(" · ");
}
// When the hours next start or stop the server from `now` (as schedule.next_change): {at: Date, starts}.
function hoursNext(week, now = new Date()) {
  const slots = [];
  for (let d = 0; d < 7; d++) for (let i = 0; i < 48; i++) slots.push(week[d].some(([a, b]) => a <= i && i < b));
  if (!slots.some(Boolean) || slots.every(Boolean)) return null;
  const nowSlot = ((now.getDay() + 6) % 7) * 48 + now.getHours() * 2 + (now.getMinutes() >= 30 ? 1 : 0);
  const base = new Date(now);
  base.setMinutes(now.getMinutes() < 30 ? 0 : 30, 0, 0);
  for (let step = 1; step <= 336; step++) {
    const i = (nowSlot + step) % 336;
    if (slots[i] !== slots[(i + 335) % 336]) return { at: new Date(base.getTime() + step * 1800000), starts: slots[i] };
  }
  return null;
}
function whenWords(at, now = new Date()) {  // "today 6:00 PM", "tomorrow 4:00 AM", "Friday 6:00 PM"
  const day = new Date(at); day.setHours(0, 0, 0, 0);
  const today = new Date(now); today.setHours(0, 0, 0, 0);
  const diff = Math.round((day - today) / 86400000);
  const slot = at.getHours() * 2 + (at.getMinutes() >= 30 ? 1 : 0);
  return `${diff === 0 ? t("today") : diff === 1 ? t("tomorrow") : t(HOURS_FULL[(at.getDay() + 6) % 7])} ${slotTime(slot)}`;
}
const HOURS_PRESETS = {
  evenings: () => HOURS_KEYS.map((_, d) => (d < 4 ? [[36, 46]] : d === 4 ? [[36, 48]] : d === 5 ? [[20, 48]] : [[20, 44]])),
  clear: () => HOURS_KEYS.map(() => []),
};
// When the players are usually on (Player activity): the hours with players at least a quarter of the time.
async function hoursFromPlayers() {
  const r = await api("/api/players/activity?days=30").catch(() => null);
  if (!r || !r.week || !r.week.flat().some((x) => x > 0)) { toast("Not enough play yet: Player activity needs a few days of play.", true); return null; }
  const top = Math.max(...r.week.flat());
  return r.week.map((hours) => normalizeDay(hours.map((v, hr) => (v >= Math.max(0.25, top * 0.25) ? [hr * 2, hr * 2 + 2] : [0, 0]))));
}

// Cron as the Schedule writes it (minute hour * * weekdays): the times a day has, for the timeline's pins.
function cronField(part, lo, hi) {
  const out = new Set();
  for (const item of part.split(",")) {
    const m = /^(\*|\d+(?:-\d+)?)(?:\/(\d+))?$/.exec(item);
    if (!m) return null;
    let [a, b] = m[1] === "*" ? [lo, hi] : m[1].split("-").map(Number);
    if (b === undefined) b = m[2] ? hi : a;
    for (let v = a; v <= b; v += Number(m[2] || 1)) out.add(v === 7 && hi === 7 ? 0 : v);
  }
  return out;
}
function cronDayTimes(expr) {  // [[slot position (half hours, may be fractional) …] × Mon…Sun], or null
  const p = String(expr || "").trim().split(/\s+/);
  if (p.length !== 5 || p[2] !== "*" || p[3] !== "*") return null;
  const mins = cronField(p[0], 0, 59), hrs = cronField(p[1], 0, 23), dows = cronField(p[4], 0, 7);
  if (!mins || !hrs || !dows) return null;
  return HOURS_KEYS.map((_, d) => (dows.has((d + 1) % 7) ? [...hrs].flatMap((hr) => [...mins].map((mi) => hr * 2 + mi / 30)) : []));
}
// The scheduled restart as day chips and a time ("M H * * days"), or null for one written by hand.
function readRestart(expr) {
  if (!expr) return { days: new Set(), time: "04:00" };
  const m = /^(\d{1,2}) (\d{1,2}) \* \* (\*|[0-7](?:,[0-7])*)$/.exec(expr.trim());
  if (!m) return null;
  const days = m[3] === "*" ? new Set([0, 1, 2, 3, 4, 5, 6]) : new Set(m[3].split(",").map((x) => Number(x) % 7));
  return { days, time: `${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}` };
}
function writeRestart(r) {
  if (!r.days.size) return "";
  const [hr, mi] = (r.time || "04:00").split(":").map(Number);
  return `${mi} ${hr} * * ${r.days.size === 7 ? "*" : [...r.days].sort().join(",")}`;
}
const BACKUP_CHOICES = [["", "Off"], ["0 * * * *", "Every hour"], ["0 */2 * * *", "Every 2 hours"], ["0 */3 * * *", "Every 3 hours"],
  ["0 */6 * * *", "Every 6 hours"], ["0 */12 * * *", "Every 12 hours"], ["daily", "Every day at…"]];
function readBackup(expr) {
  expr = (expr || "").trim();
  if (BACKUP_CHOICES.some(([v]) => v === expr)) return { choice: expr, time: "03:00" };
  const m = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(expr);
  return m ? { choice: "daily", time: `${m[2].padStart(2, "0")}:${m[1].padStart(2, "0")}` } : null;
}
function writeBackup(b) {
  if (b.choice !== "daily") return b.choice;
  const [hr, mi] = (b.time || "03:00").split(":").map(Number);
  return `${mi} ${hr} * * *`;
}

// A drum (a scroll wheel that snaps to one value, like a phone's time picker). Arrow keys move it too.
function drum(labels, index, onPick, label) {
  const ITEM = 44;
  const el = h("div", { class: "drum", role: "spinbutton", tabindex: "0", "aria-label": label,
    "aria-valuemin": "0", "aria-valuemax": String(labels.length - 1) },
    labels.map((x) => h("div", { class: "drum-item" }, x)));
  let current = index, timer = null;
  const mark = () => {
    el.setAttribute("aria-valuenow", String(current));
    el.setAttribute("aria-valuetext", labels[current]);
    [...el.children].forEach((c, i) => c.classList.toggle("on", i === current));
  };
  const set = (i, smooth = false, tell = true) => {
    i = Math.max(0, Math.min(labels.length - 1, i));
    const changed = i !== current;
    current = i;
    el.scrollTo({ top: i * ITEM, behavior: smooth ? "smooth" : "auto" });
    mark();
    if (changed && tell) onPick(i);
  };
  el.addEventListener("scroll", () => {
    clearTimeout(timer);
    timer = setTimeout(() => set(Math.round(el.scrollTop / ITEM), false), 120);
  });
  el.addEventListener("keydown", (e) => {
    const step = { ArrowUp: -1, ArrowDown: 1, PageUp: -4, PageDown: 4 }[e.key];
    if (step) { e.preventDefault(); set(current + step, true); }
    else if (e.key === "Home") { e.preventDefault(); set(0, true); }
    else if (e.key === "End") { e.preventDefault(); set(labels.length - 1, true); }
  });
  el.addEventListener("click", (e) => {
    const i = [...el.children].indexOf(e.target.closest(".drum-item"));
    if (i >= 0) set(i, true);
  });
  mark();
  requestAnimationFrame(() => set(current, false, false));  // (once it's on the page and has a height)
  return el;
}
// A time of day as drums: hour, :00 or :30, and AM/PM on 12-hour computers. `end`: 24:00 (or 12:00 AM)
// is the day's end, slot 48.
function timeDrums(slot, end, onPick, label) {
  let hr = Math.floor(slot / 2) % 24, half = slot % 2;
  if (end && slot === 48) hr = HOUR12 ? 0 : 24;
  const tell = () => {
    let s = hr * 2 + half;
    if (end && (s === 0 || hr === 24)) s = 48;
    onPick(Math.min(48, s));
  };
  const minutes = drum(["00", "30"], half, (i) => { half = i; if (hr === 24) half = 0; tell(); }, `${label}: ${t("minutes")}`);
  if (!HOUR12) {
    const hours = Array.from({ length: end ? 25 : 24 }, (_, i) => String(i).padStart(2, "0"));
    return h("div", { class: "drums" }, drum(hours, hr, (i) => { hr = i; tell(); }, `${label}: ${t("hour")}`), h("span", { class: "drum-colon" }, ":"), minutes);
  }
  let h12 = hr % 12 || 12, pm = hr >= 12;
  const hours = Array.from({ length: 12 }, (_, i) => String(i + 1));
  const set24 = () => { hr = (h12 % 12) + (pm ? 12 : 0); tell(); };
  return h("div", { class: "drums" },
    drum(hours, h12 - 1, (i) => { h12 = i + 1; set24(); }, `${label}: ${t("hour")}`), h("span", { class: "drum-colon" }, ":"), minutes,
    drum(["AM", "PM"], pm ? 1 : 0, (i) => { pm = i === 1; set24(); }, tf("{label}: AM/PM", { label })));
}
// A day's sheet: its windows, each from and to a time, + Add hours, and Copy to other days.
function openDaySheet(d, week, onDone) {
  if ($("#day-sheet")) return;
  let rows = week[d].map(([a, b]) => ({ a, b }));
  const copyTo = new Set();
  const list = h("div", { class: "sheet-rows" });
  const error = h("p", { class: "small bad-text", role: "alert" });
  const close = () => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); };
  const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); } };
  const render = () => {
    fill(list, rows.length ? rows.map((r, i) => h("div", { class: "sheet-row" },
      h("div", { class: "sheet-times" },
        h("div", {}, h("span", { class: "small muted" }, "From"), timeDrums(r.a, false, (s) => { r.a = s; }, `${t(HOURS_FULL[d])} ${t("from")}`)),
        h("div", {}, h("span", { class: "small muted" }, "To"), timeDrums(r.b, true, (s) => { r.b = s; }, `${t(HOURS_FULL[d])} ${t("to")}`))),
      h("button", { type: "button", class: "btn ghost small", "aria-label": t("Delete these hours"), onclick: () => { rows.splice(i, 1); render(); } }, "Delete")))
      : h("p", { class: "muted small" }, "Off all day."));
  };
  const add = h("button", { type: "button", class: "btn small", onclick: () => {
    const from = rows.length ? Math.min(46, rows[rows.length - 1].b + 2) : 36;
    rows.push({ a: from, b: Math.min(48, from + 4) });
    render();
  } }, "+ Add hours");
  const chips = h("div", { class: "row wrap" }, HOURS_KEYS.map((_, x) => x === d ? null : h("button", { type: "button", class: "chip",
    "aria-pressed": "false", onclick: (e) => {
      const on = !copyTo.has(x);
      if (on) copyTo.add(x); else copyTo.delete(x);
      e.currentTarget.setAttribute("aria-pressed", String(on));
    } }, t(HOURS_DAYS[x]))));
  const done = h("button", { type: "button", class: "btn primary", onclick: () => {
    if (rows.some((r) => r.b <= r.a)) { error.textContent = t("Each one must end after it starts."); return; }
    const day = normalizeDay(rows.map((r) => [r.a, r.b]));
    week[d] = day;
    for (const x of copyTo) week[x] = day.map((w) => w.slice());
    close();
    onDone();
  } }, "Done");
  const backdrop = h("div", { class: "modal-backdrop sheet-backdrop", id: "day-sheet", role: "dialog", "aria-modal": "true", "aria-labelledby": "day-sheet-title",
    onclick: (e) => { if (e.target === backdrop) close(); } },
    h("div", { class: "modal day-sheet" },
      h("h2", { id: "day-sheet-title" }, t(HOURS_FULL[d])),
      list, add, error,
      h("details", { class: "mt-s" }, h("summary", {}, "Copy to other days"), chips),
      h("div", { class: "row mt" }, done, h("button", { type: "button", class: "btn ghost", onclick: close }, "Cancel"))));
  render();
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  (list.querySelector(".drum") || add).focus();
}

// Start pressed outside the server's hours: how long to keep it on. Resolves {keep} or null (Cancel).
function askKeepOn(hours) {
  return new Promise((resolve) => {
    if ($("#keep-on")) { resolve(null); return; }
    const at = (ms) => new Date(Date.now() + ms).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const finish = (value) => { document.removeEventListener("keydown", onKey, true); backdrop.remove(); resolve(value); };
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(null); } };
    const choice = (keep, title, sub, first) => h("button", { type: "button", class: "keep-choice" + (first ? " suggested" : ""), onclick: () => finish({ keep }) },
      h("span", { class: "grow" }, h("strong", {}, title), h("span", { class: "small muted block" }, sub)), h("span", { "aria-hidden": "true" }, "›"));
    const summary = hoursSummary(hoursWeek(hours));
    const backdrop = h("div", { class: "modal-backdrop", id: "keep-on", role: "dialog", "aria-modal": "true", "aria-labelledby": "keep-on-title" },
      h("div", { class: "modal keep-on" },
        h("div", { class: "row keep-head" }, h("span", { class: "keep-icon" }, navIcon("#schedule")),
          h("div", {}, h("h2", { id: "keep-on-title" }, "Start outside scheduled hours"),
            h("p", { class: "small muted" }, t("Scheduled {hours}. Keep it running:").replace("{hours}", summary)))),
        choice("1h", t("For 1 hour"), t("Stops at {time}").replace("{time}", at(3600000)), true),
        choice("2h", t("For 2 hours"), t("Stops at {time}").replace("{time}", at(7200000))),
        choice("stop", t("Until I stop it"), t("Runs until you press Stop")),
        h("div", { class: "row keep-foot" }, h("button", { type: "button", class: "btn ghost", onclick: () => finish(null) }, "Cancel"))));
    document.addEventListener("keydown", onKey, true);
    document.body.append(backdrop);
    backdrop.querySelector(".keep-choice").focus();
  });
}
// Before a start: {} to start as usual, {keep} after the question (outside the hours), null when cancelled.
async function startChoice(sid) {
  const st = sid === server && status ? status : await api(`/api/servers/${encodeURIComponent(sid)}/status`).catch(() => null);
  const hrs = st && st.hours;
  if (!hrs || !hrs.active || hrs.on) return {};
  return askKeepOn(hrs.hours || []);
}

views.schedule = () => {
  const main = $("#main");
  let s = null, week = null, use = false, restart = null, backup = null, auto = null, waitOn = true, waitMin = 30, backupFirst = true;
  let restartEmpty = false, cronRestart = "", cronBackup = "";
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const setEdited = (on) => { edited = on; };
  let edited = false;
  guardLeave(body, () => edited, { save: () => save(), discard: () => { edited = false; } });
  // (the hours and the restart start and stop the server, the backups make some: each its own permission, #730)
  const mayRun = maySet("hours"), mayBackUp = maySet("schedule_backup"), seesPlay = can("players.moderate");
  const changed = () => { setEdited(true); render(); };
  const preset = async (name) => {
    if (name === "copy") week = week.map((day, d) => (d > 0 && d < 5 ? week[0].map((w) => w.slice()) : day));
    else if (name === "players") { const w = await hoursFromPlayers(); if (!w) return; week = w; }
    else week = HOURS_PRESETS[name]();
    changed();
  };
  // The timeline: a rail per day, the hours as bars (drag their ends), the restart and backup pins.
  const timeline = () => {
    const pinsR = cronDayTimes(restart ? writeRestart(restart) : cronRestart) || HOURS_KEYS.map(() => []);
    const pinsB = cronDayTimes(backup ? writeBackup(backup) : cronBackup) || HOURS_KEYS.map(() => []);
    const axis = h("div", { class: "sched-axis", "aria-hidden": "true" }, h("span"),
      h("div", { class: "sched-axis-track" }, [0, 6, 12, 18, 24, 30, 36, 42, 48].map((slot) => {
        const tick = h("span", {}, slotShort(slot));
        tick.style.left = `${slot / 48 * 100}%`;
        return tick;
      })));
    const rows = HOURS_KEYS.map((_, d) => {
      const rail = h("div", { class: "sched-rail" });
      const slotAt = (e) => Math.max(0, Math.min(48, Math.round((e.clientX - rail.getBoundingClientRect().left) / rail.offsetWidth * 48)));
      rail.addEventListener("pointerdown", (e) => {
        if (e.target !== rail || !use || !mayRun) return;
        const at = Math.max(0, Math.min(44, Math.floor((e.clientX - rail.getBoundingClientRect().left) / rail.offsetWidth * 48) - 1));
        const next = week[d].find(([a]) => a > at);
        week[d] = normalizeDay([...week[d], [at, Math.min(next ? next[0] : 48, at + 4)]]);
        changed();
      });
      for (const p of [...pinsR[d].map((x) => ["restart", x]), ...pinsB[d].map((x) => ["backup", x])]) {
        const pin = h("span", { class: `sched-pin pin-${p[0]}`, title: `${t(p[0] === "restart" ? "Restart" : "Backup")} ${slotTime(Math.round(p[1]))}` });
        pin.style.left = `${p[1] / 48 * 100}%`;
        rail.append(pin);
      }
      week[d].forEach(([a, b], i) => {
        const inside = [...pinsR[d], ...pinsB[d]].filter((x) => x > a && x < b).sort((x, y) => x - y);
        let best = [a, b], edges = [a, ...inside, b];
        for (let j = 1; j < edges.length; j++) if (edges[j] - edges[j - 1] > best[1] - best[0]) best = [edges[j - 1], edges[j]];
        const label = h("span", { class: "sched-label" }, `${slotShort(a)} – ${slotShort(b)}`);
        const bar = h("button", { type: "button", class: "sched-bar", "aria-label": `${t(HOURS_FULL[d])} ${slotTime(a)} – ${slotTime(b)}`,
          onclick: () => openDaySheet(d, week, () => changed()) }, label);
        const place = () => {
          bar.style.left = `${a / 48 * 100}%`;
          bar.style.width = `${(b - a) / 48 * 100}%`;
          label.textContent = `${slotShort(a)} – ${slotShort(b)}`;
          label.style.left = `${((best[0] + best[1]) / 2 - a) / (b - a) * 100}%`;
          label.classList.toggle("hidden", best[1] - best[0] < 3);
        };
        const grip = (side) => {
          const g = h("span", { class: `sched-grip grip-${side}`, "aria-hidden": "true" });
          g.addEventListener("pointerdown", (e) => {
            e.preventDefault(); e.stopPropagation();
            g.setPointerCapture(e.pointerId);
            const lo = i > 0 ? week[d][i - 1][1] : 0, hi = i + 1 < week[d].length ? week[d][i + 1][0] : 48;
            const move = (ev) => {
              const at = slotAt(ev);
              if (side === "start") a = Math.max(lo, Math.min(b - 1, at)); else b = Math.min(hi, Math.max(a + 1, at));
              best = [a, b];
              place();
            };
            const up = () => {
              g.removeEventListener("pointermove", move);
              week[d][i] = [a, b];
              week[d] = normalizeDay(week[d]);
              changed();
            };
            g.addEventListener("pointermove", move);
            g.addEventListener("pointerup", up, { once: true });
          });
          g.addEventListener("click", (e) => e.stopPropagation());
          return g;
        };
        if (mayRun) bar.append(grip("start"), grip("end"));
        place();
        rail.append(bar);
      });
      return h("div", { class: "sched-row" },
        h("button", { type: "button", class: "sched-day", "aria-label": t("Edit {day}").replace("{day}", t(HOURS_FULL[d])),
          onclick: () => openDaySheet(d, week, () => changed()) }, t(HOURS_DAYS[d])), rail);
    });
    return h("div", { class: "sched-timeline" }, h("div", { class: "sched-well" }, axis, rows),
      h("div", { class: "row wrap sched-legend small muted" },
        h("span", {}, h("span", { class: "legend-bar", "aria-hidden": "true" }), " ", t("Server on")),
        h("span", {}, h("span", { class: "sched-pin pin-restart static", "aria-hidden": "true" }), " ", t("Restart")),
        h("span", {}, h("span", { class: "sched-pin pin-backup static", "aria-hidden": "true" }), " ", t("Backup")),
        h("span", { class: "grow" }), !mayRun ? null : h("span", {}, "Click an empty spot to add hours · drag a bar's ends in 30-minute steps")));
  };
  // On a phone: a row per day, tapped for its sheet.
  const dayList = () => h("div", { class: "sched-days" },
    mayRun ? h("p", { class: "small muted" }, "Tap a day to edit") : null,
    HOURS_KEYS.map((_, d) => h("button", { type: "button", class: "sched-day-row", onclick: () => openDaySheet(d, week, () => changed()) },
      h("strong", {}, t(HOURS_DAYS[d])), h("span", { class: "grow" + (week[d].length ? "" : " muted") }, dayText(week[d])), h("span", { "aria-hidden": "true" }, "›"))));
  const render = () => {
    if (!s) return;
    const next = use ? hoursNext(week) : null;
    const seg = (on, label) => h("button", { type: "button", role: "radio", class: "seg", "aria-checked": String(use === on),
      onclick: () => { if (use !== on) { use = on; changed(); } } }, label);
    const presets = h("select", { class: "sched-presets-menu", "aria-label": t("Presets"), onchange: (e) => { const v = e.target.value; e.target.value = ""; if (v) preset(v); } },
      h("option", { value: "" }, "Presets"), h("option", { value: "evenings" }, "Evenings & weekends"), h("option", { value: "copy" }, "Copy Mon to weekdays"),
      seesPlay ? h("option", { value: "players" }, "When my players are on") : null, h("option", { value: "clear" }, "Clear"));
    const firstBox = h("input", { type: "checkbox", checked: backupFirst, onchange: (e) => { backupFirst = e.target.checked; setEdited(true); } });
    const hoursPart = h("div", { class: "sched-hours" + (use ? "" : " is-off") },
      h("div", { class: "row wrap sched-presets" },
        h("button", { type: "button", class: "btn", onclick: () => preset("evenings") }, "Evenings & weekends"),
        h("button", { type: "button", class: "btn", onclick: () => preset("copy") }, "Copy Mon to weekdays"),
        seesPlay ? h("button", { type: "button", class: "btn", onclick: () => preset("players") }, "When my players are on") : null,
        h("span", { class: "grow" }),
        h("button", { type: "button", class: "btn ghost", onclick: () => preset("clear") }, "Clear")),
      timeline(), dayList(),
      h("div", { class: "row wrap sched-end mt" }, h("span", { class: "muted" }, "When hours end"),
        h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: waitOn, onchange: (e) => { waitOn = e.target.checked; setEdited(true); } }),
          h("span", {}, "Wait for players to leave, up to"),
          h("select", { "aria-label": t("Minutes to wait"), onchange: (e) => { waitMin = Number(e.target.value); setEdited(true); } },
            [10, 15, 30, 60, 120].map((m) => h("option", { value: String(m), selected: m === waitMin }, tf("{m} min", { m }))))),
        h("label", { class: "row check-row" }, firstBox, h("span", {}, "Back up first"))));
    if (!use) hoursPart.inert = true;
    const runCard = card(null,
      h("div", { class: "row wrap sched-head" },
        h("h3", {}, "Running hours", infoTip("The server starts and stops by itself with its hours (this computer's clock). Starting it outside them asks how long to keep it on.")),
        next ? h("span", { class: "sched-next" }, t(next.starts ? "Next: starts {when}" : "Next: stops {when}").replace("{when}", whenWords(next.at))) : null,
        h("span", { class: "grow" }), presets,
        h("div", { class: "seg-group", role: "radiogroup", "aria-label": t("Running hours") }, seg(true, "Use a schedule"), seg(false, "No schedule"))),
      use ? null : h("p", { class: "muted small" }, "Runs from Start until Stop."),
      hoursPart);
    // Maintenance: the scheduled restart and backups.
    const chips = restart ? h("div", { class: "row wrap" }, [1, 2, 3, 4, 5, 6, 0].map((dow, i) => h("button", { type: "button", class: "chip",
      "aria-pressed": String(restart.days.has(dow)), "aria-label": t(HOURS_FULL[i]),
      onclick: () => { if (restart.days.has(dow)) restart.days.delete(dow); else restart.days.add(dow); changed(); } }, t(HOURS_DAYS[i]).slice(0, 1)))) : null;
    const restartCard = h("div", { class: "sched-task" }, h("h3", {}, "Scheduled restart"),
      restart ? [chips, h("div", { class: "row wrap mt-s" },
        h("input", { type: "time", value: restart.time, "aria-label": t("Restart time"), onchange: (e) => { restart.time = e.target.value || "04:00"; changed(); } }),
        h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: restartEmpty, onchange: (e) => { restartEmpty = e.target.checked; setEdited(true); } }),
          h("span", {}, "Skip if players are online")))]
        : h("p", { class: "small" }, t("Set by hand: {cron} (Advanced)").replace("{cron}", cronRestart)));
    const backupCard = h("div", { class: "sched-task" }, h("h3", {}, "Scheduled backups"),
      backup ? [h("select", { "aria-label": t("Scheduled backups"), onchange: (e) => { backup.choice = e.target.value; changed(); } },
        BACKUP_CHOICES.map(([v, label]) => h("option", { value: v, selected: v === backup.choice }, label))),
      backup.choice === "daily" ? h("input", { type: "time", class: "mt-s", value: backup.time, "aria-label": t("Backup time"), onchange: (e) => { backup.time = e.target.value || "03:00"; changed(); } }) : null,
      h("p", { class: "small muted" }, "Green pins on the timeline.")]
        : h("p", { class: "small" }, t("Set by hand: {cron} (Advanced)").replace("{cron}", cronBackup)));
    const restartCron = h("input", { class: "mono", value: restart ? writeRestart(restart) : cronRestart, placeholder: "0 4 * * *", "aria-label": t("Restart (cron)") });
    const backupCron = h("input", { class: "mono", value: backup ? writeBackup(backup) : cronBackup, placeholder: "0 */6 * * *", "aria-label": t("Backups (cron)") });
    const advanced = h("details", { class: "sched-advanced" }, h("summary", {}, "Advanced (cron)"),
      h("p", { class: "small muted" }, "Five parts: minute, hour, day of the month, month, day of the week (0 or 7 is Sunday)."),
      h("div", { class: "grid" }, h("label", {}, "Restart", restartCron), h("label", {}, "Backups", backupCron)),
      h("button", { type: "button", class: "btn small mt-s", onclick: () => {
        cronRestart = restartCron.value.trim(); cronBackup = backupCron.value.trim();
        restart = readRestart(cronRestart); backup = readBackup(cronBackup);
        changed();
      } }, "Use these"));
    const autoRow = auto && auto.supported ? h("div", { class: "row wrap sched-note" },
      h("span", { class: "grow" }, "Schedules only run while Craft Conductor is open."),
      h("label", { class: "row check-row" }, h("input", { type: "checkbox", checked: auto.on, onchange: async (e) => {
        const r = await act(() => api("/api/hub/autostart", { method: "POST", body: { on: e.target.checked } }),
          e.target.checked ? "Craft Conductor starts with Windows" : "Craft Conductor won't start with Windows");
        if (r) auto = r; else e.target.checked = !e.target.checked;
      } }), h("span", {}, "Start Craft Conductor with Windows")))
      : h("p", { class: "small muted" }, "Schedules only run while Craft Conductor is open.");
    const tasksCard = card(["Maintenance tasks", infoTip("A scheduled restart gives players the in-game countdown first. Backups run whether the server is on or off, but not again while it stays off and nothing has changed.")],
      h("div", { class: "sched-tasks" }, restartCard, backupCard), autoRow,
      h("div", { class: "row wrap mt" }, h("button", { type: "button", class: "btn primary", onclick: () => save() }, "Save schedule"),
        h("button", { type: "button", class: "btn ghost", onclick: () => { edited = false; load(); } }, "Reset"),
        h("span", { class: "grow" }), advanced));
    const controls = (el) => [...el.querySelectorAll("button:not(.info-tip), input, select")];
    if (!mayRun) notYours(controls(runCard).filter((x) => x !== firstBox), controls(restartCard), restartCron);
    if (!mayBackUp) notYours(firstBox, controls(backupCard), backupCron);
    if (!mayRun && !mayBackUp) notYours(controls(tasksCard).filter((x) => x.closest(".row.mt, .sched-advanced")));
    fill(body, mayRun && mayBackUp ? null : greyNote(), runCard, h("div", { class: "mt" }, tasksCard));
  };
  const save = async () => {
    const sent = { hours_on: use, hours: weekItems(week), hours_wait_for_players: waitOn, hours_wait_minutes: waitMin,
      hours_backup_first: backupFirst, schedule_restart: restart ? writeRestart(restart) : cronRestart,
      schedule_backup: backup ? writeBackup(backup) : cronBackup, restart_when_empty: restartEmpty };
    if (!isOwner()) for (const k of Object.keys(sent)) if (!(k in s) || !maySet(k)) delete sent[k];
    const r = await act(() => api("/api/settings", { method: "POST", body: sent }), "Schedule saved");
    if (r) { edited = false; load(); }
    return !!r;
  };
  const load = async () => {
    const r = await api("/api/settings").catch((e) => { fill(body, h("div", { class: "notice bad" }, e.message)); return null; });
    if (!r) return;
    s = r;
    week = hoursWeek(r.hours || []);
    use = !!r.hours_on;
    waitOn = r.hours_wait_for_players !== false; waitMin = r.hours_wait_minutes || 30; backupFirst = r.hours_backup_first !== false;
    restartEmpty = !!r.restart_when_empty;
    cronRestart = r.schedule_restart || ""; cronBackup = r.schedule_backup || "";
    restart = readRestart(cronRestart); backup = readBackup(cronBackup);
    if (auto === null) auto = isOwner() ? await api("/api/hub/autostart").catch(() => ({ supported: false })) : { supported: false };
    render();
  };
  fill(main, h("h1", { class: "view-title" }, "Schedule"), body);
  load();
  return { refresh: () => {} };
};

// World tools: game rules with what they do, the world border, and pre-generating terrain
// with Chunky. They use the running server's own commands.
function worldTools() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = h("div", { class: "card mt" }, h("h3", {}, "World tools"), body);
  let poll = null;
  const addChunky = async () => {
    const r = await act(() => api("/api/mods/add", { method: "POST", body: { source: "modrinth", id: "chunky", required: false } }));
    if (!r) return;
    const st = status || {};
    if (st.minecraft && can("updates.apply") && await ask(t("Chunky is added. Install it now?") + "\n\n" + tf("The server updates its mods for Minecraft {minecraft} and restarts (players get the countdown first).", { minecraft: st.minecraft }), { ok: "Install now" }))
      await act(() => api("/api/updates/apply", { method: "POST", body: { target: st.minecraft } }), "Installing Chunky…");
    else toast("Chunky is added: it's installed with the next update.");
  };
  const load = async () => {
    const r = await api("/api/world/tools").catch(() => null);
    if (!r) return;
    clearTimeout(poll);
    if (!r.running) {
      fill(body, h("p", { class: "muted small" }, r.left
        ? "Its Minecraft is still running from before. Stop it and start the server again to change game rules, world border, or terrain pre-generation."
        : "Start the server to change game rules, world border, or terrain pre-generation."));
      return;
    }
    const rule = (x) => {
      const input = x.kind === "bool" ? h("input", { type: "checkbox", checked: x.value === "true" }) : h("input", { type: "number", value: x.value, class: "narrow" });
      input.addEventListener("change", () => act(() => api("/api/world/rule", { method: "POST", body: { rule: x.id, value: x.kind === "bool" ? String(input.checked) : input.value } }), tf("{id} changed", { id: x.id })));
      // (command blocks: the same permission as the setting they were, access.RULE_NEEDS)
      if (/^commandblocks(enabled|work)$|^enablecommandblocks$/.test(x.id.replace(/_/g, "").toLowerCase()) && !maySetProperty("enable-command-block")) notYours(input);
      return h("label", { class: "row rule" }, input, h("span", { class: "grow" }, h("code", {}, x.id), " ", h("span", { class: "muted small" }, x.words)));
    };
    const otherName = h("input", { placeholder: "any game rule", class: "mono" }), otherValue = h("input", { placeholder: "true, false or a number", class: "mono" });
    const size = h("input", { type: "number", min: 16, placeholder: "e.g. 10000", value: r.border && r.border < 59999968 ? Math.round(r.border) : "" });
    const bx = h("input", { type: "number", value: 0, class: "narrow", "aria-label": "Centre X" }), bz = h("input", { type: "number", value: 0, class: "narrow", "aria-label": "Centre Z" });
    const radius = h("select", {}, [["1000", "1,000 blocks (quick)"], ["2500", "2,500 blocks"], ["5000", "5,000 blocks (hours)"], ["10000", "10,000 blocks (a long while)"]].map(([v, t]) => h("option", { value: v }, t)));
    const pg = r.progress;
    const chunkyAct = (action, extra = {}) => act(() => api("/api/world/chunky", { method: "POST", body: { action, ...extra } }), null).then((x) => { if (x) toast(x.message); setTimeout(load, 1500); });
    fill(body,
      h("h4", {}, "Game rules"),
      r.rules.length ? h("div", { class: "rules" }, r.rules.map(rule)) : h("p", { class: "muted small" }, "The server didn't say its game rules (it may still be starting)."),
      h("details", { class: "small mt-s" }, h("summary", {}, "Another game rule (power users)"),
        h("div", { class: "row mt-s" }, otherName, otherValue, h("button", { class: "btn small", onclick: () => otherName.value.trim() &&
          act(() => api("/api/world/rule", { method: "POST", body: { rule: otherName.value.trim(), value: otherValue.value.trim().toLowerCase() } }), "Game rule changed") }, "Set"))),
      h("h4", { class: "mt" }, "World border", infoTip("A border keeps the world a size this computer can handle and players can find each other in.")),
      h("p", { class: "muted small" }, r.border && r.border < 59999968 ? tf("The world is {n} blocks wide.", { n: Math.round(r.border).toLocaleString() }) : "No border: the world goes on (almost) for ever."),
      h("div", { class: "row" }, h("label", {}, "Width (blocks)", size), h("label", {}, "Centre X", bx), h("label", {}, "Centre Z", bz),
        h("button", { class: "btn", onclick: () => size.value && act(() => api("/api/world/border", { method: "POST", body: { diameter: Number(size.value), x: Number(bx.value), z: Number(bz.value) } }), "World border set").then(load) }, "Set border")),
      !r.chunky && !can("mods.manage") ? null : h("h4", { class: "mt" }, "Pre-generate terrain", infoTip("Making new terrain is the heaviest thing a server does. Generating it ahead of time, while nobody's playing, means no lag spikes when people explore.")),
      r.chunky ? [
        pg ? h("div", { class: "mt-s" }, h("div", { class: "bar" }, h("span", { class: "bar-fill", "data-pct": String(pg.percent || 0) })),
          h("div", { class: "muted small" }, pg.running ? tf("{percent}% done", { percent: (pg.percent || 0).toFixed(1) }) : "Finished (or stopped).")) : null,
        h("div", { class: "row mt-s" }, radius, h("button", { class: "btn primary", onclick: () => chunkyAct("start", { radius: Number(radius.value), x: Number(bx.value), z: Number(bz.value) }) }, "Start"),
          h("button", { class: "btn small", onclick: () => chunkyAct("pause") }, "Pause"), h("button", { class: "btn small", onclick: () => chunkyAct("continue") }, "Continue"),
          h("button", { class: "btn small ghost", onclick: () => chunkyAct("cancel") }, "Cancel"))]
        : !can("mods.manage") ? null : h("div", { class: "row" }, h("button", { class: "btn", onclick: addChunky }, "Add Chunky"), infoTip("A free mod (from Modrinth) that pre-generates the world.")));
    body.querySelectorAll(".bar-fill[data-pct]").forEach((b) => { b.style.width = `${b.dataset.pct}%`; });
    if (pg && pg.running) poll = setTimeout(load, 10000);
  };
  return { el, load };
}

// The web map (webmap.py): BlueMap (3D) or Dynmap, a live map of the world in a browser tab.
function webMapCard() {
  const body = h("div", {}, h("p", { class: "muted small" }, "Loading…"));
  const el = h("div", { class: "card mt" }, h("h3", {}, "Web map", infoTip("A live map of the world that you and your friends open in a browser: see the terrain, builds and who is where.")), body);
  const add = async (kind, name) => {
    const r = await act(() => api("/api/webmap/add", { method: "POST", body: { kind } }));
    if (!r) return;
    const st = status || {};
    if (st.minecraft && can("updates.apply") && await ask(tf("{name} is added. Install it now?", { name }) + "\n\n" + tf("The server updates its mods for Minecraft {minecraft} and restarts (players get the countdown first).", { minecraft: st.minecraft }), { ok: "Install now" }))
      await act(() => api("/api/updates/apply", { method: "POST", body: { target: st.minecraft } }), tf("Installing {name}…", { name }));
    else toast(tf("{name} is added: it's installed with the next update.", { name }));
    load();
  };
  const load = async () => {
    const r = await api("/api/webmap").catch(() => null);
    if (!r) return;
    const manages = can("mods.manage");
    if (!r.kind) {
      // Only the maps that have a build for this server (false: none; null: couldn't check, so the add itself tells).
      const offered = [["bluemap", "BlueMap", "3D, looks like the game. Needs more disk space and a while to draw the first time."],
        ["dynmap", "Dynmap", "Flat, like a road map. Lighter."]].filter(([kind]) => (r.available || {})[kind] !== false);
      el.classList.toggle("hidden", !(manages || r.listed || !r.runs_mods || !offered.length));  // (nothing but a button they can't use)
      fill(body,
        r.listed ? h("p", { class: "small" }, tf("{name} is added and is installed with the next update.", { name: r.maps[r.listed] }))
          : !r.runs_mods ? h("p", { class: "muted small" }, "A web map needs a server that runs mods or plugins; this one runs plain Minecraft.")
          : !offered.length ? h("p", { class: "muted small" }, (r.minecraft ? tf("BlueMap and Dynmap don't support Minecraft {version} yet.", { version: r.minecraft }) : t("BlueMap and Dynmap don't support this version of Minecraft yet.")))
          : h("div", { class: "row wrap" }, offered.map(([kind, name, about]) =>
            h("span", { class: "row" }, h("button", { class: "btn", onclick: () => add(kind, name) }, tf("Add {name}", { name })), infoTip(about)))));
      return;
    }
    const portIn = h("input", { type: "number", min: 1024, max: 65535, value: r.port, class: "narrow", "aria-label": "Map port" });
    fill(body,
      r.accepted === false ? h("div", { class: "notice warn small" },
        h("p", {}, "BlueMap draws the map with Minecraft's own textures, which it downloads from Mojang. It waits for your OK."),
        !manages ? null : h("button", { class: "btn small primary", onclick: () => act(() => api("/api/webmap/accept", { method: "POST", body: {} }), "BlueMap starts drawing the map").then(load) }, "OK, download them")) : null,
      !r.configured ? h("p", { class: "muted small" }, tf("{name} sets itself up the first time the server starts with it.", { name: r.name }))
        : r.answers ? h("div", { class: "row" }, h("span", { class: "ok-text small grow" }, tf("✓ {name} is running.", { name: r.name })),
          h("a", { class: "btn small primary", href: hubInfo && hubInfo.local ? r.local_url : r.lan_url || r.local_url, target: "_blank", rel: "noopener noreferrer" }, "Open the map ↗"))
          : h("p", { class: "muted small" }, r.running ? tf("{name} isn't answering on port {port} yet (it can take a minute after the server starts).", { name: r.name, port: r.port }) : "Start the server to see the map."),
      r.lan_url ? h("p", { class: "small" }, "On your network: ", h("code", {}, r.lan_url)) : null,
      h("p", { class: "muted small" }, "Anyone with the address can see the map.", infoTip(tf("Friends outside your home need the map's port forwarded on the router, like the game's. Remove {name} on the Mods page to stop it.", { name: r.name }))),
      r.configured && isOwner() ? h("div", { class: "row" }, h("label", {}, "Port", portIn),
        h("button", { class: "btn small", onclick: () => act(() => api("/api/webmap/port", { method: "POST", body: { port: Number(portIn.value) } })).then((x) => { if (x) toast(x.message); load(); }) }, "Change port")) : null);
  };
  return { el, load };
}

// Discord's own instructions for making a webhook (a server's Settings, #37).
const DISCORD_WEBHOOK_HELP = "https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks";

// The picture players see next to a server in Minecraft's server list (#50): any picture, made 64 × 64 here
// (the middle square of one that isn't square); servericon.py checks it.
function serverIconCard(thisServer) {
  const el = h("div", { class: "card mt" });
  let stamp = (thisServer() || {}).icon || null;
  const picker = h("input", { type: "file", accept: "image/*", class: "hidden", "aria-label": "Choose a picture for the server icon" });
  const remember = (v) => {  // (the server's card on Your servers shows it too)
    stamp = v;
    const me = thisServer();
    if (me) me.icon = v;
    render();
  };
  picker.onchange = () => {
    const file = picker.files[0];
    picker.value = "";
    if (!file) return;
    act(async () => {
      let picture;
      try { picture = await createImageBitmap(file); } catch { throw new Error(t("That file isn't a picture this browser can open.")); }
      const canvas = h("canvas", { width: 64, height: 64 });
      const g = canvas.getContext("2d");
      g.imageSmoothingQuality = "high";
      const side = Math.min(picture.width, picture.height);
      g.drawImage(picture, (picture.width - side) / 2, (picture.height - side) / 2, side, side, 0, 0, 64, 64);
      const r = await api("/api/server-icon", { method: "POST", body: { png: canvas.toDataURL("image/png").split(",")[1] } });
      remember(r.icon);
    }, "Server icon saved. Minecraft shows it from the next restart.");
  };
  const render = () => {
    if (!can("settings.safe")) { el.classList.add("hidden"); return; }
    el.classList.remove("hidden");
    fill(el, h("h3", {}, "Server icon",
        infoTip("The picture next to this server in Minecraft's server list. Any picture works: it's cut to a 64 × 64 square. It shows from the next restart.")),
      h("div", { class: "row" },
        stamp ? h("img", { class: "server-icon", src: `${scoped("/api/server-icon")}?v=${stamp}`, alt: t("This server's icon"), width: 64, height: 64 })
          : h("span", { class: "muted" }, "Now: Minecraft's own picture"),
        h("button", { class: "btn", type: "button", onclick: () => picker.click() }, "Choose a picture…"),
        stamp ? h("button", { class: "btn ghost", type: "button",
          onclick: () => act(async () => { await api("/api/server-icon/remove", { method: "POST", body: {} }); remember(null); },
            "Server icon removed. Minecraft's own picture is back from the next restart.") }, "Remove") : null,
        picker));
  };
  render();
  return el;
}

views.settings = () => {
  const form = h("form", { class: "card" });
  let edited = false;  // changes not saved yet
  // Save settings and Cancel stay at the bottom of the screen while the settings are in view.
  const saveBtn = h("button", { class: "btn primary", type: "submit" }, "Save settings");
  const cancelBtn = h("button", { class: "btn", type: "button", disabled: true, onclick: () => { setEdited(false); load(); toast("Changes cancelled"); } }, "Cancel");
  const barNote = h("span", { class: "muted small grow", role: "status" });
  const bar = h("div", { class: "save-bar" }, saveBtn, cancelBtn, barNote);
  const setEdited = (on) => {
    edited = on;
    cancelBtn.disabled = !on;
    bar.classList.toggle("edited", on);
    barNote.textContent = t(on ? "You have changes that aren't saved." : "Memory, port and advanced changes apply at the next restart.");
  };
  setEdited(false);
  form.addEventListener("input", () => setEdited(true));
  form.addEventListener("change", () => setEdited(true));
  let save = async () => false;
  guardLeave(form, () => edited, { save: () => save(), discard: () => setEdited(false) });
  const load = async () => {
    const s = await api("/api/settings").catch(() => null);
    if (!s) return;
    const f = {};
    const sel = (k, opts, labels = {}) => (f[k] = h("select", {}, opts.map((o) => h("option", { value: o }, labels[o] || o))), f[k].value = s[k], f[k]);
    const txt = (k, extra = {}) => (f[k] = h("input", { value: s[k], ...extra }));
    // (each box beside its words, whatever the width: see .checks and .check-row)
    const chk = (k, text, tip) => h("label", { class: "row check-row" }, (f[k] = h("input", { type: "checkbox", checked: s[k] })), h("span", {}, text, tip ? infoTip(tip) : null));
    const advanced = { ...s.properties };
    // In newer Minecraft some are game rules, which only a running server has (#725), and two do nothing any more (#740).
    const off = Object.fromEntries([...(s.gone_settings || []).map((k) => [k, GONE_SETTING]),
      ...(s.game_rules || []).filter((k) => !(k in s.properties)).map((k) => [k, s.game_runs ? "The server didn't say in time what this is. Open this page again in a moment."
        : "Start the server to see and change this: this Minecraft version keeps it in the world."])]);
    const advancedEl = h("details", { class: "advanced mt-l" },
      h("summary", {}, "Advanced server settings"),
      h("p", { class: "muted small" }, "Additional server.properties options (apply on next restart)."),
      propsEditor(s.properties_schema, advanced, off));
    fill(form,
      h("h3", {}, "Updates"),
      h("div", { class: "grid" },
        h("label", {}, "Minecraft version", sel("strategy", s.choices.strategy, {
          "latest-compatible": "Newest version your mods support (recommended)",
          "latest": "Newest version (waits for all mods)",
          "mods-only": "Stay on this version (mods still update)" })),
        h("label", {}, "Mod builds to use", sel("mod_channel", s.choices.mod_channel, {
          release: "Releases only", beta: "Releases and betas", alpha: "Releases, betas, and alphas" })),
        h("label", {}, "Check every (e.g. 6h, 30m)", txt("check_interval")),
        h("label", {}, "In-game warnings (minutes)", txt("warn_minutes", { value: s.warn_minutes.join(", "), placeholder: "10, 5, 1" }))),
      h("div", { class: "checks mt" },
        chk("auto_upgrade", "Auto-update", "Applies updates automatically. New Minecraft versions wait until every mod supports them."),
        chk("wait_for_empty", "Wait until nobody is online"),
        chk("verify_boot", "Test-boot and roll back on failure"),
        chk("rehearse", "Test new Minecraft versions on a copy first"),
        chk("find_lag", "Auto-diagnose lag", "Automatically profiles and reports the cause when the server keeps lagging with players online.")),
      h("h3", { class: "mt-l" }, "Server"),
      h("div", { class: "grid" },
        h("label", {}, "Memory (e.g. 6G)", txt("memory")),
        h("label", {}, "Port players connect to", txt("port", { type: "number", min: 1024, max: 65535 })),
        h("label", {}, "Discord webhook URL", txt("discord_webhook", { type: "url", placeholder: "https://discord.com/api/webhooks/…" }),
          h("a", { class: "small", href: DISCORD_WEBHOOK_HELP, target: "_blank", rel: "noopener noreferrer" }, "How to make a webhook ↗")),
        // Limits (limits.py): CPU cores where the computer allows it, and a lower priority everywhere.
        s.can_pin_cores ? h("label", {}, h("span", {}, "CPU cores", infoTip("Leaves the other cores to the rest of this computer (and other servers). Applies at the next start.")),
          (f.cpu_cores = h("select", {}, h("option", { value: "0" }, t("All ({n})").replace("{n}", s.cpu_count)),
            Array.from({ length: Math.max(0, s.cpu_count - 1) }, (_, i) => h("option", { value: String(i + 1), selected: s.cpu_cores === i + 1 }, String(i + 1)))))) : null),
      h("div", { class: "checks mt" },
        chk("restart_on_crash", "Restart after crashes"),
        chk("aikar_flags", "Use Aikar's flags", "Tuned garbage-collection settings that reduce lag spikes with 16 GB+ RAM."),
        h("label", { class: "row check-row" },
          (f.priority = h("input", { type: "checkbox", checked: s.priority === "low" })),
          h("span", {}, "Lower CPU priority", infoTip("Other programs and servers get priority when the CPU is busy.")))),
      isOwner() ? h("h3", { class: "mt-l" }, "playit.gg tunnel") : null,
      h("div", { class: "grid" },
        h("label", {}, h("span", {}, "playit.gg address", infoTip("For friends outside your home when you can't forward ports: their game joins through this Java tunnel address. Leave empty to use your own address.")),
          txt("tunnel_address", { placeholder: "e.g. name.gl.joinmc.link (optional)", class: "mono" }))),
      isOwner() ? playitNote() : null,
      !canView("backups") ? null : h("p", { class: "muted small mt-l" }, "Backup retention and external copy settings are on the Backups page."),
      advancedEl,
      bar,
    );
    if (!isOwner()) for (const k of ["discord_webhook", "port", "tunnel_address"]) {  // (the owner's: not shown to others)
      const l = f[k] && f[k].closest("label");
      if (l) l.classList.add("hidden");
    }
    if (!isOwner()) {  // (the settings they may see but not change, #729)
      const groups = [...new Set(s.properties_schema.map((p) => p.group))];  // (in propsEditor's order: a box each)
      const props = groups.flatMap((g) => s.properties_schema.filter((p) => p.group === g));
      const grey = [...Object.keys(f).filter((k) => k in s && !maySet(k)).map((k) => f[k]),
        ...[...advancedEl.querySelectorAll(".props input, .props select")].filter((_, i) => !maySetProperty(props[i].key))];
      notYours(grey);
      if (grey.length) form.prepend(greyNote());
    }
    form.onsubmit = (e) => { e.preventDefault(); save(); };
    const fields = () => ({
      strategy: f.strategy.value, mod_channel: f.mod_channel.value, check_interval: f.check_interval.value.trim(),
      warn_minutes: f.warn_minutes.value.split(",").map((x) => x.trim()).filter(Boolean).map(Number),
      auto_upgrade: f.auto_upgrade.checked, wait_for_empty: f.wait_for_empty.checked, verify_boot: f.verify_boot.checked,
      rehearse: f.rehearse.checked, find_lag: f.find_lag.checked, memory: f.memory.value.trim(),
      priority: f.priority.checked ? "low" : "normal", ...(f.cpu_cores ? { cpu_cores: Number(f.cpu_cores.value) } : {}), discord_webhook: f.discord_webhook.value.trim(),
      port: Number(f.port.value),
      restart_on_crash: f.restart_on_crash.checked, aikar_flags: f.aikar_flags.checked,
      tunnel_address: f.tunnel_address.value.trim(),
    });
    // Only what was changed here is sent: the rest may have been saved from another page since this one opened (#490).
    const opened = fields();
    save = async () => {
      const all = fields();
      const body = Object.fromEntries(Object.entries(all).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(opened[k])));
      body.properties = changedProps(advanced, s.properties);
      if (!isOwner()) for (const k of Object.keys(body)) if (k !== "properties" && !(k in s)) delete body[k];  // (the owner's settings)
      const gb = memoryGb(all.memory);
      if (gb > AIKAR_ABOVE_GB && !all.aikar_flags && can("runtime.configure")) {
        offerAikar(gb, () => { f.aikar_flags.checked = true; act(() => api("/api/settings", { method: "POST", body: { aikar_flags: true } }), "Aikar's flags on").then(load); });
      }
      const r = await act(async () => {  // ("Settings saved" only when they were: keeping the whitelist on saves nothing)
        const saved = await whitelistOffAsked((extra) => api("/api/settings", { method: "POST", body: { ...body, ...extra } }));
        const missed = saved ? (saved.not_set || []).map((k) => t((s.properties_schema.find((p) => p.key === k) || {}).label || k)) : [];
        if (missed.length) toast(tf("Not changed, because the game didn't confirm it: {settings}. Everything else is saved.", { settings: missed.join(", ") }), true);
        else if (saved) toast("Settings saved");
        return saved;
      });
      if (r) setEdited(false);
      load();
      return !!r;
    };
  };
  const thisServer = () => hubInfo && hubInfo.servers ? hubInfo.servers.find((x) => x.id === server) : null;
  const danger = delegate(h("div", { class: "card danger-zone mt" }), {
    delete: () => { const me = thisServer(); if (me) deleteServer(me, () => { location.hash = "#servers"; }); } });
  const renderDanger = () => {
    const me = thisServer();
    if (!me || hubInfo.single || !can("server.delete")) { refill(danger, "none"); danger.classList.add("hidden"); return; }
    danger.classList.remove("hidden");
    refill(danger, JSON.stringify([me.id, me.name, me.state, me.folder]), h("h3", {}, "Delete this server"),
      h("div", { class: "row" },
        h("span", { class: "grow muted" }, "Remove from your list, with an option to also delete world, mods, and backups."),
        h("button", { class: "btn danger", "data-act": "delete", "data-fkey": "delete" }, "Delete server…")));
  };
  // Move to another computer: export everything to one file, import it there.
  const exportCard = h("div", { class: "card mt" });
  const loadExports = async () => {
    const r = can("server.export") ? await api("/api/export").catch(() => null) : null;
    if (!r) { exportCard.classList.add("hidden"); return; }
    fill(exportCard, h("h3", {}, "Move to another computer", infoTip("Export saves this server in one .zip, and you pick what goes in: the world, mods, settings, player lists, backups. " +
        "On the other computer, install Craft Conductor, then choose Import a server on the server list. The world is saved first, " +
        "so this works while the server runs. Passwords, keys and IP addresses stay behind unless you pick them: then they're locked " +
        "with a password Craft Conductor makes. To carry the export, copy it or press Download (moving the file itself can keep it " +
        "readable by this computer's account only).")),
      h("p", { class: "muted small" }, "Package this server into a .zip to move to another computer."),
      h("div", { class: "row" },
        h("button", { class: "btn primary", disabled: !!(status && status.job), onclick: startExport }, "Export server…")),
      r.exports.length ? h("table", { class: "mt-s" },
        h("thead", {}, h("tr", {}, h("th", {}, "Export"), h("th", {}, "Made"), h("th", {}, "Size"), h("th", {}))),
        h("tbody", {}, r.exports.map((x) => h("tr", {},
          h("td", {}, h("code", { translate: "no" }, x.name)), h("td", {}, fmtTime(x.created)), h("td", {}, fmtBytes(x.size)),
          h("td", { class: "row" },
            h("a", { class: "btn small", href: scoped(`/api/export/download?name=${encodeURIComponent(x.name)}`), download: x.name }, "Download"),
            h("button", { class: "btn small danger", onclick: async () => (await ask(tf("Delete {name}?", { name: x.name }), { ok: "Delete", danger: true })) && act(() => api("/api/export/delete", { method: "POST", body: { name: x.name } }), "Deleted").then(loadExports) }, "Delete"))))))
        : null,
      h("div", { class: "row mt-s" }, h("p", { class: "muted small grow" }, "Exports are kept in ", h("code", {}, r.folder)),
        folderBtn("exports", "Exports folder"), folderBtn("server", "Server folder")));
  };
  const worldCard = card(["World", infoTip("The current world is backed up first (see Backups), so you can go back.")],
    h("p", { class: "muted small" }, "Replace with a singleplayer world or a world .zip."),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: () => pickWorld(async (w) => {
        if (!(await ask(tf("Replace this server's world with {name}? The current world is backed up first.", { name: w.name }), { ok: "Replace", danger: true }))) return;
        await act(() => api("/api/world/replace", { method: "POST", body: { world: w.world } }), "Replacing the world…");
      }) }, "Replace the world…"),
      folderBtn("world", "World folder")));
  worldCard.classList.add("mt");
  // Each part for those who can use it (#729). The world: its two sources (this computer's games, an upload) are the owner's.
  const seesForm = canAny(["settings.safe", "runtime.configure", "updates.apply"]);
  const tools = can("settings.safe") ? worldTools() : null;
  const map = can("mods.view") ? webMapCard() : null;
  const iconCard = serverIconCard(thisServer);
  fill($("#main"), h("h1", { class: "view-title" }, "Server settings"), seesForm ? form : null, iconCard, isOwner() ? worldCard : null,
    tools && tools.el, map && map.el, exportCard, danger);
  if (tools) tools.load();
  if (map) map.load();
  if (seesForm) load();
  loadExports();
  renderDanger();
  return { onStatus: renderDanger, onJobDone: loadExports };
};
