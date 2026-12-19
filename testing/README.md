# Real-world testing (human + Claude Code)

This is the authoritative record of **manual real-hardware tests**. It complements, not replaces, `pytest`, `test.yml`, packaged smoke tests and real Minecraft CI (`e2e.yml`). Historical results are never silently reused as passes for a newer Craft Conductor version.

## Source files

- `catalog.json` — one definition per test, with stable numeric IDs.
- `runs/*.json` — immutable-by-default per-release / per-environment testing runs. Record results explicitly; a new release starts with **no passes**.
- `runs/legacy-spreadsheet-0.27.0.json` — import of the provided Excel snapshot; preserved separately as historical evidence. Its notes sometimes mention earlier runs, but the workbook does not constitute individually structured historic run records.
- `imports/` — additional handoff/context imported from the workbook. Review before making public.

## Testing with Claude in VS Code

The `/real-world-test` command (`.claude/skills/real-world-test/SKILL.md`) has Claude Code carry out a run with you: it tests what it can on its own in an isolated installation, tells you what to do for the rest, and records only results that were actually done. Start it any of these ways:

- **Terminal → Run Task… → Real-world tests: start Claude**, then type the run id (`v0.28.0-win11`), `new 0.28.0` for a new run, `part 2` for a part of [docs/real-world-testing.md](../docs/real-world-testing.md), or nothing to choose from the summary;
- the terminal's **+** dropdown → **Claude (real-world tests)**;
- in any Claude Code session (the VS Code panel or `claude` in a terminal): `/real-world-test v0.28.0-win11`.

The other **Real-world tests:** tasks show the summary, what's left in a run, and the catalog check. They need `python` on the PATH and `claude` installed and signed in.

## Claude Code / VS Code commands

Run these from the repository root in a VS Code terminal (Windows PowerShell is supported):

```powershell
python tools/real_world_tests.py summary
python tools/real_world_tests.py list --search Geyser
python tools/real_world_tests.py new-run --run v0.28.1-win11 --version 0.28.1 --kind patch --os "Windows 11" --fixes 877 --ui-changes no --changes none
python tools/real_world_tests.py list --run v0.28.1-win11
python tools/real_world_tests.py record --run v0.28.1-win11 --id 877 --status pass --tester "local manual tester" --notes "Started real Forge 26.x and joined client"
python tools/real_world_tests.py report --run v0.28.1-win11 --missing
python tools/real_world_tests.py verify
```

For a release with no feature or fix changes, use `--confirm-no-changes` explicitly. Test result status values: `pass`, `fail`, `blocked`, `na`, `not-tested`. For a correction to an existing result pass `--replace` (the previous result is retained in `supersedes`); otherwise edits refuse to overwrite recorded results. `--evidence` should contain an issue link or **sanitized** artifact reference; never paste secret logs into this public repository.

## New tests required on changes

For each user-visible feature: add at least one applicable real-world acceptance case to the catalog and include its ID with `--features N` on that release run. For each bug fix: add or identify a reproducing regression test and include its ID with `--fixes N`.

```powershell
python tools/real_world_tests.py add-test --section "Feature: Bedrock" --step "On a Paper server, enable Geyser and connect a Bedrock client" --tag minecraft-version
python tools/real_world_tests.py new-run --run v0.29.0-win11 --version 0.29.0 --kind feature --os "Windows 11" --features 882 --fixes 877 --ui-changes yes
```

## Tests that will not be run (N/A)

Record `na` when a test will not be run: it's out of date (the feature changed or was removed), or it needs hardware the owner doesn't have (a Mac). The notes say that the test will not be run and why. On the public dashboard an N/A test's row is struck through, and N/A tests aren't counted in the numbers at the top. Unlike a test on hold, an N/A test stays visible, so it's clear why it isn't run.

## Tests on hold

A test can be put **on hold** without deleting it: it stays in `catalog.json` (with an `on_hold` reason) and in the runs that already have its result, but new runs leave it out, `report` doesn't count it, `record` refuses it, and the public dashboard doesn't show it or its results. The Dad Test (31–49, 781–801 and gate 821) is on hold until the product is stable.

```powershell
python tools/real_world_tests.py hold --ids 31-49,781-801,821 --reason "Dad Test: on hold until the product is stable"
python tools/real_world_tests.py unhold --ids 31-49,781-801,821
```

A `--kind minecraft` run includes the 20 existing release-gate tests plus tests tagged `minecraft-version`. A `--kind high-risk` run additionally includes `security`-tagged cases. A `--kind full` run selects all tests. A `feature` run (a minor release, 0.x.0) selects the release-gate cases plus `--features`, `--fixes` and `--extra` cases. A `patch` run (0.x.y) selects the **core gate** plus those cases: the gate tests with no `when` in the catalog (clean install, real Fabric and modded servers, backup/restore, interrupted-update recovery, Defender, the 24-hour run), which Claude runs alone, and only the gate tests of the areas the release changed. Select other tests by risk, not only by category. No test automatically passes based on a prior version.

A patch run must say which areas it changed: `--changes` with a comma-separated list, or `none`. The areas, and their gate tests (`"when"` in the catalog): `friends` (805, 806: a friend's install and joining from outside), `reach` (807, 808: router/UPnP and a tunnel), `phone` (809: phone over Tailscale), `files` (812–814: full disk, OneDrive, Unicode folders), `mod-sites` (816: Modrinth/CurseForge), `players` (817: connected players), `updates` (819: update rehearsal). Name an area for any change to its code or what it depends on; when unsure, name it.

`new-run` also asks `--ui-changes yes` or `no`: does the release change the control panel's pages? The screen-reader check (818, marked `"when": "ui-changes"` in the catalog) joins the gate only with `yes`; a `--kind full` run always has it. Answer `yes` for any change to what the pages show or how they're used, unless a new test in the same run already checks the changed pages with a screen reader (feature tests check what a page does; 818 checks that it still reads well with Narrator and works from the keyboard).

## Release safety

The tracker reports readiness only. It does **not** block `release.yml`, publish a new release, or merge anything automatically. The tests run on the **release candidate**: `release.yml` (stage candidate) publishes the release's files as a GitHub pre-release, not "latest", and only when every test passes does stage promote make those same files the release (see `AGENTS.md`, Releasing). The order:

1. The fix and feature tests (`--fixes`, `--features`, `--extra`) first, on the candidate. Any fail: file the issue at once, fix it, publish a new candidate of the same version (stage candidate, **replace** ticked: with the `release-tags` ruleset set to Disabled for that run, then Active again; while it's on, the run stops before changing anything), and test again on the new files. A result belongs to the build it was tested on: tests done on a replaced candidate are retested.
2. Only when they all pass and no issue blocks the release: the release-gate tests, once, on that same candidate. Don't start the gate (or its 24-hour run) on a candidate that has a failed test: it will be rebuilt.
3. Promote: the release is the exact file the tests ran on.

The release-gate tests run on Windows for every release: the whole gate for a minor release, the core gate and the changed areas' tests for a patch (818 only when the release changes the pages: see `--ui-changes` above). `summary` ends with a reminder for the version in `src/craft_conductor/__init__.py`: how many gate tests are left in its run(s), or that no run has been started yet. Linux and Docker get their own run only for a release that changes Linux or Docker code (see `AGENTS.md`).

To produce the **public** Pages data (without any notes, tester names, hardware, addresses or evidence):

```powershell
python tools/real_world_tests.py publish --output site/testing/data
```

The Pages workflow builds that data directly into the deployment artifact. Besides one run at a time, the dashboard's **Test run** list has **All Tests Completed**: every test with its latest result from any run (a run that lists a test without trying it doesn't hide an older result) and a **Latest validated in** column with the newest version it passed in, so what's never been tried stands out. The dashboard is read-only; Claude Code records and commits test results through the CLI. A native GitHub Project board is optional and is not required to use the tracker.

## Safe workflows

1. Run tests against an isolated Craft Conductor installation. Claude must never run a destructive real-world test without the owner identifying the disposable target and approving the action.
2. Ask for human participation for actions requiring physical devices, admin access, firewalls, routers, accounts or live game clients. Never fabricate Pass results.
3. Run the CLI and inspect `git diff`; commit test changes on a branch and submit them for review.
4. Avoid inserting private IPs, passwords, tokens, physical-machine usernames, personal paths or raw log files into the public repo.
5. Re-run fixed regressions. Closing an issue does not automatically mark any manual test as Pass.
