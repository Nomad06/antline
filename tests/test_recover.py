import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

# tests/ is not a package, so the helper next to this file is imported
# by path. It must be imported before PPL_HOME is chosen below.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome

os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")

from ppl import escape_git, gitfacts, recover, run
from ppl import paths, store
from ppl.errors import PplError


def make_repo():
    repo = tmphome.mkdtemp(prefix="pplrepo-")
    subprocess.run(["git", "init", "-q", "-b", "master", repo], check=True)
    Path(repo, "a.txt").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "-C", repo, "add", "a.txt"], check=True)
    subprocess.run(["git", "-C", repo, "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "-m", "base"], check=True)
    return repo


class TestGitFacts(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()

    def test_head_sha_is_forty_hex_chars(self):
        sha = gitfacts.head_sha(self.repo)
        self.assertEqual(len(sha), 40)

    def test_branch_is_master(self):
        self.assertEqual(gitfacts.branch(self.repo), "master")

    def test_changed_paths_lists_the_modified_file(self):
        base = gitfacts.head_sha(self.repo)
        Path(self.repo, "b.txt").write_text("two\n", encoding="utf-8")
        subprocess.run(["git", "-C", self.repo, "add", "b.txt"], check=True)
        subprocess.run(["git", "-C", self.repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", "second"], check=True)
        head = gitfacts.head_sha(self.repo)
        self.assertEqual(gitfacts.changed_paths(self.repo, base, head), ["b.txt"])

    def test_is_repo_false_for_plain_directory(self):
        self.assertFalse(gitfacts.is_repo(tmphome.mkdtemp()))

    def test_changed_paths_rejects_a_falsy_base(self):
        # E1, cycle 2 wave E: a missing base/head is a bad input document
        # (e.g. an unrecorded base_sha), not a broken external system - the
        # same reasoning is_ancestor already gives for its own two-revisions
        # check. SCHEMA_INVALID, not EXTERNAL_BLOCKED.
        head = gitfacts.head_sha(self.repo)
        with self.assertRaises(PplError) as ctx:
            gitfacts.changed_paths(self.repo, "", head)
        self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")

    def test_changed_paths_rejects_a_falsy_head(self):
        base = gitfacts.head_sha(self.repo)
        with self.assertRaises(PplError) as ctx:
            gitfacts.changed_paths(self.repo, base, None)
        self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")


class TestChangedPathsReadsGitItself(unittest.TestCase):
    """The done gate's boundary check is only as good as this list: a path missing from it, or
    spelled another way, is a path the gate never judges. So the revisions are commit ids, and
    nothing the repository holds (its config, .gitmodules, a replace ref) changes the answer."""

    def setUp(self):
        self.repo = make_repo()
        self.base = gitfacts.head_sha(self.repo)

    def git(self, *args, stdin=None):
        return subprocess.run(["git", "-C", self.repo, "-c", "user.email=t@t", "-c", "user.name=t",
                               *args], capture_output=True, check=True, input=stdin).stdout

    def write(self, name, text):
        path = Path(self.repo, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit_all(self, message="work"):
        self.git("add", "--all")
        self.git("commit", "-q", "-m", message)
        return gitfacts.head_sha(self.repo)

    def test_a_revision_that_is_a_name_is_refused(self):
        # rule: R-DONE-DIFF-BOUNDARY
        # HEAD, @ and the run's own branch name the run's last commit, so the diff from one of
        # them to the head is always empty.
        self.write("forbidden.txt", "x\n")
        head = self.commit_all()
        for name in ("HEAD", "@", "master", "refs/heads/master", "HEAD~0", "--cached", "-p"):
            with self.subTest(name=name):
                with self.assertRaises(PplError) as ctx:
                    gitfacts.changed_paths(self.repo, name, head)
                self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")
                self.assertIn("commit id", ctx.exception.message)
        with self.assertRaises(PplError):
            gitfacts.changed_paths(self.repo, self.base, "HEAD")

    def test_a_branch_named_like_a_short_id_is_refused(self):
        # rule: R-DONE-DIFF-BOUNDARY
        # git reads a short hexadecimal word as a branch before it reads it as an id
        self.write("forbidden.txt", "x\n")
        head = self.commit_all()
        self.git("branch", self.base[:7])
        with self.assertRaises(PplError) as ctx:
            gitfacts.changed_paths(self.repo, self.base[:7], head)
        self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")

    def test_a_short_id_still_names_its_commit(self):
        self.write("b.txt", "two\n")
        head = self.commit_all()
        self.assertEqual(gitfacts.changed_paths(self.repo, self.base[:12], head), ["b.txt"])

    def test_a_rename_lists_the_path_it_left(self):
        for value in ("true", "copies"):
            with self.subTest(renames=value):
                self.setUp()
                self.git("config", "diff.renames", value)
                Path(self.repo, "ok").mkdir()
                self.git("mv", "a.txt", "ok/a.txt")
                head = self.commit_all()
                self.assertEqual(gitfacts.changed_paths(self.repo, self.base, head),
                                 ["a.txt", "ok/a.txt"])

    def test_a_path_is_named_as_it_is_not_as_git_quotes_it(self):
        names = ["infra/pr\u00f6d.tf", "infra/a\"b.tf", "infra/a\\b.tf", "infra/tab\there.tf",
                 "infra/line\nbreak.tf", " leading and trailing "]
        self.git("config", "core.quotePath", "true")
        for name in names:
            self.write(name, "x\n")
        # macOS may store a name decomposed, so what git was given is what is compared
        self.git("add", "--all")
        staged = self.git("ls-files", "-z", "--cached").decode("utf-8").split("\0")
        head = self.commit_all()
        self.assertEqual(sorted(gitfacts.changed_paths(self.repo, self.base, head)),
                         sorted(name for name in staged if name and name != "a.txt"))

    def test_a_name_that_is_not_utf8_is_listed_not_a_crash(self):
        blob = self.git("hash-object", "-w", "--stdin", stdin=b"x\n").strip()
        self.git("update-index", "--add", "-z", "--index-info",
                 stdin=b"100644 " + blob + b"\tinfra/pr\xf6d.tf\0")
        self.git("commit", "-q", "-m", "odd name")
        head = gitfacts.head_sha(self.repo)
        changed = gitfacts.changed_paths(self.repo, self.base, head)
        self.assertEqual(len(changed), 1)
        self.assertTrue(changed[0].startswith("infra/pr"), changed)

    def test_no_setting_of_the_repository_hides_a_path(self):
        self.write("sub/inside.txt", "x\n")
        self.write("outside.txt", "x\n")
        self.write(".gitmodules", "[submodule \"vendor\"]\n\tpath = vendor\n\turl = ./vendor\n"
                                  "\tignore = all\n")
        self.git("add", "--all")
        self.git("update-index", "--add", "--cacheinfo", "160000,%s,vendor" % self.base)
        self.git("commit", "-q", "-m", "work")
        head = gitfacts.head_sha(self.repo)
        for key, value in (("diff.ignoreSubmodules", "all"), ("submodule.vendor.ignore", "all"),
                           ("diff.relative", "true"), ("diff.renames", "copies"),
                           ("diff.external", "false")):
            self.git("config", key, value)
        expected = [".gitmodules", "outside.txt", "sub/inside.txt", "vendor"]
        self.assertEqual(gitfacts.changed_paths(self.repo, self.base, head), expected)
        self.assertEqual(gitfacts.changed_paths(Path(self.repo, "sub"), self.base, head), expected)

    def test_a_replace_ref_does_not_change_what_a_commit_holds(self):
        self.write("ok.txt", "x\n")
        clean = self.commit_all()
        self.write("forbidden.txt", "x\n")
        head = self.commit_all()
        self.git("replace", head, clean)
        self.assertEqual(gitfacts.changed_paths(self.repo, self.base, head),
                         ["forbidden.txt", "ok.txt"])

    def test_every_git_call_carries_the_words_ppl_lane_uses(self):
        # one place builds the command, so no call can lack them
        seen = []
        real = subprocess.run

        def spy(argv, *args, **kwargs):
            seen.append((argv, kwargs.get("env") or {}))
            return real(argv, *args, **kwargs)

        self.write("b.txt", "two\n")
        head = self.commit_all()
        patch = Path(tmphome.mkdtemp(prefix="pplpatch-")) / "p.diff"
        patch.write_text("--- a/a.txt\n+++ b/a.txt\n@@ -1 +1 @@\n-one\n+uno\n", encoding="utf-8")
        with mock.patch.object(subprocess, "run", spy):
            gitfacts.is_repo(self.repo)
            gitfacts.branch(self.repo)
            gitfacts.changed_paths(self.repo, self.base, head)
            gitfacts.is_ancestor(self.repo, self.base, head)
            gitfacts.added_lines(self.repo, self.base)
            gitfacts.apply_patch(self.repo, patch)
        self.assertGreaterEqual(len(seen), 8)
        pins = escape_git.OPERATOR_PINNED_CONFIG
        for argv, env in seen:
            with self.subTest(argv=argv):
                self.assertEqual(argv[1:1 + len(pins)], pins)
                self.assertEqual(env.get("GIT_NO_REPLACE_OBJECTS"), "1")


class TestRecover(unittest.TestCase):
    def setUp(self):
        self.repo = make_repo()

    def test_reconcile_detects_head_moved_since_the_checkpoint(self):
        run.init("DEMO-500", "u", self.repo)
        state = run.load("DEMO-500")
        state["candidate_sha"] = "0" * 40
        state["status"] = "in_progress"
        run.save(state)
        result = recover.reconcile("DEMO-500")
        self.assertTrue(any("head moved" in a for a in result["actions"]))

    def test_reconcile_blocks_when_repo_is_missing(self):
        run.init("DEMO-501", "u", "/tmp/definitely-not-a-repo-xyz")
        result = recover.reconcile("DEMO-501")
        self.assertTrue(result["blocked"])

    def test_reconcile_bumps_the_generation_even_when_blocked(self):
        # rule: R-LEASE-STALE-WRITE
        # ppl review answered never touches the repo, so a stale attempt could
        # still write through a blocked recovery if the bump waited on facts
        # this path cannot gather. Pinned separately from the "safe to
        # continue" path so a regression that moves the bump below the
        # early return is caught here, not just observed by hand.
        run.init("DEMO-506", "u", "/tmp/definitely-not-a-repo-xyz")
        result = recover.reconcile("DEMO-506")
        self.assertTrue(result["blocked"])
        self.assertEqual(result["facts"]["lease_generation"], 2)
        self.assertEqual(run.load("DEMO-506")["lease_generation"], 2)

    def test_reconcile_reports_a_parked_run_and_its_resume_stage(self):
        run.init("DEMO-502", "u", self.repo)
        run.stage_enter("DEMO-502", "baseline")
        run.park("DEMO-502", "EXTERNAL_BLOCKED", "retry when gitlab responds", [])
        result = recover.reconcile("DEMO-502")
        self.assertTrue(any("parked" in a for a in result["actions"]))
        self.assertTrue(any("baseline" in a for a in result["actions"]))

    def test_reconcile_records_facts_it_read(self):
        run.init("DEMO-503", "u", self.repo)
        result = recover.reconcile("DEMO-503")
        self.assertEqual(result["facts"]["branch"], "master")

    def test_reconcile_bumps_the_lease_generation(self):
        # rule: R-LEASE-STALE-WRITE
        run.init("DEMO-505", "u", self.repo)
        result = recover.reconcile("DEMO-505")
        self.assertEqual(result["facts"]["lease_generation"], 2)
        self.assertEqual(run.load("DEMO-505")["lease_generation"], 2)
        self.assertTrue(any("generation is now 2" in a for a in result["actions"]))
        with self.assertRaises(PplError) as ctx:
            run.check_generation("DEMO-505", 1)
        self.assertEqual(ctx.exception.code, "ILLEGAL_TRANSITION")

    def test_reconcile_reports_an_unusable_control_file_and_does_not_silently_pass(self):
        # A malformed control.json (missing requested_at) makes control.read
        # return an invalid marker with command=None, not a HALTING command.
        # Naive `command["command"] in control.HALTING` would be False here
        # and silently report nothing wrong. reconcile must surface it instead.
        run.init("DEMO-504", "u", self.repo)
        store.write_json(paths.run_dir("DEMO-504") / "control.json", {"command": "pause"})
        result = recover.reconcile("DEMO-504")
        self.assertTrue(any("control file is unusable" in a for a in result["actions"]))
        self.assertFalse(result["blocked"])


class TestIsAncestor(unittest.TestCase):
    def commit(self, repo, name):
        Path(repo, name).write_text(name, encoding="utf-8")
        subprocess.run(["git", "-C", repo, "add", name], check=True)
        subprocess.run(["git", "-C", repo, "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "-m", name], check=True)
        return gitfacts.head_sha(repo)

    def test_an_earlier_commit_is_an_ancestor_of_head(self):
        repo = make_repo()
        base = gitfacts.head_sha(repo)
        head = self.commit(repo, "b.txt")
        self.assertTrue(gitfacts.is_ancestor(repo, base, head))

    def test_a_commit_is_its_own_ancestor(self):
        repo = make_repo()
        head = gitfacts.head_sha(repo)
        self.assertTrue(gitfacts.is_ancestor(repo, head, head))

    def test_a_commit_head_does_not_descend_from_is_not_an_ancestor(self):
        repo = make_repo()
        ahead = self.commit(repo, "b.txt")
        subprocess.run(["git", "-C", repo, "reset", "--hard", "-q", "HEAD~1"], check=True)
        self.assertFalse(gitfacts.is_ancestor(repo, ahead, gitfacts.head_sha(repo)))

    def test_an_unknown_revision_is_a_schema_error_not_an_external_block(self):
        repo = make_repo()
        with self.assertRaises(PplError) as ctx:
            gitfacts.is_ancestor(repo, "abc123", gitfacts.head_sha(repo))
        self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")

    def test_a_revision_that_is_a_name_is_refused(self):
        # rule: R-BASELINE-ANCESTOR
        # every commit is its own ancestor, so HEAD would always pass
        repo = make_repo()
        for name in ("HEAD", "@", "master", "--all"):
            with self.subTest(name=name):
                with self.assertRaises(PplError) as ctx:
                    gitfacts.is_ancestor(repo, name, gitfacts.head_sha(repo))
                self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")
                self.assertIn("commit id", ctx.exception.message)

    def test_a_missing_revision_is_refused(self):
        repo = make_repo()
        with self.assertRaises(PplError) as ctx:
            gitfacts.is_ancestor(repo, None, gitfacts.head_sha(repo))
        self.assertEqual(ctx.exception.code, "SCHEMA_INVALID")


if __name__ == "__main__":
    unittest.main()
