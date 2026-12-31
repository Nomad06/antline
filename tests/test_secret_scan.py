import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

# tests/ is not a package, so the helper next to this file is imported
# by path. It must be imported before PPL_HOME is chosen below.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome

os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")

import fixtures
from ppl import cli, run, secret_scan
from ppl.errors import PplError

# Built from pieces, so no scanner takes this file for a leak.
TOKEN = "ghp_" + "a1B2c3D4e5F6" * 3
KEY = "-----BEGIN RSA " + "PRIVATE KEY-----"


class SecretScanCase(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tmphome.mkdtemp(prefix="pplscan-"))
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "commit.gpgsign", "false")
        self.base = self.commit({"a.txt": "one\npassword = old\n", "b.txt": "b\n"}, "base")

    def git(self, *args, **options):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              capture_output=True, **options).stdout.decode().strip()

    def commit(self, files, message="work"):
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                path.unlink()
            else:
                path.write_bytes(content if isinstance(content, bytes) else content.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-F", "-", input=message.encode())
        return self.git("rev-parse", "HEAD")

    def scan(self):
        return secret_scan.scan(str(self.repo), self.base, self.git("rev-parse", "HEAD"))[1]


class TestScan(SecretScanCase):
    def test_a_change_with_no_secret_is_clean(self):
        self.commit({"a.txt": "one\npassword = old\ntwo\n", "src/New.java": "class New {}\n"})
        self.assertEqual(self.scan(), [])

    def test_a_key_format_is_found_in_every_commit_and_place(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        for what, files, message in (
                ("a text file", {"x.txt": "a\nkey %s\n" % TOKEN}, "work"),
                ("a private key", {"id": KEY + "\nabc\n"}, "work"),
                ("a binary file", {"x.bin": b"\x00\x01" + TOKEN.encode() + b"\x00\xff"}, "work"),
                ("a UTF-16 file", {"x.txt": TOKEN.encode("utf-16")}, "work"),
                ("a file git shows no diff of",
                 {".gitattributes": "*.dat -diff\n", "x.dat": TOKEN}, "work"),
                ("a commit message", {"x.txt": "x\n"}, "work\n\nused %s here\n" % TOKEN),
                ("a file name", {"docs/%s.md" % TOKEN: "x\n"}, "work")):
            with self.subTest(what=what):
                self.git("reset", "-q", "--hard", self.base)
                holder = self.commit(files, message)
                # a later commit that takes it out again still pushes it
                self.commit({name: None for name in files})
                problems = self.scan()
                self.assertTrue(problems, "nothing found in %s" % what)
                self.assertIn(holder[:12], problems[0])
                # the log a gate keeps, and an agent reads, never holds the value
                self.assertNotIn(TOKEN, "\n".join(problems).replace("docs/%s.md" % TOKEN, ""))

    def test_a_secret_only_a_merge_brings_is_found(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        self.git("checkout", "-q", "-b", "side")
        self.commit({"b.txt": "side\n"})
        self.git("checkout", "-q", "main")
        self.commit({"a.txt": "one\n"})
        self.git("merge", "-q", "--no-commit", "side")
        merge = self.commit({"c.txt": "%s\n" % TOKEN}, "merge side")
        self.assertEqual(len(self.git("rev-parse", merge + "^@").split()), 2)
        problems = self.scan()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(merge[:12], problems[0])
        self.assertIn("c.txt:1", problems[0])

    def test_a_word_is_found_on_a_line_the_whole_change_adds(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        for line in ("db.Password: hunter2", "SECRET=x", "String token = read();"):
            with self.subTest(line=line):
                self.git("reset", "-q", "--hard", self.base)
                self.commit({"c.txt": "ok\n%s\n" % line})
                problems = self.scan()
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("c.txt:2", problems[0])

    def test_a_word_the_change_does_not_publish_is_no_finding(self):
        # a line the base had, one the change removes, and one a later commit took out again
        self.commit({"a.txt": "ONE\npassword = old\n"})
        self.commit({"c.txt": "token = 1\n"})
        self.commit({"c.txt": "key = 1\n", "a.txt": "ONE\n"})
        self.assertEqual(self.scan(), [])

    def test_a_scan_git_cannot_answer_is_refused(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        head = self.commit({"c.txt": "fine\n"})
        for base, sha in ((None, head), ("main", head), ("0" * 40, head), (self.base, "HEAD"),
                          (self.base, "f" * 40)):
            with self.subTest(base=base, sha=sha), self.assertRaises(PplError):
                secret_scan.scan(str(self.repo), base, sha)
        blob = self.git("rev-parse", "HEAD:c.txt")
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        # git 2.56 reads a blob it misses from the worktree's file while the index matches it
        (self.repo / "c.txt").unlink()
        with self.assertRaises(PplError) as caught:
            secret_scan.scan(str(self.repo), self.base, head)
        self.assertEqual(caught.exception.code, "EXTERNAL_BLOCKED")


class TestCommand(SecretScanCase):
    TASK = "SCAN-1"

    def setUp(self):
        super().setUp()
        os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")
        run.init(self.TASK, "u", str(self.repo))
        state = run.load(self.TASK)
        state["base_sha"] = self.base
        run.save(state)

    def call(self, sha):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["secret-scan", "--task", self.TASK, "--sha", sha])
        return code, out.getvalue(), err.getvalue()

    def test_the_exit_code_is_the_gate(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        clean = self.commit({"c.txt": "fine\n"})
        code, out, _ = self.call(clean)
        self.assertEqual(code, 0)
        self.assertIn("1 commit", out)
        found = self.commit({"c.txt": "fine\n%s\n" % TOKEN})
        code, out, _ = self.call(found)
        self.assertEqual(code, 1)
        self.assertIn("c.txt:2", out)
        self.assertNotIn(TOKEN, out)
        # the candidate named is the one read, whatever HEAD is
        self.assertEqual(self.call(clean)[0], 0)
        code, _, err = self.call("HEAD")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error_code"], "SCHEMA_INVALID")
        self.repo.rename(str(self.repo) + ".gone")
        self.assertEqual(self.call(clean)[0], 2)

    def test_the_gate_recipe_passes_only_a_scan_that_finished_clean(self):
        # rule: R-SECRET-SCAN-EVERY-COMMIT
        skill = fixtures.render_skill_to(tmphome.mkdtemp(prefix="pplskill-"))
        gates = (skill / "references" / "gates.md").read_text(encoding="utf-8")
        tools = Path(tmphome.mkdtemp(prefix="pplbin-"))
        (tools / "ppl").write_text('#!/bin/sh\nexec "%s" -m ppl "$@"\n' % sys.executable,
                                   encoding="utf-8")
        (tools / "ppl").chmod(0o755)
        env = {"PATH": "%s:%s" % (tools, os.environ["PATH"]), "PPL_TASK": self.TASK,
               "PYTHONPATH": str(Path(__file__).resolve().parent.parent)}

        def rc(sha):
            return fixtures.run_gate_recipe(gates, "secret-scan", str(tools / "scratch"),
                                            {"<worktree>": str(self.repo), "<SHA>": sha,
                                             "<TASK-ID>": self.TASK}, env)

        self.assertEqual(rc(self.commit({"c.txt": "fine\n"})), "0")
        self.assertEqual(rc("f" * 40), "1")
        self.assertEqual(rc(self.commit({"d.txt": "%s\n" % TOKEN})), "1")


if __name__ == "__main__":
    unittest.main()
