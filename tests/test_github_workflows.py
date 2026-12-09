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
    assert "if: github.ref != 'refs/heads/main'" in jobs(release)["test"], "the first job stops a run from another branch"
    assert re.search(r"concurrency:\n  group: release\n  cancel-in-progress: false", release), "one release at a time, none dropped"
    maintainers = (ROOT / "wiki" / "For-Maintainers.md").read_text(encoding="utf-8")
    assert "git push origin v" not in maintainers and "git push origin v" not in release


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
    assert "browser: [chromium, firefox, webkit]" in site["release-browsers"]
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
    title = re.search(r"^ +name: Craft Conductor \$\{\{ env.TAG \}\}(.*)$", flow("release.yml"), re.M).group(1)
    if policy == "stable":
        assert "(beta)" not in title, "release.yml still titles every release (beta)"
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
