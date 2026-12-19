# craft-conductor: how we work on it

This file is the one set of house rules for every coding assistant (`CLAUDE.md` only imports it).
Edit the rules here.

craft-conductor is a Minecraft server manager: Python 3.11+, standard library only at runtime, and a
vanilla-JS web UI under a strict Content-Security-Policy (`src/craft_conductor/webui/`).

The control panel's code is plain scripts, one file per area (`webui/app-*.js`, then `app.js`: the
router and the start, last). They share one scope and load in `index.html`'s order, so code that
runs while the page loads (not inside a function) can only use what earlier files define. Put new
code in its page's file, and a new file in `index.html` before `app.js`. Tests read the code
through `tests/webui_sources.py`, never `app.js` alone.

## Naming

- Use `craft-conductor` for the command, distribution, configuration files, service names,
  invite scheme, and data directories. Python packages and identifiers use `craft_conductor`;
  environment variables use `CRAFT_CONDUCTOR_*`.
- The earlier naming cleanup was done with fresh installs: do not restore its retired command
  aliases or download names, or add automatic migration of the installation paths it retired.
  This covers that cleanup only. Releases are public now, so any future rename
  of a command, file, folder, service or data path needs a migration (or a compatibility alias)
  so existing installs keep working.

## Every change

- **Keep the help current.** When a feature is added, changed or removed, update in the same
  change:
  - the user manual, `src/craft_conductor/webui/manual.md` (shown in the app under Help → User manual).
    It's also the **wiki**: `packaging/wiki.py` makes a page of each `## ` section, with the
    screenshots in `src/craft_conductor/webui/screenshots` (see `IMAGES`, the same as
    `MANUAL_PICTURES` in `app-help.js`), and `.github/workflows/wiki.yml` publishes it on every change
    to main. Don't edit the wiki on GitHub: edit `manual.md`, or the hand-written pages in `wiki/`
    (Home, the Power users pages). A new screen or a changed look needs its screenshot retaken:
    `tests/test_screenshots.py` takes them all, with example servers (see its docstring);
  - the Help page (`HELP` in `src/craft_conductor/webui/app-help.js`) if it covers the feature;
  - the README, only for what a newcomer needs (the details live in the wiki);
  - any `docs/*.md` page that describes it.
  Use the button and page names as they appear in the app. A test
  (`test_the_manual_covers_every_page`) fails when a page in the app has no manual section, and
  `test_the_manual_names_buttons_the_app_has` when the manual says to press, tick or choose a
  bold name the app doesn't have.
- **UI design & style rules:** before designing or editing any page in `src/craft_conductor/webui/`,
  read `docs/ui-style-guide.md` (color tokens, calm tonal surface hierarchy, `>= 7:1` WCAG AAA contrast,
  `44x44px` targets, `.cta` discipline, Modern/Classic isolation, and canonical component patterns).
- **Translations:** the page's words are translated in `src/craft_conductor/webui/i18n/<language>.json`,
  keyed by the English text. New or changed words need an entry in every language file there.
  `tests/test_i18n.py` fails on text passed to `t()` that a language hasn't got, on a word one
  language has and another hasn't (a word that's the same in a language still gets an entry), and
  on translations whose English text is no longer on any page. Text written straight into `h()`
  that isn't translated yet is listed in `tests/i18n_untranslated.json`: the list may only get
  shorter, so new text needs its translations (take a line off when you translate it).
- **Tests:** a fix comes with a test that fails without it. `pytest -q` must pass (it also
  syntax-checks the web page scripts). The tests that drive the page in a browser (`test_ui_*` and a
  few others) skip themselves unless `CRAFT_UI_NODE` and `CRAFT_UI_PLAYWRIGHT` are set: run them
  for any change to the page (CI's `browser` job does too).
- **Before merging:** review the change for **security** (anything reachable from the
  network, files and paths, secrets, input that ends up in commands), then for **efficiency**
  (polling, per-request work, caching). Fix what's found before the merge.
- Never commit secrets (API keys, tokens). Fake tokens in tests must not look like real ones.

## Bugs and the changelog

- Bugs and ideas are GitHub issues (the "Report a bug" / "Suggest an idea" forms). A fix
  refers to its issue in the pull request ("Fixes #12"), so merging closes it.
- Every change that users notice gets a line in `CHANGELOG.md` under the upcoming version
  ("not released yet"): Added / Changed / Fixed, in plain words, bugs described the way
  users saw them (with the issue number when there is one). Describe what people see and can
  do, not how it's built: no colour codes, pixel sizes, file names or design jargon.

## Releasing

1. In `CHANGELOG.md`, turn "(not released yet)" into the release date; bump
   `src/craft_conductor/__init__.py`.
2. Merge the pull request with the expected head SHA, then run `release.yml` on `main` with
   the new version, stage **candidate**. It publishes a **release candidate**: a GitHub
   pre-release (not "latest"; only beta-channel copies are offered it), with the container image
   under its version tag only. The release notes link the changelog.
3. Start the release's real-world test run on the candidate's files
   (`python tools/real_world_tests.py new-run`, see below), in this order:
   - the fix and feature tests first. A failed test: file the issue, fix it, and publish a new
     candidate of the same version (`release.yml`, stage candidate, **replace** ticked), then test
     again on the new files. The `release-tags` ruleset keeps `v*` tags from being deleted, so set it to
     **Disabled** for that run and back to **Active** after (don't delete the tag by hand); with it on,
     the run stops before changing anything;
   - only when they all pass and no issue blocks the release: the release-gate tests, once, on
     that same candidate. A gate test that fails means a fix, a new candidate, and the run again.
4. When every test passes, run `release.yml` with stage **promote**. It builds nothing: that same
   pre-release becomes the latest stable release (same files, same checksums), the image's
   `:latest` moves to the tested image, and the website (with the invite page, `site/join/`) is
   published.
5. Comment on the issues fixed in it: "Fixed in <version>". Then check that each of them is
   closed: "Fixes #N" doesn't close an issue when the pull request was merged into another
   branch first, or its base was changed. Close any still open by hand.

A beta version (0.3.0b1) needs no promotion: its candidate run publishes it as the beta release.
`python tools/real_world_tests.py summary` shows what's left of the gate.

The in-app manual ships inside the release, so updating craft-conductor updates its help too.

## Manual real-world testing

Before claims about feature status, regressions or release readiness, consult `testing/README.md`, `testing/catalog.json` and the latest relevant versioned run in `testing/runs/`. Manual results and automated CI are separate. An untested scenario is not proof a feature is missing, and a code fix is not proof a real-world retest passed.

For each user-visible new feature or bug fix, add a stable-ID acceptance/regression test in `testing/catalog.json` using `python tools/real_world_tests.py add-test`; include its ID when creating that release's test run (`--features` or `--fixes`). Do not overwrite historical results or silently inherit passes between releases. Minecraft/loader changes call for a broader `--kind minecraft` run. Keep the default smoke gate and original automated tests.

The release gate runs on Windows for every release, on its release candidate, after its fix and feature tests all pass (see Releasing). A minor release (0.x.0, `--kind feature`) runs the whole gate. A patch (0.x.y, `--kind patch`) runs the core gate, which Claude runs alone (clean install, real servers, backup/restore, update recovery, Defender, 24 hours), plus the gate tests of the areas it changed (`new-run --changes friends,reach,phone,files,mod-sites,players,updates` or `none`; see `testing/README.md`), so the owner's friend, router and phone tests come only when that code changed. The screen-reader check (818) runs only when the release changes the control panel's pages (`new-run --ui-changes yes`). Linux and Docker get their own run (`<version>-linux`: the Linux x64 tests 737–745, the Docker tests 754–761, and the gate where it applies) only for a release that changes Linux or Docker code: the service install, the Linux build or packaging, the Dockerfile or compose file. Otherwise they rely on CI's smoke tests.

Claude Code in VS Code can use `python tools/real_world_tests.py` to list, record, report, validate and export sanitized public results. Only mark manual tests passed when a human or agent actually performed them. Seek approval before affecting non-disposable servers, routers, firewalls or personal devices. The repository is public: never commit private credentials, machine-specific logs, names, addresses or raw testing evidence.
