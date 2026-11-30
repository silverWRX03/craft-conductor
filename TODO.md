# To do

Two lists: things only you can do (outside the code: accounts, settings, hardware), and what
Claude works on next. What's shipped is in [CHANGELOG.md](CHANGELOG.md); manual tests on real
hardware are tracked in `testing/` (`python tools/real_world_tests.py summary`), not here.

## For you (outside tasks)

- [ ] **Windows code signing:** apply to the SignPath Foundation (see
      [docs/code-signing.md](docs/code-signing.md)). Once accepted, add the repository variable
      `SIGNPATH_ORGANIZATION_ID` and the secret `SIGNPATH_API_TOKEN`; releases are then signed
      and Windows stops warning about craft-conductor. It's also the fix for #206 (Smart App
      Control blocks unsigned programs on new Windows 11 PCs).

## For Claude (next work)

The numbers are names that pull requests and issues refer to ("roadmap 47"); the order below is
the priority.

### Next, in order

1. **Fix the bugs found testing 0.30.7:** #354–#361, and #332 (notifications set up in two places);
   #306 (the friend renames a server) goes with #355. Then release 0.31.0 with them and what's
   already on main (below).
2. **45** Easier server scheduling (the Schedule page: merged).
3. **Before the public launch:** **43** first server reworked (the guide: in review),
   and a light pass of **42** (readability).

### After that

- **40** Backups to Google Drive, Dropbox, OneDrive and iCloud Drive (see its plan: much of it
  works already).
- **33** Contextual help drawer.
- **44** Modded server helper (after 43).

### Parked

Not planned now; their plans are kept below.

- **17** Scripting hooks and API tokens: only if users ask for it.
- **20** Translated user manual.
- **46** Research: wake on request.

Dropped (2026-11-29): 12 (players' bases and web map pins on the map), 19 (Velocity proxy
networks), 21 (servers on hosting sites), 24 (one dashboard for several computers), 30 (native
Bedrock servers: Geyser already lets Bedrock players join), 51 (recent servers in the left panel:
it made the panel busier), a store phone app (the installable web app does the job), and 49's
dinosaur game; 55 (Report a bug and GitHub links in the left panel: Help has them, 2026-11-30).

Done since the last tidy: 39 (choose where files are kept), 48 (hand downloads found in
Downloads, 0.29.0), 52 (the website), 56 (#254, 0.30.6). On main for 0.31.0 (merged 2026-11-29):
37 webhook help link and 50 server icon (#336); 49 setup steps, 53 make a modpack and 54 no load
check for a pack's own mods (#337); 47 players' ping (#338, with #341 and #342); 38 clean
uninstall (#352); and the Forge 1.20.3 fix (#343).

## Plans (details to start from)

Written down so the work can start without re-deriving it. The house rules in AGENTS.md apply to
all of them: manual (and wiki screenshots when a screen changes), CHANGELOG, translations
(`webui/i18n/*.json`), tests, a security then efficiency review, then PR, CI, merge, release.
Small items are grouped into one release to pay those costs once. Inspect the current code
before choosing an implementation. "To decide" marks details not settled yet: ask, don't assume.

**17. Scripting hooks and API tokens** — medium. Parked: only if users ask for it.
- Hooks: per server in `craft-conductor.toml` `[hooks]` (on_start, on_stop, on_join, on_leave, before_update,
  after_update, on_crash) = a script path inside the server folder (no shell strings; run with
  `subprocess.run([path], env=...)`, the event as environment variables such as CRAFT_CONDUCTOR_EVENT,
  CRAFT_CONDUCTOR_PLAYER; a timeout; output to the log). Owner-only to set (Settings → Hooks), never from a
  paired phone. Players' names must be validated before they go into env (they already are, by
  NAME_RE).
- API tokens: Craft Conductor settings → API tokens: make/revoke named tokens with a role
  (viewer/helper/owner-lite), stored hashed like paired devices (`webauth.Devices` pattern), sent
  as `Authorization: Bearer`. Same `device_allowed` rules; rate limit; list last used. Reuse the
  people and roles of 29 (0.28.0). Document the API (a Power users wiki page).

**20. Translated user manual** — large (mostly text). Parked.
- `manual.md` split by `## ` sections already (wiki). Add `manual.<lang>.md` for each language in
  `webui/i18n/` (machine-made, marked as such), served by language like `i18n/*.json`; the
  in-app manual picks the page language; the wiki gets per-language pages
  (`packaging/wiki.py`). "A way for people to fix translations": a "Suggest a better
  translation" link to a GitHub issue form with the section and language filled in.

**33. Contextual help in a collapsible right-side drawer.**
- Goal: pressing Help in a page/section opens that specific section's help in a drawer
  sliding in from the right, keeping the current task visible.
- Map each Help entry point to the corresponding manual section. Reuse the maintained help
  content instead of duplicating it; provide general help as a fallback where needed.
- Add an obvious control to collapse the drawer back to the right. Opening/closing it must
  preserve the current page, unsaved form values, selections, and scroll position.
- Make the drawer usable on small screens and with a keyboard/screen reader: meaningful
  labels, appropriate focus handling, Escape to close, focus returned to its trigger, and
  reduced-motion support. The Mod manager's drawer (`mod-manager-drawer` in `app.js`) is a
  starting point.
- Acceptance: Help opens the correct section from each supported context; collapse returns
  to the same work state; keyboard and mobile users can open, read, and close it reliably.

**40. Backups to Google Drive, Dropbox, OneDrive and iCloud Drive.**
- Much of it works already: the backups folder (**Craft Conductor settings → Folders**, item 39)
  can be a folder OneDrive, Dropbox or Google Drive syncs, and **Also copy every backup to** keeps
  a second copy anywhere.
- Decided (2026-11-29): **rclone for every service**, no S3 code of our own (S3 by hand means
  SigV4 signing, multipart uploads over 5 GB and list/delete, all in the standard library).
  - Craft Conductor downloads rclone itself like Java and playit.gg: a pinned version checked
    against rclone's published SHA-256 sums (MIT license: THIRD_PARTY_NOTICES.md).
  - S3-style storage (AWS, Cloudflare R2, Backblaze B2, Wasabi, MinIO): a form (endpoint, bucket,
    keys); the keys reach rclone through environment variables, never its command line.
  - Google Drive, Dropbox, OneDrive: rclone's browser sign-in, set up on the computer itself.
  - iCloud Drive: not through rclone (it keeps asking for Apple's two-factor code); its synced
    folder works already.
  - Scope: copy every backup to the cloud after it's made, keep the newest N there, and restore
    from the cloud (download, then the usual restore).
  - rclone's config holds sign-in tokens: in Craft Conductor's folder, readable by the account
    only, never logged, in an export only locked like the other secrets. Run as an argument
    list, never a shell.

**42. Readability and basic-operation review.**
- Go through the app's text and the websites (the invite page, the wiki, the website): plain
  words, short sentences, names that match the buttons, and that each page's main task works.

**43. First server, reworked** (reworks the guided first server, 0.15).
- Decided (2026-11-30): no separate wizard. The first time, New server shows its normal sections
  one at a time (Next, Back, Edit; Show all options turns it off), then the new server's Friends
  page has two hints (how friends outside get in, the invite links). It replaces the guided setup's
  checklist. First part: one mod list (Server / Players / Both), so setup has no friends' mods step.

**44. Modded server helper.**
- After the first server: a helper for building a server with mods. To decide: what it walks
  through (picking a loader, a modpack or single mods, dependencies, players' mods) and how it
  differs from today's New server.

**45. Easier server scheduling.**
- Scheduled restarts and backups (Settings → Schedule) should be easier and more intuitive to set
  up. To decide: what's confusing today (watch someone set one up first).

**46. Research: wake on request.** Parked.
- Can a stopped server start when a player tries to join (a small listener on the server's port
  that shows "starting, join again in a minute" in the server list, then hands the port over)?
  Look at how existing tools do it, the Minecraft status/handshake protocol, Bedrock, and the
  start time of big modpacks. Report before building.

