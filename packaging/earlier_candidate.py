"""Before a release candidate is published (release.yml, stage candidate): this version's earlier one.

A published release is never replaced. An earlier candidate is, only when "replace" is ticked, and its
tag goes first (#496): the repository's release-tags ruleset keeps tags that start with v from being
deleted or moved, and with the candidate deleted first, a refused tag left the version with no release
and its tag still on the old commit. Deleting the tag first, a refusal changes nothing.

A tag already on another commit, with no release (one deleted by hand, say), would have had the new
files published under it, on the old commit: that's replaced only when asked too.

    TAG=v0.31.4 BUILT=<commit> REPLACE=true|false python packaging/earlier_candidate.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Callable

# The answer to `gh api ...`: its exit code, what it printed, and its errors.
Api = Callable[..., "tuple[int, str, str]"]

PAUSE = ("Nothing was changed: the earlier candidate is still there. The release-tags ruleset keeps tags that start "
         "with v from being deleted. To replace a candidate: Settings > Rules > Rulesets > release-tags > Enforcement "
         "status: Disabled, run this again with replace ticked (don't delete the tag yourself), then set it back to Active.")


def gh(*args: str) -> tuple[int, str, str]:
    r = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def find(tag: str, api: Api) -> tuple[dict | None, str | None]:
    """This version's release (a draft too: a release whose tag went is left as one) and the commit its tag is on."""
    code, out, err = api("--paginate", "repos/{owner}/{repo}/releases?per_page=100",
                         "--jq", ".[] | {tag_name, id, draft, prerelease}")
    if code != 0:
        raise RuntimeError(f"couldn't list the releases: {err.strip()}")
    release = next((r for r in map(json.loads, filter(None, out.splitlines())) if r["tag_name"] == tag), None)
    code, out, err = api(f"repos/{{owner}}/{{repo}}/commits/tags/{tag}", "--jq", ".sha")
    if code == 0:
        return release, out.strip() or None
    if "HTTP 404" in err or "HTTP 422" in err:  # (no such tag: "No commit found for SHA: tags/…")
        return release, None
    raise RuntimeError(f"couldn't look up the tag {tag}: {err.strip()}")


def main(tag: str, built: str, replace: bool, api: Api = gh, say=print) -> int:
    release, tagged = find(tag, api)
    if release and not release["draft"] and not release["prerelease"]:
        say(f"::error::{tag} is already released (not a pre-release): bump the version for a new build")
        return 1
    if release is None and tagged in (None, built):
        say(f"No release {tag} yet.")  # (or its tag already on this very commit: the run again)
        return 0
    if not replace:
        if release:
            say(f'::error::{tag} already has a candidate: tick "replace" to publish a new one in its place')
        else:
            say(f'::error::the tag {tag} is already on another commit ({tagged}), with no release: tick "replace" '
                "to publish this commit's files in its place")
        return 1
    if tagged is not None:  # the tag first: refused, nothing has changed
        code, _, err = api("-X", "DELETE", f"repos/{{owner}}/{{repo}}/git/refs/tags/{tag}")
        if code != 0:
            say(err.strip())
            say(f"::error title=The tag {tag} can't be deleted::{PAUSE}")
            return 1
    if release:
        code, _, err = api("-X", "DELETE", f"repos/{{owner}}/{{repo}}/releases/{release['id']}")
        if code != 0:
            say(err.strip())
            say(f"::error::the tag {tag} was deleted, but not its earlier candidate: run this again (replace ticked)")
            return 1
    say(f"Deleted the earlier candidate {tag}" + (f" and its tag (on {tagged})." if tagged else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main(os.environ["TAG"], os.environ["BUILT"], os.environ.get("REPLACE") == "true"))
