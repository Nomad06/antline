import itertools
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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ppl" / "_assets" / "hooks"))

import fixtures
from ppl import paths, run, store
import ppl_guard

MAIN = "source/core/orders/src/main/java/orders/PriceCalculator.java"
TEST = "source/core/orders/src/test/java/orders/PriceCalculatorTest.java"
PYTHON = ["tests/**", "test/**", "**/test_*.py", "**/*_test.py", "**/conftest.py"]
SIGNATURE = "public long totalWithDiscount(long amountCents, int percent) {"
BODY_ONE = "long discount = amountCents * percent / 100;"
BODY_TWO = "return Math.max(0L, amountCents - discount);"
IMPLEMENTATION = """package orders;

public class PriceCalculator {
    %s
        %s
        %s
    }
}
""" % (SIGNATURE, BODY_ONE, BODY_TWO)
_TASK_IDS = itertools.count(1)
ACCEPTANCE = ("AC-1: a 10 percent discount on 1000 cents gives 900 cents.\n"
              "AC-2: the total never goes below zero.")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t"]
                   + list(args), check=True, capture_output=True)


def write(repo, rel, text):
    target = Path(repo) / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def dispatch(prompt, subagent_type="ppl-test-worker", tool="Agent", cwd="/tmp/ws"):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": cwd,
            "tool_input": {"description": "write the tests", "prompt": prompt,
                           "subagent_type": subagent_type}}


class TestDispatchLeak(unittest.TestCase):
    """R-TEST-WORKER-DISPATCH-LEAK: the orchestrator's dispatch of ppl-test-worker
    is refused when its prompt carries the implementation."""

    def setUp(self):
        self.repo = Path(tmphome.mkdtemp(prefix="ppl-leak-repo-"))
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        write(self.repo, "README.md", "orders\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                                   check=True, capture_output=True, text=True).stdout.strip()
        self.task = "LEAK-%d" % next(_TASK_IDS)
        run.init(self.task, "u", str(self.repo))
        fixtures.bind_lane(self.task, self.repo)
        # the dispatching session is the run's lane session
        self.argv = ["--task", self.task]
        state = run.load(self.task)
        state["base_sha"] = self.base
        state["stage"] = "tests"
        run.save(state)
        store.write_json(paths.run_dir(self.task) / "brief.json",
                         {"name_contract": {"interfaces": [SIGNATURE]},
                          "acceptance": [ACCEPTANCE]})

    def decide(self, call):
        return ppl_guard.decide(call, self.argv)

    def commit_implementation(self):
        write(self.repo, MAIN, IMPLEMENTATION)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "implementation")

    def reason(self, result):
        self.assertIsNotNone(result, "the dispatch was allowed")
        return result["hookSpecificOutput"]["permissionDecisionReason"]

    def test_a_dispatch_carrying_a_unified_diff_is_denied(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        self.commit_implementation()
        prompt = ACCEPTANCE + "\n\ndiff --git a/x b/x\n@@ -1,2 +1,3 @@\n+changed\n"
        reason = self.reason(self.decide(dispatch(prompt)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("diff", reason)

    def test_a_dispatch_carrying_two_added_lines_is_denied(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        self.commit_implementation()
        prompt = ACCEPTANCE + "\n\nThe code does:\n" + BODY_ONE + "\n" + BODY_TWO + "\n"
        reason = self.reason(self.decide(dispatch(prompt)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("PriceCalculator.java", reason)

    def test_added_lines_quoted_as_markdown_still_count(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        self.commit_implementation()
        prompt = ACCEPTANCE + "\n- `%s`\n>   %s\n" % (BODY_ONE, BODY_TWO)
        self.assertIn("BOUNDARY_VIOLATION", self.reason(self.decide(dispatch(prompt))))

    def test_the_older_task_tool_name_is_checked_too(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        self.commit_implementation()
        prompt = BODY_ONE + "\n" + BODY_TWO
        self.assertIn("BOUNDARY_VIOLATION",
                      self.reason(self.decide(dispatch(prompt, tool="Task"))))

    def test_an_uncommitted_new_file_counts_as_added(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        write(self.repo, MAIN, IMPLEMENTATION)
        prompt = BODY_ONE + "\n" + BODY_TWO
        self.assertIn("BOUNDARY_VIOLATION", self.reason(self.decide(dispatch(prompt))))

    def commit_file(self, rel):
        write(self.repo, rel, "class P {\n    %s\n    %s\n}\n" % (BODY_ONE, BODY_TWO))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "implementation")

    def test_a_main_file_with_a_non_ascii_name_still_counts(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # git quotes a non-ASCII path in the +++ header unless core.quotepath is off
        self.commit_file("source/core/orders/Pr\u00e9is.java")
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("Pr\u00e9is.java", reason)

    def test_a_main_file_with_a_quote_in_its_name_still_counts(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # a double quote is C-quoted in the header whatever core.quotepath says
        self.commit_file('source/core/orders/Odd"Name.java')
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn('Odd"Name.java', reason)

    def test_a_main_file_with_a_space_in_its_name_is_named_plainly(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # git ends a +++ header that holds a space with a tab
        self.commit_file("source/core/orders/Price Calc.java")
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("from source/core/orders/Price Calc.java (", reason)

    def test_a_renamed_unchanged_file_counts_as_added(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # --no-renames: a moved file is a delete plus an add, so its lines are
        # implementation text to the check, which the residual states.
        self.commit_file("source/core/orders/Before.java")
        state = run.load(self.task)
        state["base_sha"] = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                                           check=True, capture_output=True, text=True).stdout.strip()
        run.save(state)
        git(self.repo, "mv", "source/core/orders/Before.java", "source/core/orders/After.java")
        git(self.repo, "commit", "-q", "-m", "move")
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("After.java", reason)

    def test_an_added_line_that_looks_like_a_header_does_not_hide_the_rest(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # with -U0 an added line "++ x" prints as "+++ x": only the hunk's own
        # line counts tell it apart from a file header
        write(self.repo, MAIN, "class P {\n++ looks like a header line\n    %s\n    %s\n}\n"
              % (BODY_ONE, BODY_TWO))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "implementation")
        self.assertIn("BOUNDARY_VIOLATION",
                      self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO))))

    def test_an_untracked_symlink_to_an_endless_device_is_not_read(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # only regular files are read, so a link to /dev/zero cannot stall the hook
        os.symlink("/dev/zero", str(self.repo / "zero.java"))
        self.commit_implementation()
        self.assertIn("BOUNDARY_VIOLATION",
                      self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO))))

    def test_an_unexpected_error_in_the_check_denies(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # a corrupt brief.json must not fall through to main()'s allow-for-the-
        # orchestrator policy
        self.commit_implementation()
        (paths.run_dir(self.task) / "brief.json").write_text("{not json", encoding="utf-8")
        reason = self.reason(self.decide(dispatch(ACCEPTANCE)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("could not be checked", reason)

    def test_a_dispatch_from_anywhere_in_the_lane_is_checked(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # ppl-test-worker is a pipeline role name, so the dispatch is the run's
        # business wherever the orchestrator's session sits.
        self.commit_implementation()
        prompt = BODY_ONE + "\n" + BODY_TWO
        result = self.decide(dispatch(prompt, cwd="/somewhere/else"))
        self.assertIn("BOUNDARY_VIOLATION", self.reason(result))

    def test_a_dispatch_without_a_recorded_base_is_denied(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        state = run.load(self.task)
        state["base_sha"] = None
        run.save(state)
        reason = self.reason(self.decide(dispatch(ACCEPTANCE)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("could not be checked", reason)

    def test_a_dispatch_against_a_base_that_moves_is_denied(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # HEAD holds the committed implementation already, so nothing would count as added
        self.commit_implementation()
        state = run.load(self.task)
        state["base_sha"] = "HEAD"
        run.save(state)
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("could not be checked", reason)

    def test_a_diff_prefix_setting_does_not_hide_added_lines(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # both are ordinary settings in a user's own git config
        self.commit_implementation()
        for key in ("diff.noprefix", "diff.mnemonicPrefix"):
            with self.subTest(key=key):
                git(self.repo, "config", key, "true")
                reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
                self.assertIn("BOUNDARY_VIOLATION", reason)
                self.assertIn("PriceCalculator.java", reason)
                git(self.repo, "config", "--unset", key)

    def test_a_git_attribute_does_not_hide_the_added_lines(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # git prints "Binary files differ" for such a path and no line of it
        for attribute in ("-diff", "binary"):
            with self.subTest(attribute=attribute):
                write(self.repo, ".gitattributes", "*.java %s\n" % attribute)
                self.commit_implementation()
                reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
                self.assertIn("BOUNDARY_VIOLATION", reason)
                self.assertIn("PriceCalculator.java", reason)

    def test_a_textconv_the_repository_configures_is_not_run(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # git diff runs it as a command, here from the hook, and compares what it prints
        ran = self.repo / "ran"
        write(self.repo, ".gitattributes", "*.java diff=x\n")
        git(self.repo, "config", "diff.x.textconv", "touch '%s'; true" % ran)
        self.commit_implementation()
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("PriceCalculator.java", reason)
        self.assertFalse(ran.exists(), "the hook ran the repository's textconv")

    def test_a_control_character_does_not_hide_the_added_lines_after_it(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # git ends a line at a newline alone, and Python's text tools end one at these too
        for mark in ("\r", "\x0c", "\x1c", "\u2028"):
            with self.subTest(mark=mark):
                write(self.repo, MAIN, "class P {\n  // a%sb\n    %s\n    %s\n}\n"
                      % (mark, BODY_ONE, BODY_TWO))
                git(self.repo, "add", "-A")
                git(self.repo, "commit", "-q", "--allow-empty", "-m", "impl")
                self.assertIn("BOUNDARY_VIOLATION", self.reason(self.decide(
                    dispatch(BODY_ONE + "\n" + BODY_TWO))))

    def test_a_dispatch_against_unreadable_state_is_denied(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        run.state_path(self.task).write_text("{not json", encoding="utf-8")
        reason = self.reason(self.decide(dispatch(ACCEPTANCE)))
        self.assertIn("OWNER_DECISION", reason)
        self.assertIn("unreadable", reason)

    def test_acceptance_criteria_only_are_allowed(self):
        self.commit_implementation()
        self.assertIsNone(self.decide(dispatch(ACCEPTANCE)))

    def test_interface_lines_the_brief_agreed_are_allowed(self):
        self.commit_implementation()
        prompt = ACCEPTANCE + "\nThe interface is:\n" + SIGNATURE + "\n"
        self.assertIsNone(self.decide(dispatch(prompt)))

    def test_one_added_line_alone_is_allowed(self):
        self.commit_implementation()
        prompt = ACCEPTANCE + "\n" + BODY_ONE + "\n"
        self.assertIsNone(self.decide(dispatch(prompt)))

    def test_added_lines_in_test_sources_do_not_count(self):
        write(self.repo, TEST, "class T {\n    %s\n    %s\n}\n" % (BODY_ONE, BODY_TWO))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "tests")
        prompt = BODY_ONE + "\n" + BODY_TWO
        self.assertIsNone(self.decide(dispatch(prompt)))

    def test_python_test_lines_are_not_counted_under_python_patterns(self):
        write(self.repo, "tests/test_price.py",
              "def test_total():\n    %s\n    %s\n" % (BODY_ONE, BODY_TWO))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "tests")
        prompt = BODY_ONE + "\n" + BODY_TWO
        # no snapshot: the Java defaults, which take tests/test_price.py for product code
        reason = self.reason(self.decide(dispatch(prompt)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("tests/test_price.py", reason)
        store.write_json(paths.run_dir(self.task) / "harness.json",
                         {"format": 1, "tests": {"sources": PYTHON}})
        self.assertIsNone(self.decide(dispatch(prompt)))

    def test_a_product_file_named_like_a_test_directory_still_counts(self):
        # rule: R-TEST-WORKER-DISPATCH-LEAK
        # `test` is the prefix of test/**, which scopes a directory for reads,
        # but a file named `test` is no test source
        write(self.repo, "test", "%s\n%s\n" % (BODY_ONE, BODY_TWO))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "a product script named test")
        store.write_json(paths.run_dir(self.task) / "harness.json",
                         {"format": 1, "tests": {"sources": PYTHON}})
        reason = self.reason(self.decide(dispatch(BODY_ONE + "\n" + BODY_TWO)))
        self.assertIn("BOUNDARY_VIOLATION", reason)
        self.assertIn("first from test ", reason)

    def test_the_same_prompt_to_the_code_worker_is_allowed(self):
        self.commit_implementation()
        prompt = "diff --git a/x b/x\n" + BODY_ONE + "\n" + BODY_TWO
        self.assertIsNone(self.decide(dispatch(prompt, subagent_type="ppl-code-worker")))

    def test_without_an_active_run_a_dispatch_is_left_alone(self):
        # a session in no lane: its hooks carry no --task
        self.assertIsNone(ppl_guard.decide(dispatch("diff --git a/x b/x\n"), ()))

    def test_the_agent_tools_are_in_the_guarded_names_doctor_checks(self):
        # rule: R-GUARD-MATCHER
        for name in ("Agent", "Task"):
            self.assertIn(name, ppl_guard.GUARDED_TOOL_NAMES)


if __name__ == "__main__":
    unittest.main()
