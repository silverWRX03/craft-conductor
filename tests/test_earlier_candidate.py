"""release.yml's step before a candidate is published (packaging/earlier_candidate.py), against a stand-in for
GitHub's API (#496: replacing a candidate deleted it, then the release-tags ruleset refused its tag, and the
version was left with no release and its tag on the old commit)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import earlier_candidate  # noqa: E402

TAG, OLD, NEW = "v0.31.4", "a" * 40, "b" * 40


class GitHub:
    """Releases and tags as GitHub keeps them; `kept` stands for the ruleset that refuses deleting tags."""

    def __init__(self, release=None, tag_on=None, kept=False):
        self.releases = [] if release is None else [{"tag_name": TAG, "id": 7, "draft": False, "prerelease": True, **release}]
        self.tag_on, self.kept, self.calls = tag_on, kept, []

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ("--paginate", "repos/{owner}/{repo}/releases?per_page=100"):
            return 0, "".join(json.dumps(r) + "\n" for r in self.releases), ""
        if args[0] == f"repos/{{owner}}/{{repo}}/commits/tags/{TAG}":
            if self.tag_on is None:
                return 1, "", f"gh: No commit found for SHA: tags/{TAG} (HTTP 422)"
            return 0, self.tag_on + "\n", ""
        if args == ("-X", "DELETE", f"repos/{{owner}}/{{repo}}/git/refs/tags/{TAG}"):
            if self.kept:
                return 1, "", "gh: Repository rule violations found\n\nCannot delete this tag (HTTP 422)"
            self.tag_on = None
            return 0, "", ""
        if args == ("-X", "DELETE", "repos/{owner}/{repo}/releases/7"):
            self.releases = []
            return 0, "", ""
        raise AssertionError(f"unexpected call {args}")


def run(github, replace, built=NEW):
    said = []
    return earlier_candidate.main(TAG, built, replace, api=github, say=said.append), "\n".join(said)


def test_a_first_candidate_goes_ahead():
    assert run(GitHub(), replace=False)[0] == 0
    assert run(GitHub(tag_on=NEW), replace=False)[0] == 0  # (its tag already on this commit: the run again)


def test_a_published_release_is_never_replaced():
    code, said = run(GitHub({"prerelease": False}, tag_on=OLD), replace=True)
    assert code == 1 and "already released" in said


def test_a_candidate_is_replaced_only_when_asked():
    github = GitHub({}, tag_on=OLD)
    code, said = run(github, replace=False)
    assert code == 1 and 'tick "replace"' in said and github.releases and github.tag_on == OLD


def test_replacing_deletes_the_tag_first_then_the_candidate():
    github = GitHub({}, tag_on=OLD)
    assert run(github, replace=True)[0] == 0
    deletes = [c[2] for c in github.calls if c[:2] == ("-X", "DELETE")]
    assert deletes == [f"repos/{{owner}}/{{repo}}/git/refs/tags/{TAG}", "repos/{owner}/{repo}/releases/7"]
    assert not github.releases and github.tag_on is None


def test_a_tag_the_ruleset_keeps_changes_nothing():
    """#496: the candidate was gone and the tag still there. Now the run stops before anything is deleted."""
    github = GitHub({}, tag_on=OLD, kept=True)
    code, said = run(github, replace=True)
    assert code == 1 and github.releases and github.tag_on == OLD
    assert "Nothing was changed" in said and "release-tags" in said and "Disabled" in said


def test_a_tag_left_on_another_commit_isnt_published_under():
    """No release, but its tag on another commit (the release deleted by hand): the new files would have gone out
    under the old commit's tag."""
    github = GitHub(tag_on=OLD)
    code, said = run(github, replace=False)
    assert code == 1 and "already on another commit" in said and github.tag_on == OLD
    assert run(github, replace=True)[0] == 0 and github.tag_on is None


def test_a_tag_deleted_by_hand_first_still_works():
    """(#496's note: with the ruleset paused, the tag deleted by hand made the old step fail half-way)"""
    github = GitHub({"draft": True})  # (a release whose tag was deleted is left as a draft)
    assert run(github, replace=True)[0] == 0 and not github.releases


def test_an_api_that_doesnt_answer_stops_the_run():
    """(not taken for "no release" or "no tag": the files could go out under an old tag)"""
    def down(*args):
        return 1, "", "gh: Bad Gateway (HTTP 502)"
    with pytest.raises(RuntimeError):
        earlier_candidate.main(TAG, NEW, True, api=down, say=lambda _: None)
    github = GitHub(tag_on=OLD)

    def tag_lookup_down(*args):
        return down() if "commits" in args[0] else github(*args)
    with pytest.raises(RuntimeError):
        earlier_candidate.main(TAG, NEW, False, api=tag_lookup_down, say=lambda _: None)
