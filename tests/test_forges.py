import json
import os
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome

os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")

from ppl import forges

GITLAB = {"kind": "gitlab", "mcp_server": "GitLab-MCP"}
GITHUB = {"kind": "github"}
# What each owner rule's reason says on either forge.
MERGE = "a human performs the merge"
APPROVE = "never approves its own"
RESOLVE = "only the remark author may resolve a thread"


class TestSurface(unittest.TestCase):
    def test_both_kinds_resolve(self):
        self.assertEqual(forges.get("gitlab").KIND, "gitlab")
        self.assertEqual(forges.get("github").KIND, "github")
        with self.assertRaises(ValueError):
            forges.get("bitbucket")

    def test_every_member_exists_on_both(self):
        for kind in forges.KINDS:
            module = forges.get(kind)
            for member in ("VOCABULARY", "role_tools", "denied_tools", "denied_call",
                           "denied_bash", "bash_shapes", "fragment", "doctor_check"):
                self.assertTrue(hasattr(module, member), "%s lacks %s" % (kind, member))

    def test_gitlab_tools_follow_the_configured_server_name(self):
        gitlab = forges.get("gitlab")
        tools = gitlab.role_tools("ppl-review-responder", {"kind": "gitlab", "mcp_server": "GL"})
        self.assertEqual(tools, ["mcp__GL__mr_discussions", "mcp__GL__get_merge_request_diffs"])
        denied = gitlab.denied_tools({"kind": "gitlab", "mcp_server": "GL"})
        self.assertEqual(sorted(denied), ["mcp__GL__accept_merge_request",
                                          "mcp__GL__approve_merge_request",
                                          "mcp__GL__merge_merge_request",
                                          "mcp__GL__resolve_merge_request_thread"])
        self.assertEqual(gitlab.role_tools("ppl-briefer", GITLAB), [])
        self.assertEqual(gitlab.bash_shapes("ppl-review-responder"), [])

    def test_github_review_responder_gets_bash_and_read_only_git_shapes(self):
        github = forges.get("github")
        self.assertEqual(github.role_tools("ppl-review-responder", GITHUB), ["Bash"])
        shapes = github.bash_shapes("ppl-review-responder")
        self.assertEqual(len(shapes), 3)
        self.assertTrue(all(row["argv0"] == "git" for row in shapes))
        self.assertEqual([row["one_goal_of"] for row in shapes], [["diff"], ["show"], ["log"]])
        denied = github.denied_tools(GITHUB)
        self.assertIn("mcp__github__merge_pull_request", denied)

    def test_github_denied_bash_catches_merge_approve_and_resolve(self):
        github = forges.get("github")
        patterns = github.denied_bash()
        for command in ("gh pr merge 12", "gh pr review 12 --approve",
                        "gh api graphql -f query='mutation { resolveReviewThread(input: {}) }'",
                        "gh pr review 7 -a",
                        "gh pr review 7 -ab ok",
                        "gh pr review --approve 7",
                        "gh pr -R o/r merge 7",
                        "gh pr -Ro/r merge 7",
                        "gh pr -Ro/r 'merge' 7",
                        "gh pr -R'o/r' merge 7",
                        "gh pr --draft -R o/r merge 7",
                        "gh pr --verbose --repo o/r merge 7",
                        "gh pr --a -R o/r --b -R p/q merge 7",
                        "gh pr --body-file - merge 7",
                        "gh pr -b - merge 7",
                        "gh pr -R -1 merge 7",
                        "gh pr -R  o/r merge 7",
                        "gh pr -R\to/r merge 7",
                        'gh pr --title "a\\"b c" merge 7',
                        'gh pr --title "a\\\nb" merge 7',
                        "gh pr --repo= merge 7",
                        "gh pr --repo=o/r merge 7",
                        "gh pr merge --squash 7",
                        'gh pr "merge" 7',
                        "gh pr 'merge' 7",
                        "gh pr --title 'a b' merge 7",
                        "gh pr --verbose merge 7",
                        'gh pr -R "o/r" "merge" 7',
                        "gh pr $(echo merge) 7", "gh pr " + "-R o/r " * 90 + "merge 7",
                        "gh pr `echo merge` 7",
                        "gh pr -R o/r review 7 --approve",
                        "gh pr merge 7 --auto",
                        "gh api -X PUT repos/o/r/pulls/7/merge",
                        "gh api repos/o/r/pulls/7/merge --method=PUT",
                        "gh api repos/o/r/pulls/7/reviews -f event=APPROVE",
                        "gh api repos/o/r/pulls/7/reviews -f event='APPROVE'",
                        "gh api repos/o/r/pulls/7/reviews --field event=approve",
                        "gh api graphql -f query='mutation { mergePullRequest(input: {}) }'",
                        "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) }'",
                        "gh api graphql -f query='mutation { addPullRequestReview(input: {}) }'",
                        "gh api graphql -f query='mutation { submitPullRequestReview(input: {}) }'"):
            self.assertTrue(any(p.search(command) for p, _ in patterns), command)
        for command in ("gh pr view 12", "gh pr review 12 --comment -b ok", "gh pr checks 12",
                        "gh pr review 7 --request-changes -b fix",
                        "gh pr view 7 --json=mergeable,mergeStateStatus,reviews",
                        'gh pr create --title "Fix merge conflict handling" --body-file x',
                        "gh pr create --title merge --body-file x",
                        "gh pr create --title 'Fix a merge bug' --body-file x",
                        "gh api repos/o/r/pulls/7/comments/1/replies -f body=hi",
                        "gh api repos/o/r/pulls/7/reviews",
                        "gh api graphql -f query='mutation { addPullRequestReviewThreadReply(input: {}) }'"):
            self.assertFalse(any(p.search(command) for p, _ in patterns), command)

    def test_github_denied_bash_stays_fast_on_backtracking_decoys(self):
        # A hook that runs past its timeout denies nothing, so a decoy that
        # makes a pattern backtrack is a bypass, not a slowdown. Before the
        # flag grammar was made unambiguous the first decoy took 11 s.
        patterns = forges.get("github").denied_bash()
        merge, approve = "a human performs the merge", "never approves its own pull request"
        decoys = (("gh pr " + "--a 'x' " * 13 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "--a " * 18 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "--a 'x' " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "--a " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "-Ro/r " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "-R'o/r' " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "--a  'x'  " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr " + "-R -1 " * 40 + "zzz; gh pr merge 7", merge),
                  ("gh pr -R" + " " * 40000 + "zzz; gh pr merge 7", merge),
                  ('gh pr --title "' + 'a\\"' * 2000 + '" zzz; gh pr merge 7', merge),
                  ("gh pr review " * 500 + "; gh pr review 7 --approve", approve))
        for command, reason in decoys:
            with self.subTest(command=command[:40], length=len(command)):
                start = time.perf_counter()
                hits = [why for pattern, why in patterns if pattern.search(command)]
                self.assertLess(time.perf_counter() - start, 0.2)
                self.assertTrue(hits)
                self.assertIn(reason, hits[0])

    def test_every_denied_bash_pattern_carries_a_reason(self):
        for kind in forges.KINDS:
            for pattern, reason in forges.get(kind).denied_bash():
                self.assertTrue(reason.strip(), pattern.pattern)

    def test_gitlab_denied_bash_catches_merge_approve_and_resolve(self):
        patterns = forges.get("gitlab").denied_bash()

        def why(command):
            return next((reason for pattern, reason in patterns if pattern.search(command)), "")
        for command, expected in (
                ("glab mr merge 7", MERGE), ("glab mr merge", MERGE), ("glab mr accept 7", MERGE),
                ("glab mr -R g/p merge 7", MERGE), ("glab -R g/p mr merge 7", MERGE),
                ("glab mr --repo=g/p merge 7", MERGE), ('glab mr "merge" 7', MERGE),
                ("glab mr merge 7 --auto-merge=false --yes", MERGE),
                ("cd /w && glab mr merge 7", MERGE), ("glab mr $(echo merge) 7", MERGE),
                ("V=merge; glab mr $V 7", MERGE), ("glab mr " + "-R g/p " * 90 + "merge 7", MERGE),
                ("glab mr create --fill --auto-merge", MERGE),
                ("glab mr new --auto-merge -t x", MERGE),
                ("glab api -X PUT projects/1/merge_requests/7/merge", MERGE),
                ("glab api projects/g%2Fp/merge_requests/$IID/merge --method PUT", MERGE),
                ("glab api graphql -f query='mutation { mergeRequestAccept(input: {}) }'", MERGE),
                ("glab mr note 7 -m '/merge'", MERGE), ("glab mr note 7 -m 'Done.\n/merge'", MERGE),
                ("glab mr note 7 -m $'Done.\\n/merge'", MERGE),
                ("glab api graphql -f query='mutation { createNote(input: {body: \"Ok\\n/merge\"})"
                 " { errors } }'", MERGE),
                ("glab api -X POST 'projects/1/merge_requests/7/notes?body=%2Fmerge'", MERGE),
                ("glab api -X POST 'projects/1/merge_requests/7/notes?body=Ok.%0A%2fapprove'",
                 APPROVE),
                ("glab mr update 7 --description=/merge", MERGE),
                ("glab api projects/1/merge_requests/7/notes -f body=/merge", MERGE),
                ("git push -o merge_request.auto_merge origin x", MERGE),
                ("git push -o merge_request.create -o merge_request.auto_merge origin x", MERGE),
                ("git push --push-option=merge_request.merge_when_pipeline_succeeds", MERGE),
                ("git push 2>&1 -o merge_request.auto_merge origin x", MERGE),
                ("git -c push.pushOption=merge_request.auto_merge push origin x", MERGE),
                ("glab mr approve 7", APPROVE), ("glab mr -R g/p approve", APPROVE),
                ("glab mr note 7 -m '/submit_review approve'", APPROVE),
                ("glab api -X POST projects/1/merge_requests/7/approve", APPROVE),
                ("glab mr note 7 -m '/approve'", APPROVE),
                ("glab mr note resolve 7 3107030349", RESOLVE),
                ("glab mr comment resolve 3107030349", RESOLVE),
                ("glab mr note -R g/p resolve 7 abc12345", RESOLVE),
                ("glab api -X PUT projects/1/merge_requests/7/discussions/a?resolved=true",
                 RESOLVE),
                ("glab api -X PUT 'projects/1/merge_requests/7/discussions/a?x=1&resolved=true'",
                 RESOLVE),
                ("glab api -F resolved=true -X PUT projects/1/merge_requests/7/discussions/a",
                 RESOLVE),
                ("glab api -F resolved=1 -X PUT projects/1/merge_requests/7/discussions/a",
                 RESOLVE),
                ("glab api -F resolve_discussion=true projects/1/merge_requests/7/draft_notes",
                 RESOLVE),
                ("glab api graphql -f query='mutation { discussionToggleResolve(input: {}) }'",
                 RESOLVE)):
            with self.subTest(command=command):
                self.assertIn(expected, why(command))
        for command in ("glab mr view 7", "glab mr list --merged", "glab mr approvers 7",
                        "glab mr create --title 'Fix merge conflict handling' --fill",
                        "glab mr create --title merge --fill", "glab mr diff 7 | grep merge",
                        "glab mr note 7 -m 'Fixed the merge in src/merge/Join.java'",
                        "glab mr note 7 -m 'please resolve this'", "glab mr note list 7",
                        "glab mr note reopen 7 3107030349", "glab mr checkout 7",
                        "glab api projects/1/merge_requests/7", "glab ci status",
                        "glab api projects/1/merge_requests/7/approvals",
                        "glab api projects/1/merge_requests/7/merge_ref",
                        "glab api projects/g%2Fmerge/merge_requests/7",
                        "glab api projects/1/merge_requests/7/notes -f body=hi",
                        "git push -o ci.skip -o merge_request.create origin x",
                        "git log --grep auto_merge", "git merge --no-ff x"):
            with self.subTest(allowed=command):
                self.assertEqual(why(command), "")

    def test_github_denied_bash_stays_fast_on_a_long_command(self):
        # one gh call per word used to be read to the end of the command from every call: the
        # square of its length, 6 s for 35 KB, past the hook's timeout
        patterns = forges.get("github").denied_bash()
        for word in ("gh pr -", "gh pr ", "gh pr --a ", "gh pr review ", "gh api ",
                     "gh api graphql "):
            with self.subTest(word=word):
                command = word * 5000 + "; gh pr merge 7"
                start = time.process_time()
                hits = [why for pattern, why in patterns if pattern.search(command)]
                self.assertLess(time.process_time() - start, 1.0)
                self.assertIn(MERGE, hits[0])

    def test_a_github_call_is_denied_wherever_it_sits_in_its_command(self):
        # rule: R-MCP-MERGE-MR, R-MCP-APPROVE-MR, R-MCP-RESOLVE-THREAD
        patterns = forges.get("github").denied_bash()
        for call in ("gh pr view 7 --json $(x)", "gh pr view 7 `x`", "gh pr review 7 --approve",
                     "gh pr review 7 -a", "gh api -X PUT repos/o/r/pulls/7/merge",
                     "gh api repos/o/r/pulls/7/reviews -f event=APPROVE",
                     "gh api graphql -f query='mutation { mergePullRequest }'",
                     "gh api graphql -f query='mutation { resolveReviewThread }'"):
            for command in (call, "gh pr list; " + call, "gh pr list && " + call,
                            "gh pr list | " + call, "gh pr list\n" + call, "x & " + call,
                            "A=1 " + call + " ; ls", "gh api user " + call, "gh pr list " + call):
                with self.subTest(command=command):
                    self.assertTrue(any(p.search(command) for p, _ in patterns), "was allowed")

    def test_gitlab_denied_bash_stays_fast_on_backtracking_decoys(self):
        # a hook that runs past its timeout denies nothing, whatever a pattern would have matched
        patterns = forges.get("gitlab").denied_bash()
        for command in ("glab mr " + "--a 'x' " * 40 + "zzz; glab mr merge 7",
                        "glab mr " + "-R -1 " * 40 + "zzz; glab mr merge 7",
                        "glab mr -R" + " " * 40000 + "zzz; glab mr merge 7",
                        'glab mr --title "' + 'a\\"' * 2000 + '" zzz; glab mr merge 7',
                        "glab mr " * 5000 + "; glab mr merge 7",
                        "glab api " * 5000 + "; glab mr merge 7",
                        "glab mr -" * 5000 + "; glab mr merge 7",
                        "glab mr note " * 4000 + "; glab mr merge 7",
                        "glab api merge_requests/" * 2000 + "; glab mr merge 7",
                        "git push " * 5000 + "; glab mr merge 7",
                        "; glab api" * 5000 + "; glab mr merge 7"):
            with self.subTest(command=command[:40], length=len(command)):
                start = time.process_time()
                hits = [why for pattern, why in patterns if pattern.search(command)]
                self.assertLess(time.process_time() - start, 1.0)
                self.assertIn(MERGE, hits[0])

    def test_a_call_that_merges_approves_or_resolves_is_denied_under_any_server_name(self):
        # rule: R-MCP-MERGE-MR, R-MCP-APPROVE-MR, R-MCP-RESOLVE-THREAD
        put = {"method": "PUT", "path": "projects/1/merge_requests/7/merge"}
        note = {"method": "POST", "path": "projects/1/merge_requests/7/notes"}
        create_note = 'mutation { createNote(input: {noteableId: "x", body: "%s"}) { errors } }'
        for operation, arguments, expected in (
                ("merge_merge_request", {}, MERGE), ("accept_merge_request", {"sha": "a"}, MERGE),
                ("merge_pull_request", {}, MERGE), ("gitlab_api_request", put, MERGE),
                ("gitlab_api_request", {"method": "POST", "body": {"a": ["x"]},
                                        "path": "/projects/1/merge_requests/7/approve"}, APPROVE),
                ("gitlab_api_request", {"method": "PUT", "body": {"resolved": True},
                                        "path": "projects/1/merge_requests/7/discussions/a"},
                 RESOLVE),
                ("execute_graphql", {"query": "mutation { mergeRequestAccept(input: {}) {errors} }"},
                 MERGE),
                ("execute_graphql", {"query": "mutation { discussionToggleResolve(input: {}) }"},
                 RESOLVE),
                ("gitlab_api_request", dict(note, body={"body": "Fixed.\n/merge"}), MERGE),
                ("gitlab_api_request", dict(note, body='{"body": "/approve"}'), APPROVE),
                ("gitlab_api_request", dict(note, body='{"body": "Fixed.\\n/merge"}'), MERGE),
                ("gitlab_api_request", dict(note, path=note["path"] + "?body=%2Fmerge"), MERGE),
                ("gitlab_api_request", dict(note, path=note["path"] + "?body=Ok.%0A%2Fmerge"),
                 MERGE),
                ("execute_graphql", {"query": create_note % "/merge"}, MERGE),
                ("execute_graphql", {"query": create_note % "Fixed.\\n/approve"}, APPROVE),
                ("execute_graphql", {"query": "mutation($b: String!) { createNote(input: "
                                              "{body: $b}) { errors } }",
                                     "variables": {"b": "/merge"}}, MERGE),
                ("create_merge_request_note", {"body": "Fixed.\n/merge"}, MERGE),
                ("create_merge_request", {"description": "Adds x.\n\n  /merge"}, MERGE),
                ("create_note", {"body": "/approve"}, APPROVE),
                ("create_draft_note", {"body": "/submit_review approve"}, APPROVE),
                ("approve_merge_request", {}, APPROVE),
                ("save_merge_request_review", {"method": "approve", "sha": "a"}, APPROVE),
                ("create_and_submit_pull_request_review", {"event": "COMMENT"}, APPROVE),
                ("submit_pending_pull_request_review", {}, APPROVE),
                ("pull_request_review_write", {"method": "create", "event": "APPROVE"}, APPROVE),
                ("pull_request_review_write", {"method": "submit_pending", "event": "approve"},
                 APPROVE),
                ("resolve_merge_request_thread", {"resolved": True}, RESOLVE),
                ("update_merge_request_discussion_note", {"resolved": True}, RESOLVE),
                ("update_merge_request_discussion_note", {"resolved": "true"}, RESOLVE),
                ("save_merge_request_review", {"method": "resolve_discussion", "resolved": True},
                 RESOLVE),
                ("save_note", {"method": "resolve_discussion", "resolved": True}, RESOLVE),
                ("create_draft_note", {"body": "x", "resolve_discussion": True}, RESOLVE),
                ("update_draft_note", {"draft_note_id": "1", "resolve_discussion": True}, RESOLVE),
                ("gitlab_api_request", {"method": "PUT", "body": {"resolved": 1},
                                        "path": "projects/1/merge_requests/7/discussions/a"},
                 RESOLVE),
                ("pull_request_review_write", {"method": "resolve_thread", "threadId": "a"},
                 RESOLVE)):
            for server in ("GitLab-MCP", "GitLab-MCP_2", "claude_ai_Corp", "github"):
                with self.subTest(operation=operation, arguments=arguments, server=server):
                    reason = forges.denied_call("mcp__%s__%s" % (server, operation), arguments)
                    self.assertIsNotNone(reason)
                    self.assertIn(expected, reason)

    def test_a_call_that_reads_replies_or_opens_a_request_is_not_denied(self):
        for operation, arguments in (
                ("mr_discussions", {"merge_request_iid": "7"}), ("get_merge_request", {}),
                ("create_merge_request", {"title": "Fix merge", "description": "See docs/merge."}),
                ("create_merge_request_note", {"body": "Fixed the /merge route in abc1234."}),
                ("create_merge_request_note", {"body": "Now it sends resolved: true."}),
                ("mr_discussions", {"resolved": True}), ("list_draft_notes", {"resolved": True}),
                ("create_draft_note", {"body": "x", "resolve_discussion": False}),
                ("update_merge_request_discussion_note", {"body": "x"}),
                ("update_merge_request_discussion_note", {"body": "x", "resolved": False}),
                ("save_note", {"method": "resolve_discussion", "resolved": False}),
                ("save_merge_request_review", {"method": "reply_discussion", "body": "x"}),
                ("pull_request_review_write", {"method": "create", "event": "COMMENT"}),
                ("pull_request_review_write", {"method": "unresolve_thread"}),
                ("execute_graphql", {"query": "{ project(fullPath: \"g/p\") { id } }"}),
                ("gitlab_api_request", {"method": "GET", "path": "projects/1/merge_requests/7"}),
                ("gitlab_api_request", {"method": "POST", "body": {"body": "See docs/merge."},
                                        "path": "projects/1/merge_requests/7/notes"}),
                ("gitlab_api_request", {"method": "GET", "path": "projects/1/search?search=/merge"}),
                ("execute_graphql", {"query": '{ project(fullPath: "g/p") { x(search: "/merge") } }'}),
                ("slack_send_message", {"message": "/merge"}), ("frob", None), ("frob", ["x"])):
            with self.subTest(operation=operation, arguments=arguments):
                self.assertIsNone(forges.denied_call("mcp__GitLab-MCP__" + operation, arguments))
        for tool in ("merge_merge_request", "Bash", None, 5):
            self.assertIsNone(forges.denied_call(tool, {}))

    def test_a_call_that_changes_a_branch_on_the_forge_is_named(self):
        for operation, arguments in (
                ("create_or_update_file", {"branch": "x"}), ("push_files", {"branch": "main"}),
                ("update_file_patch", {}), ("delete_file", {}), ("add_commit", {}),
                ("apply_suggestion", {"id": 5}), ("delete_branch", {"branch": "main"}),
                ("update_default_branch", {}), ("unprotect_branch", {}), ("protect_branch", {}),
                ("update_protected_branch", {}), ("rebase_merge_request", {}),
                ("update_pull_request_branch", {}), ("gitlab_api_request", {"method": "POST"}),
                ("gitlab_api_request", {}), ("gitlab_api_request", {"method": ["GET"]}),
                ("execute_graphql", {"query": "mutation { commitCreate(input: {}) }"})):
            with self.subTest(operation=operation, arguments=arguments):
                self.assertTrue(forges.changes_branch("mcp__Any__" + operation, arguments))
        for operation, arguments in (
                ("create_merge_request", {}), ("create_merge_request_note", {}),
                ("get_file_contents", {"ref": "main"}), ("create_branch", {"branch": "x"}),
                ("gitlab_api_request", {"method": "get"}), ("frob", None),
                ("execute_graphql", {"query": "{ project { id } }"})):
            with self.subTest(allowed=operation, arguments=arguments):
                self.assertFalse(forges.changes_branch("mcp__Any__" + operation, arguments))
        self.assertFalse(forges.changes_branch("push_files", {}))

    def test_fragments_exist_and_use_their_own_vocabulary(self):
        for kind, foreign in (("gitlab", "pull request"), ("github", "merge request")):
            module = forges.get(kind)
            for name in ("stage6", "stage7", "review-loop"):
                text = module.fragment(name)
                self.assertTrue(text.strip(), "%s/%s is empty" % (kind, name))
                self.assertNotIn(foreign, text.lower(), "%s/%s names the other forge" % (kind, name))

    def test_stage_seven_and_the_review_loop_include_the_close_out_instead_of_writing_it(self):
        # The review loop once ended with its own two-command close-out while stage 7 had five.
        for kind in ("gitlab", "github"):
            module = forges.get(kind)
            for name in ("review-loop", "stage7"):
                text = module.fragment(name)
                terminal = text[text.index("Terminal"):]
                self.assertIn("<!-- include: sequence/close-out -->", terminal, "%s/%s" % (kind, name))
                self.assertNotIn("ppl transition done", text, "%s/%s" % (kind, name))

    def test_github_fragments_write_the_json_flag_in_its_equals_form(self):
        github = forges.get("github")
        for name in ("stage6", "stage7", "review-loop"):
            self.assertNotIn("--json ", github.fragment(name), name)

    def test_github_fragments_fetch_the_threads_through_ppl(self):
        # ppl review fetch writes the thread ids as JSON strings, the model builds no JSON
        github = forges.get("github")
        for name in ("stage7", "review-loop"):
            text = " ".join(github.fragment(name).split())
            self.assertIn("`<!-- include: os/ppl --> review fetch --pr <number>`", text, name)
            self.assertNotIn("graphql", text, name)

    def test_github_fragment_commands_are_not_denied(self):
        github = forges.get("github")
        spans = [span for name in ("stage6", "stage7", "review-loop")
                 for span in re.findall(r"`<!-- include: os/gh --> ([^`]+)`",
                                        github.fragment(name))]
        self.assertTrue(spans)
        for span in spans:
            command = "/opt/pin/bin/gh " + span
            hit = [why for p, why in github.denied_bash() if p.search(command)]
            self.assertEqual(hit, [], command)

    def test_union_of_denied_tools(self):
        union = forges.all_denied_tools()
        self.assertIn("mcp__GitLab-MCP__resolve_merge_request_thread", union)
        self.assertIn("mcp__github__merge_pull_request", union)


class TestDoctorChecks(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tmphome.mkdtemp(prefix="pplforge-"))
        self.claude_json = self.dir / ".claude.json"
        self.workspace = self.dir / "ws"
        self.workspace.mkdir()

    def test_gitlab_check_finds_the_server_in_claude_json(self):
        self.claude_json.write_text(json.dumps({"mcpServers": {"GitLab-MCP": {"url": "x"}}}),
                                    encoding="utf-8")
        result = forges.get("gitlab").doctor_check(GITLAB, self.claude_json, self.workspace)
        self.assertTrue(result["ok"], result)

    def test_gitlab_check_finds_the_server_in_workspace_mcp_json(self):
        self.claude_json.write_text("{}", encoding="utf-8")
        (self.workspace / ".mcp.json").write_text(
            json.dumps({"mcpServers": {"GitLab-MCP": {"url": "x"}}}), encoding="utf-8")
        result = forges.get("gitlab").doctor_check(GITLAB, self.claude_json, self.workspace)
        self.assertTrue(result["ok"], result)

    def test_gitlab_check_fails_when_absent_or_unreadable(self):
        self.claude_json.write_text("{not json", encoding="utf-8")
        result = forges.get("gitlab").doctor_check(GITLAB, self.claude_json, self.workspace)
        self.assertFalse(result["ok"])
        self.assertIn("GitLab-MCP", result["detail"])

    def test_gitlab_check_finds_the_server_under_a_project_entry(self):
        self.claude_json.write_text(json.dumps(
            {"projects": {"/some/path": {"mcpServers": {"GitLab-MCP": {"url": "x"}}}}}),
            encoding="utf-8")
        result = forges.get("gitlab").doctor_check(GITLAB, self.claude_json, self.workspace)
        self.assertTrue(result["ok"], result)

    def test_gitlab_check_survives_valid_json_of_the_wrong_shape(self):
        gitlab = forges.get("gitlab")
        for body in ("[]", "null", '"s"', "7", '{"mcpServers": ["a"]}', '{"mcpServers": null}',
                     '{"projects": ["a"]}', '{"projects": {"p": ["a"]}}',
                     '{"projects": {"p": {"mcpServers": "x"}}}'):
            self.claude_json.write_text(body, encoding="utf-8")
            result = gitlab.doctor_check(GITLAB, self.claude_json, self.workspace)
            self.assertFalse(result["ok"], body)
            self.assertIn("GitLab-MCP", result["detail"], body)

    def test_gitlab_check_reports_a_wrong_shape_file_as_unreadable_but_still_uses_the_other(self):
        gitlab = forges.get("gitlab")
        self.claude_json.write_text("[]", encoding="utf-8")
        result = gitlab.doctor_check(GITLAB, self.claude_json, self.workspace)
        self.assertIn("unreadable", result["detail"])
        (self.workspace / ".mcp.json").write_text(
            json.dumps({"mcpServers": {"GitLab-MCP": {"url": "x"}}}), encoding="utf-8")
        self.assertTrue(gitlab.doctor_check(GITLAB, self.claude_json, self.workspace)["ok"])

    def test_github_check_runs_gh_auth_status(self):
        github = forges.get("github")
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            class Done:
                returncode = 0 if argv[1] == "--version" or argv[1:3] == ["auth", "status"] else 1
                stdout = "gh version 2.0.0"
                stderr = ""
            return Done()
        result = github.doctor_check(GITHUB, self.claude_json, self.workspace, runner=fake_run)
        self.assertTrue(result["ok"], result)
        self.assertEqual(calls[0][:2], ["gh", "--version"])
        self.assertEqual(calls[1][:3], ["gh", "auth", "status"])

    def test_github_check_fails_when_gh_is_missing(self):
        def missing(argv, **kwargs):
            raise FileNotFoundError("gh")
        result = forges.get("github").doctor_check(GITHUB, self.claude_json, self.workspace,
                                                   runner=missing)
        self.assertFalse(result["ok"])
        self.assertIn("gh", result["detail"])

    def test_github_check_fails_when_gh_cannot_be_executed(self):
        def denied(argv, **kwargs):
            raise PermissionError("gh")
        result = forges.get("github").doctor_check(GITHUB, self.claude_json, self.workspace,
                                                   runner=denied)
        self.assertFalse(result["ok"])
        self.assertIn("gh", result["detail"])

    def test_github_check_tolerates_blank_version_output(self):
        def blank(argv, **kwargs):
            class Done:
                returncode = 0
                stdout = "  \n"
                stderr = ""
            return Done()
        result = forges.get("github").doctor_check(GITHUB, self.claude_json, self.workspace,
                                                   runner=blank)
        self.assertTrue(result["ok"], result)


if __name__ == "__main__":
    unittest.main()
