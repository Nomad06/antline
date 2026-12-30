import os
import sys
import unittest
from pathlib import Path

# tests/ is not a package, so the helper next to this file is imported
# by path. It must be imported before PPL_HOME is chosen below.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome

os.environ.setdefault("PPL_HOME", tmphome.mkdtemp(prefix="pplhome-"))

from ppl import boundary, paths, store
from ppl.errors import PplError

BOUND = {
    "write": ["source/core/orders/**"],
    "forbid": ["source/core/ledger/**"],
}
JAVA = boundary.TEST_PATTERNS
PYTHON = ["tests/**", "test/**", "**/test_*.py", "**/*_test.py", "**/conftest.py"]
GO = ["**/*_test.go", "**/testdata/**"]
# (name, patterns, a test file, a product file) for every stack the guard is proven on.
PATTERN_SETS = (
    ("java", JAVA, "a/src/test/java/FooTest.java", "a/src/main/java/Foo.java"),
    ("python", tuple(PYTHON), "tests/unit/test_cart.py", "src/shop/cart.py"),
    ("go", tuple(GO), "pkg/cart/cart_test.go", "pkg/cart/cart.go"),
)
EVERYWHERE = {"write": ["**"], "forbid": []}


class TestGlob(unittest.TestCase):
    def test_double_star_spans_directories(self):
        self.assertTrue(boundary.glob_match("a/b/c/d.java", "a/**"))

    def test_single_star_does_not_span_separator(self):
        self.assertFalse(boundary.glob_match("a/b/c.java", "a/*.java"))

    def test_suffix_pattern(self):
        self.assertTrue(boundary.glob_match("x/y/FooIT.java", "**/*IT.java"))

    def test_suffix_pattern_at_root_level(self):
        self.assertTrue(boundary.glob_match("FooIT.java", "**/*IT.java"))

    def test_a_line_break_in_a_name_does_not_hide_it_from_a_glob(self):
        for pattern in ("infra/**", "**/prod.tf", "infra/*/prod.tf", "**"):
            with self.subTest(pattern=pattern):
                self.assertTrue(boundary.glob_match("infra/a\nb/prod.tf", pattern))

    def test_a_name_ending_in_a_line_break_is_not_the_name_without_it(self):
        self.assertFalse(boundary.glob_match("src/ok.py\n", "src/ok.py"))
        self.assertFalse(boundary.glob_match("src/ok.py\n", "src/*.py"))


class TestPatternsFromSnapshot(unittest.TestCase):
    def test_a_snapshot_without_a_tests_key_means_the_java_defaults(self):
        self.assertEqual(boundary.patterns_from_snapshot({"format": 1}), boundary.TEST_PATTERNS)

    def test_a_valid_tests_value_is_the_list_as_a_tuple(self):
        doc = {"tests": {"sources": ["tests/**", "test/**"]}}
        self.assertEqual(boundary.patterns_from_snapshot(doc), ("tests/**", "test/**"))

    def test_a_malformed_tests_value_reads_as_untrustworthy(self):
        for tests in (None, 5, [], {}, {"sources": []}, {"sources": "x/**"},
                      {"sources": ["ok", ""]}, {"sources": [7]}):
            with self.subTest(tests=tests):
                self.assertIsNone(boundary.patterns_from_snapshot({"tests": tests}))
        for doc in (None, [], "x", 3):
            with self.subTest(doc=doc):
                self.assertIsNone(boundary.patterns_from_snapshot(doc))


class TestPatternsFromSnapshotFailsClosed(unittest.TestCase):
    def test_a_glob_harness_validation_refuses_reads_as_untrustworthy(self):
        for sources in (["**"], ["tests/**", "src/**"], ["**/*.{js,ts}"], ["./tests/**"]):
            with self.subTest(sources=sources):
                self.assertIsNone(boundary.patterns_from_snapshot({"tests": {"sources": sources}}))

    def test_the_java_defaults_and_the_generic_globs_are_read_unchanged(self):
        for sources in (list(boundary.TEST_PATTERNS), ["tests/**", "test/**"]):
            with self.subTest(sources=sources):
                self.assertEqual(boundary.patterns_from_snapshot({"tests": {"sources": sources}}),
                                 tuple(sources))


class TestGlobProblem(unittest.TestCase):
    def test_the_java_defaults_and_ordinary_test_globs_have_no_problem(self):
        for glob in boundary.TEST_PATTERNS + ("tests/**", "test/**", "**/*_test.go", "**/*.spec.ts"):
            with self.subTest(glob=glob):
                self.assertIsNone(boundary.glob_problem(glob))

    def test_a_product_glob_names_the_probe_it_matches(self):
        self.assertIn("'src/main.py'", boundary.glob_problem("src/**"))


class TestRunTestPatterns(unittest.TestCase):
    TASK = "BOUNDS-1"

    def snapshot(self):
        return paths.run_dir(self.TASK) / "harness.json"

    def tearDown(self):
        snapshot = self.snapshot()
        if snapshot.is_dir() and not snapshot.is_symlink():
            snapshot.rmdir()
        else:
            snapshot.unlink(missing_ok=True)

    def test_a_run_without_a_snapshot_reads_as_the_java_defaults(self):
        self.assertEqual(boundary.run_test_patterns(self.TASK), JAVA)

    def test_a_snapshot_naming_python_globs_reads_as_those_globs(self):
        store.write_json(self.snapshot(), {"format": 1, "tests": {"sources": PYTHON}})
        self.assertEqual(boundary.run_test_patterns(self.TASK), tuple(PYTHON))

    def test_a_snapshot_that_cannot_be_trusted_reads_as_none(self):
        for text in ("{not json", "null", "[]", '{"tests": {"sources": []}}'):
            with self.subTest(text=text):
                self.snapshot().parent.mkdir(parents=True, exist_ok=True)
                self.snapshot().write_text(text, encoding="utf-8")
                self.assertIsNone(boundary.run_test_patterns(self.TASK))

    def test_anything_but_a_regular_file_reads_as_none(self):
        # ppl writes a regular file there and never a link, so a link (dangling
        # or not) or a directory is no snapshot to trust, not a missing one
        target = Path(tmphome.mkdtemp(prefix="pplsnap-")) / "harness.json"
        store.write_json(target, {"format": 1, "tests": {"sources": PYTHON}})
        self.snapshot().parent.mkdir(parents=True, exist_ok=True)
        for kind, make in (("dangling link", lambda: self.snapshot().symlink_to(
                                str(target) + ".gone")),
                           ("link to a valid snapshot", lambda: self.snapshot().symlink_to(target)),
                           ("directory", lambda: self.snapshot().mkdir())):
            with self.subTest(kind=kind):
                make()
                try:
                    self.assertIsNone(boundary.run_test_patterns(self.TASK))
                finally:
                    self.tearDown()

    def test_an_id_that_names_no_run_reads_as_none_without_raising(self):
        for task_id in (None, "", "../x"):
            with self.subTest(task_id=task_id):
                self.assertIsNone(boundary.run_test_patterns(task_id))


class TestEveryPatternSet(unittest.TestCase):
    """The same role rules hold whichever stack's globs the run froze."""

    def test_the_code_worker_may_not_write_the_sets_test_file(self):
        for name, patterns, test_file, product_file in PATTERN_SETS:
            with self.subTest(stack=name):
                with self.assertRaises(PplError) as ctx:
                    boundary.check_path("ppl-code-worker", test_file, EVERYWHERE, patterns)
                self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
                self.assertIn("may not write test sources", ctx.exception.message)
                boundary.check_path("ppl-code-worker", product_file, EVERYWHERE, patterns)

    def test_the_test_worker_may_write_only_the_sets_test_file(self):
        for name, patterns, test_file, product_file in PATTERN_SETS:
            with self.subTest(stack=name):
                boundary.check_path("ppl-test-worker", test_file, EVERYWHERE, patterns)
                with self.assertRaises(PplError) as ctx:
                    boundary.check_path("ppl-test-worker", product_file, EVERYWHERE, patterns)
                self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")

    def test_reads_and_writes_agree_on_every_file_path(self):
        files = [path for _, _, test_file, product_file in PATTERN_SETS
                 for path in (test_file, product_file)]
        for name, patterns, _, _ in PATTERN_SETS:
            for path in files:
                with self.subTest(stack=name, path=path):
                    try:
                        boundary.check_path("ppl-test-worker", path, EVERYWHERE, patterns)
                        writable = True
                    except PplError:
                        writable = False
                    self.assertEqual(boundary.path_is_test_scoped(path, patterns), writable)
                    self.assertEqual(boundary.is_test_path(path, patterns), writable)

    def test_a_directory_glob_scopes_its_own_directory_only(self):
        cases = ((tuple(PYTHON), "tests", True), (tuple(PYTHON), "test", True),
                 (tuple(PYTHON), "pkg/tests", False), (tuple(PYTHON), "src", False),
                 (JAVA, "a/src/test", True), (JAVA, "src/test", True),
                 (JAVA, "a/test", False), (JAVA, "tests", False),
                 (tuple(GO), "pkg/testdata", True), (tuple(GO), "pkg/tests", False))
        for patterns, path, scoped in cases:
            with self.subTest(patterns=patterns, path=path):
                self.assertEqual(boundary.path_is_test_scoped(path, patterns), scoped)

    def test_unknown_patterns_refuse_every_writer_instead_of_reading_as_no_tests(self):
        # rule: R-TEST-PATTERNS-FROM-SNAPSHOT
        # None is what run_test_patterns hands back for a snapshot it cannot
        # trust. Read as "no test sources", it would let the code worker write
        # any test inside its boundary.
        for role in ("ppl-code-worker", "ppl-test-worker"):
            with self.subTest(role=role):
                with self.assertRaises(PplError) as ctx:
                    boundary.check_path(role, "src/shop/test_cart.py", EVERYWHERE, None)
                self.assertEqual(ctx.exception.code, "OWNER_DECISION")
        diff = "--- a/src/shop/test_cart.py\n+++ b/src/shop/test_cart.py\n@@ -1 +1 @@\n-a\n+b\n"
        with self.assertRaises(PplError) as ctx:
            boundary.check_diff("ppl-code-worker", diff, EVERYWHERE, None)
        self.assertEqual(ctx.exception.code, "OWNER_DECISION")


class TestCodeWorker(unittest.TestCase):
    def test_allows_path_inside_write_boundary(self):
        boundary.check_path("ppl-code-worker", "source/core/orders/Foo.java", BOUND, JAVA)

    def test_rejects_path_outside_write_boundary(self):
        # rule: R-ROLE-CODE-WORKER-BOUNDARY
        with self.assertRaises(PplError) as ctx:
            boundary.check_path("ppl-code-worker", "source/core/other/Foo.java", BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")

    def test_rejects_test_sources_even_inside_boundary(self):
        # rule: R-ROLE-CODE-WORKER-TESTS
        with self.assertRaises(PplError):
            boundary.check_path(
                "ppl-code-worker", "source/core/orders/src/test/java/FooTest.java", BOUND, JAVA)

    def test_rejects_forbidden_even_if_write_pattern_matches(self):
        # rule: R-ROLE-FORBIDDEN-PATHS
        wide = {"write": ["source/**"], "forbid": ["source/core/ledger/**"]}
        with self.assertRaises(PplError):
            boundary.check_path("ppl-code-worker", "source/core/ledger/L.java", wide, JAVA)

    def test_rejects_path_with_traversal_sequence(self):
        # rule: R-PATH-TRAVERSAL
        with self.assertRaises(PplError) as ctx:
            boundary.check_path(
                "ppl-code-worker", "source/core/orders/../../ledger/L.java", BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
        self.assertIn("..", ctx.exception.message)

    def test_rejects_absolute_path(self):
        # rule: R-PATH-ABSOLUTE
        with self.assertRaises(PplError) as ctx:
            boundary.check_path("ppl-code-worker", "/source/core/orders/Foo.java", BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
        self.assertIn("absolute", ctx.exception.message)


class TestTestWorker(unittest.TestCase):
    def test_allows_test_sources(self):
        boundary.check_path(
            "ppl-test-worker", "source/core/orders/src/test/java/FooIT.java", BOUND, JAVA)

    def test_rejects_main_sources(self):
        # rule: R-ROLE-TEST-WORKER-MAIN
        with self.assertRaises(PplError):
            boundary.check_path(
                "ppl-test-worker", "source/core/orders/src/main/java/Foo.java", BOUND, JAVA)

    def test_rejects_path_with_traversal_sequence(self):
        with self.assertRaises(PplError) as ctx:
            boundary.check_path(
                "ppl-test-worker", "source/core/orders/src/test/../../ledger/Evil.java", BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
        self.assertIn("..", ctx.exception.message)


class TestReadOnlyRoles(unittest.TestCase):
    def test_verifier_may_write_nothing(self):
        # rule: R-ROLE-READONLY-NO-WRITE
        for path in ["source/core/orders/Foo.java", "anything.txt"]:
            with self.assertRaises(PplError):
                boundary.check_path("ppl-verifier", path, BOUND, JAVA)

    def test_reflector_may_write_nothing(self):
        # rule: R-ROLE-READONLY-NO-WRITE
        self.assertEqual(boundary.ROLE_RULES["ppl-reflector"], {"may_write": False, "tests": "deny"})
        for path in ["source/core/orders/Foo.java", "anything.txt"]:
            with self.assertRaises(PplError):
                boundary.check_path("ppl-reflector", path, BOUND, JAVA)

    def test_every_read_only_role_may_write_nothing(self):
        # rule: R-ROLE-READONLY-NO-WRITE
        for role in ("ppl-briefer", "ppl-brief-challenger", "ppl-verifier",
                     "ppl-review-responder", "ppl-reflector"):
            for path in ["source/core/orders/Foo.java", "anything.txt"]:
                with self.subTest(role=role, path=path), self.assertRaises(PplError):
                    boundary.check_path(role, path, BOUND, JAVA)

    def test_every_generated_role_has_a_row(self):
        # The guard and the dispatch counter recognise a role by its row here,
        # so a generated role without one would pass the cage as a stranger.
        from ppl import routing
        self.assertEqual(set(boundary.ROLE_RULES), set(routing.REQUIRED_ROLES))


class TestDiff(unittest.TestCase):
    DIFF = (
        "diff --git a/source/core/orders/Foo.java b/source/core/orders/Foo.java\n"
        "--- a/source/core/orders/Foo.java\n"
        "+++ b/source/core/orders/Foo.java\n"
        "@@ -1 +1 @@\n-old\n+new\n"
        "diff --git a/source/core/ledger/L.java b/source/core/ledger/L.java\n"
        "--- a/source/core/ledger/L.java\n"
        "+++ b/source/core/ledger/L.java\n"
        "@@ -1 +1 @@\n-old\n+new\n"
    )

    def test_extracts_both_paths(self):
        self.assertEqual(
            boundary.diff_paths(self.DIFF),
            ["source/core/orders/Foo.java", "source/core/ledger/L.java"],
        )

    def test_handles_deleted_file_marker(self):
        text = "--- a/source/core/orders/Gone.java\n+++ /dev/null\n"
        self.assertEqual(boundary.diff_paths(text), ["source/core/orders/Gone.java"])

    def test_check_diff_rejects_when_any_path_escapes(self):
        # rule: R-APPLY-PATCH-BOUNDARY
        with self.assertRaises(PplError) as ctx:
            boundary.check_diff("ppl-code-worker", self.DIFF, BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
        self.assertIn("source/core/ledger/L.java", ctx.exception.message)

    def test_a_section_that_names_no_file_as_text_is_refused(self):
        # rule: R-APPLY-PATCH-BOUNDARY
        # git applies each of these to the ledger file, and none has a --- or +++ line for it
        ledger, orders = "source/core/ledger/L.java", "source/core/orders/L.java"
        git_line = "diff --git a/%s b/%s\n"
        sections = {
            "rename": git_line % (ledger, orders) + "similarity index 100%%\nrename from %s\n"
                      "rename to %s\n" % (ledger, orders),
            "mode": git_line % (ledger, ledger) + "old mode 100644\nnew mode 100755\n",
            "binary": git_line % (ledger, ledger) + "index 1..2 100644\nGIT binary patch\n"
                      "literal 1\nIcmZPo000310RR91\n\nliteral 0\nHcmV?d00001\n\n",
            "empty": git_line % (ledger, ledger) + "new file mode 100644\nindex 0000000..e69de29\n",
        }
        inside = ("diff --git a/source/core/orders/Foo.java b/source/core/orders/Foo.java\n"
                  "--- a/source/core/orders/Foo.java\n+++ b/source/core/orders/Foo.java\n"
                  "@@ -1 +1 @@\n-old\n+new\n")
        for name, section in sections.items():
            for text in (section, inside + section, section + inside):
                with self.subTest(section=name, first=text.startswith(section)):
                    with self.assertRaises(PplError) as ctx:
                        boundary.check_diff("ppl-code-worker", text, BOUND, JAVA)
                    self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
                    self.assertIn("L.java", ctx.exception.message)

    def test_a_text_patch_after_a_bare_section_does_not_cover_for_it(self):
        # rule: R-APPLY-PATCH-BOUNDARY
        # a blank line ends the section for git, which applies it and then the patch below
        ledger, orders = "source/core/ledger/L.java", "source/core/orders/L.java"
        below = "\n--- a/%s\n+++ b/%s\n@@ -1 +1 @@\n-old\n+new\n" % (orders, orders)
        rename = "similarity index 100%%\nrename from %s\nrename to %s\n" % (ledger, orders)
        for section in ("diff --git a/%s b/%s\n" % (ledger, orders) + rename,
                        "diff --git a/%s b/%s\n" % (orders, orders) + rename,
                        "diff --git a/%s b/%s\n" % (ledger, ledger)
                        + "old mode 100644\nnew mode 100755\n"):
            with self.subTest(section=section):
                with self.assertRaises(PplError) as ctx:
                    boundary.check_diff("ppl-code-worker", section + below, BOUND, JAVA)
                self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
                self.assertIn(ledger, ctx.exception.message)

    def test_a_header_git_would_read_as_another_path_is_refused(self):
        # rule: R-APPLY-PATCH-BOUNDARY
        # git drops the first component whatever it is, decodes a quoted name and cuts a date
        wide = {"write": ["source/**", "x/**", "\"b/**"], "forbid": ["source/core/ledger/L.java"]}
        for header in ("x/source/core/ledger/L.java", "source/core/ledger/L.java",
                       "\"b/source/core/ledger/L.java\"",
                       "b/source/core/ledger/L.java 2026-01-01 00:00:00.000000000 +0000"):
            with self.subTest(header=header):
                text = "--- /dev/null\n+++ %s\n@@ -0,0 +1 @@\n+new\n" % header
                with self.assertRaises(PplError) as ctx:
                    boundary.check_diff("ppl-code-worker", text, wide, JAVA)
                self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")

    def test_a_date_after_a_tab_is_not_part_of_the_name(self):
        # rule: R-APPLY-PATCH-BOUNDARY
        wide = {"write": ["source/**"], "forbid": ["source/core/ledger/L.java"]}
        text = ("--- a/source/core/ledger/L.java\t2026-01-01 00:00:00\n"
                "+++ b/source/core/ledger/L.java\t2026-01-01 00:00:00\n@@ -1 +1 @@\n-a\n+b\n")
        self.assertEqual(boundary.diff_paths(text), ["source/core/ledger/L.java"])
        with self.assertRaises(PplError):
            boundary.check_diff("ppl-code-worker", text, wide, JAVA)

    def test_the_patches_git_writes_for_text_files_are_read(self):
        text = ("diff --git a/source/core/orders/Old.java b/source/core/orders/New name.java\n"
                "similarity index 90%\nrename from source/core/orders/Old.java\n"
                "rename to source/core/orders/New name.java\nindex 1..2 100644\n"
                "--- a/source/core/orders/Old.java\n+++ b/source/core/orders/New name.java\t\n"
                "@@ -1 +1 @@\n-old\n+new\n"
                "diff --git a/source/core/orders/Add.java b/source/core/orders/Add.java\n"
                "new file mode 100644\nindex 0..1\n--- /dev/null\n"
                "+++ b/source/core/orders/Add.java\n@@ -0,0 +1 @@\n+new\n")
        self.assertEqual(boundary.diff_paths(text),
                         ["source/core/orders/Old.java", "source/core/orders/New name.java",
                          "source/core/orders/Add.java"])
        boundary.check_diff("ppl-code-worker", text, BOUND, JAVA)

    def test_check_diff_rejects_crafted_traversal_path(self):
        # rule: R-PATH-TRAVERSAL
        traversal_diff = (
            "diff --git a/source/core/orders/Foo.java b/source/core/orders/Foo.java\n"
            "--- a/source/core/orders/../../ledger/L.java\n"
            "+++ b/source/core/orders/../../ledger/L.java\n"
            "@@ -1 +1 @@\n-old\n+new\n"
        )
        with self.assertRaises(PplError) as ctx:
            boundary.check_diff("ppl-code-worker", traversal_diff, BOUND, JAVA)
        self.assertEqual(ctx.exception.code, "BOUNDARY_VIOLATION")
        self.assertIn("..", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
