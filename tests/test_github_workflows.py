"""The GitHub workflows keep the rules the GitHub setup audit agreed on (December 2026).

Read as text, like tests/test_website.py does: no YAML library is needed to run the tests.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLOWS = ROOT / ".github" / "workflows"


def flow(name: str) -> str:
    return (FLOWS / name).read_text(encoding="utf-8")


def jobs(text: str) -> dict:
    """Each job's name and its lines, from the top-level jobs: block."""
    body = text[text.index("\njobs:\n") + 7:]
    found, name = {}, None
    for line in body.splitlines():
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*(#.*)?$", line)
        if m:
            name = m.group(1)
            found[name] = []
        elif name and (line.startswith("    ") or not line.strip()):
            found[name].append(line)
        elif line.strip() and not line.startswith(" "):
            break
    return {k: "\n".join(v) for k, v in found.items()}


def trigger(text: str) -> str:
    return text[text.index("\non:\n"):text.index("\njobs:\n")]


def test_every_job_has_a_time_limit():
    """GitHub's default is 6 hours: a stuck job must not hold a runner (and a release) that long."""
    missing = []
    for path in sorted(FLOWS.glob("*.yml")):
        for name, body in jobs(path.read_text(encoding="utf-8")).items():
            if re.search(r"^    uses: ", body, re.M):
                continue  # (a call to another workflow: its own jobs have the limits)
            if "timeout-minutes:" not in body:
                missing.append(f"{path.name}: {name}")
    assert not missing, missing


def test_runs_on_main_are_never_cancelled_by_the_next_push():
    """Two merges close together must both be tested to the end (a cancelled run showed main as failed)."""
    for path in sorted(FLOWS.glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        if "push:" in trigger(text) and "cancel-in-progress:" in text:
            setting = re.search(r"cancel-in-progress: *(.+)", text).group(1)
            assert setting.startswith(("false", "${{ github.event_name == 'pull_request' }}")), (path.name, setting)


def test_a_release_runs_only_from_main():
    release = flow("release.yml")
    on = trigger(release)
    assert "workflow_dispatch:" in on and "push:" not in on and "tags:" not in on, "a pushed tag doesn't start a release"
    for first in ("test", "promote"):  # the first job of each stage stops a run from another branch
        assert "if: github.ref != 'refs/heads/main'" in jobs(release)[first], first
    assert re.search(r"concurrency:\n  group: release\n  cancel-in-progress: false", release), "one release at a time, none dropped"
    maintainers = (ROOT / "wiki" / "For-Maintainers.md").read_text(encoding="utf-8")
    assert "git push origin v" not in maintainers and "git push origin v" not in release


def test_a_release_is_its_tested_candidate():
    """A stable version goes out as a pre-release candidate; promote publishes those same files."""
    release = flow("release.yml")
    job = jobs(release)
    assert "options: [candidate, promote]" in release and "default: candidate" in release
    assert "if: inputs.stage == 'candidate'" in job["test"], "promote builds nothing"
    assert "prerelease: true" in job["publish"] and "make_latest: false" in job["publish"]
    # (an earlier candidate: replaced only when asked, its tag first, never a published release: #496 and
    # test_earlier_candidate.py)
    assert "run: python packaging/earlier_candidate.py" in job["publish"]
    assert "REPLACE: ${{ inputs.replace }}" in job["publish"] and "BUILT: ${{ github.sha }}" in job["publish"]
    step = job["publish"].index("earlier_candidate.py")
    assert step < job["publish"].index("softprops/action-gh-release"), "before anything is published"
    assert "if: inputs.stage == 'promote'" in job["promote"]
    assert "--prerelease=false --latest" in job["promote"] and "checkout" not in job["promote"]
    # gh release view has no isLatest field (asking for it failed the 0.31.3 promotion after the release
    # was made): the latest comes from the API, and a promotion run again goes on with the website and image.
    assert "isLatest" not in job["promote"] and "releases/latest" in job["promote"]
    assert "already the latest release: going on" in job["promote"]
    assert "needs: promote" in job["docker-promote"] and "imagetools create" in job["docker-promote"], "the tested image, not a rebuild"
    assert "image:latest" not in job["docker"], "only promote moves :latest"
    assert "needs.publish.outputs.candidate == 'false'" in job["invite-page"], "the website waits for the promotion"


def test_no_workflow_value_is_pasted_into_release_shell_code():
    """release.yml holds the signing and registry credentials: its run: steps read values from env:."""
    for name, body in jobs(flow("release.yml")).items():
        for block in re.findall(r"run: \|\n((?:          .*\n?)+)", body):
            assert "${{ github." not in block, name


def test_the_docker_check_waits_for_an_answer():
    docker = jobs(flow("test.yml"))["docker"]
    assert 'ready=1; break' in docker and '[ "$ready" = 1 ] ||' in docker, "no answer in 30 seconds fails the job"


def test_the_browser_job_leaves_something_to_look_at():
    browser = jobs(flow("test.yml"))["browser"]
    assert "faulthandler_timeout=" in browser and "--junitxml=browser-results/" in browser
    assert "if: failure() || cancelled()" in browser and "path: browser-results/" in browser
    # ...with a screenshot and the text of the pages of a test that failed (ui_on_failure.cjs, #451)
    assert "CRAFT_UI_FAILURES: browser-results/" in browser
    assert "NODE_OPTIONS: --require ${{ github.workspace }}/tests/ui_on_failure.cjs" in browser
    assert (ROOT / "tests" / "ui_on_failure.cjs").is_file()


def test_the_website_tries_the_release_in_three_browsers_side_by_side():
    site = jobs(flow("website-build.yml"))
    assert "browser: ${{ fromJSON(inputs.browsers) }}" in site["release-browsers"]
    assert "default: '[\"chromium\"]'" in flow("website-build.yml"), "Chromium alone unless asked"
    browsers = re.search(r"browsers: (.+)", jobs(flow("pages.yml"))["build"]).group(1)
    assert "github.event_name == 'push'" in browsers and '["chromium", "firefox", "webkit"]' in browsers, "a release tries all three"
    assert "needs:" not in site["release-browsers"], "beside the build, not after it"
    assert "CRAFT_UI_BROWSERS: chromium\n" in site["build"]
    assert "needs: [build, release-browsers]" in site["summary"] and "exit 1" in site["summary"]


def test_one_playwright_version_everywhere():
    pins = {m for path in FLOWS.glob("*.yml") for m in re.findall(r"playwright@([0-9.]+)", path.read_text(encoding="utf-8"))}
    assert len(pins) == 1, pins


def test_one_uv_range_for_the_builds_and_their_audit():
    build = (ROOT / "packaging" / "build_linux.sh").read_text(encoding="utf-8")
    pinned = re.search(r'pip install [^\n]*"(uv[^"]+)"', build)
    assert pinned, "build_linux.sh pins uv to a range"
    assert f'"{pinned.group(1)}"' in flow("pip-audit.yml")


def test_the_beta_title_ends_with_the_beta():
    """On the day the website's policy turns to stable, the releases stop calling themselves beta too."""
    policy = json.loads((ROOT / ".github" / "demo-release-policy.json").read_text(encoding="utf-8"))["channel"]
    # The titles: a beta's, and a stable release's when its candidate is promoted.
    titles = re.findall(r"Craft Conductor \$TAG( \([^)\"]*\))?", flow("release.yml"))
    assert len(titles) >= 2, titles
    if policy == "stable":
        assert " (beta)" not in titles, "release.yml still titles every release (beta)"
    else:
        assert policy == "beta-and-stable", policy


def test_the_wiki_publish_keeps_the_pictures_it_makes():
    wiki = flow("wiki.yml")
    removed = re.findall(r"wiki-repo/images/([\w.-]+\.png)", wiki)
    made = (ROOT / "packaging" / "wiki.py").read_text(encoding="utf-8")
    assert removed and not [name for name in removed if f'"{name}"' in made], "a picture is removed and then copied back"


def test_python_minor_versions_wait_for_the_tests():
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    docker = dependabot[dependabot.index("package-ecosystem: docker"):]
    assert "dependency-name: python" in docker and "version-update:semver-minor" in docker
    image = re.search(r"^FROM python:(\d+\.\d+)", (ROOT / "Dockerfile").read_text(encoding="utf-8"), re.M).group(1)
    assert f'"{image}"' in jobs(flow("test.yml"))["pytest"], f"the image's Python {image} is in the test matrix"


def test_release_notes_leave_out_dependabot():
    notes = (ROOT / ".github" / "release.yml").read_text(encoding="utf-8")
    assert "exclude:" in notes and "dependabot" in notes


def test_a_pull_request_runs_the_lean_set_and_main_runs_everything():
    """GitHub's free minutes: a pull request runs what most often breaks, a merge to main runs the rest."""
    test = flow("test.yml")
    assert "workflow_dispatch:" in trigger(test), "the whole set can be run on a branch by hand"
    pytest, package = jobs(test)["pytest"], jobs(test)["package"]
    lean, full = re.search(r"python: \$\{\{ fromJSON\(github.event_name == 'pull_request' && '(.+?)' \|\| '(.+?)'\) \}\}", pytest).groups()
    assert json.loads(lean) == ["3.12"], "pytest (ubuntu-latest, 3.12) is a required check of the main ruleset"
    assert {"3.11", "3.12", "3.13"} <= set(json.loads(full))
    lean, full = re.search(r"include: \$\{\{ fromJSON\(github.event_name == 'pull_request' && '(.+?)' \|\| '(.+?)'\) \}\}", pytest).groups()
    assert [e["os"] for e in json.loads(lean)] == ["windows-latest"]
    assert {e["os"] for e in json.loads(full)} == {"windows-latest", "macos-latest"}
    lean, full = re.search(r"os: \$\{\{ fromJSON\(github.event_name == 'pull_request' && '(.+?)' \|\| '(.+?)'\) \}\}", package).groups()
    assert json.loads(lean) == ["windows-latest"] and len(json.loads(full)) == 4
    for job in ("browser", "docker"):
        assert "if:" not in jobs(test)[job].split("steps:")[0], f"{job} runs on every pull request"


def test_the_builds_use_a_python_whose_openssl_has_post_quantum_key_exchange():
    """OpenSSL 3.5 (Python 3.14.8 and later) brings X25519MLKEM768 to the executable's HTTPS (#416)."""
    for name, job in (("release.yml", "build"), ("test.yml", "package")):
        body = jobs(flow(name))[job]
        assert 'python-version: "3.14"' in body and "python packaging/check_openssl.py" in body, (name, job)
    linux = (ROOT / "packaging" / "build_linux.sh").read_text(encoding="utf-8")
    assert 'PYTHON_VERSION="${PYTHON_VERSION:-3.14}"' in linux and "bin/python packaging/check_openssl.py" in linux


def test_the_openssl_check_stops_an_old_openssl(monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_openssl", ROOT / "packaging" / "check_openssl.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    monkeypatch.setattr(check.ssl, "OPENSSL_VERSION_INFO", (3, 0, 15, 0, 15))
    assert check.main() == 1 and "::error::" in capsys.readouterr().out
    monkeypatch.setattr(check.ssl, "OPENSSL_VERSION_INFO", (3, 5, 4, 0, 15))
    assert check.main() == 0


def test_end_to_end_servers_skip_page_only_changes_and_macos_waits_for_the_weekly_run():
    e2e = flow("e2e.yml")
    assert '- "src/craft_conductor/webui/**"' in trigger(e2e), "the page's words and look don't change what servers do"
    every = jobs(e2e)
    assert "macos" not in every["e2e"]
    assert "if: github.event_name != 'pull_request'" in every["e2e-macos"] and "os: macos-latest" in every["e2e-macos"]
    assert "schedule:" in trigger(e2e), "the weekly run keeps macOS tried"


def test_expressions_in_plain_values_hold_no_colon_space():
    """YAML ends a plain value at ": ", so `key: ${{ fromJSON('{"os": "x"}') }}` doesn't load: GitHub
    then rejects the whole workflow and none of its jobs run (#464's first push)."""
    bad = []
    for path in sorted(FLOWS.glob("*.yml")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = re.match(r"^\s*(?:- )?[\w-]+: (\$\{\{.*)$", line)
            if m and ": " in m.group(1):
                bad.append(f"{path.name}:{n}")
    assert not bad, bad
