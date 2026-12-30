# antline - Design

Status: v1 built and unit-tested. The cage is proven at hook level by `tools/cage_check.py`
(section 14), an end-to-end run against a live tracker, forge and reviewer is the operator's
to make.
Source doctrine: a twelve-chapter text on engineering reliable frameworks around AI agents,
cited below by chapter.

---

## 1. Purpose

Take a tracker task link and drive it through the full development lifecycle to a merge
request (a pull request on GitHub, MR below means either), then monitor reviewer remarks and
answer or fix them until the MR is approved.

The pipeline is the control plane. Models are replaceable components inside it. Every
stage transition is decided by deterministic code against artifacts, not by a model's
account of how well it did [R-FSM-STAGE-GRAPH] [R-DONE-GATE].

Target maturity: L2 (verified pipeline) plus L3 recovery. Not L4.

## 2. Scope

In scope for v1 (maps to book P0 + P1 + the review loop):

- up to the machine's `[lanes] max` tasks at once (3 by default), each in its own lane: a
  Claude Code window that `ppl lane <link>` starts with the run's own worktree, hooks, agents,
  skill and, on a GitHub harness, OS sandbox profile; a harness's own `[lanes] max` (1 by
  default) caps how many of them run its project (5.4)
- spec/task admission, brief compilation, isolated implementation, independent tests,
  deterministic gates, independent verification, MR creation
- durable state, recovery after kill/restart, budgets, parking
- reviewer-remark monitoring loop until approval
- local admin panel: observe every run, pause, resume, stop, destroy (section 9)
- `routing.toml` as the single source of model routing, with the agent definitions generated from it,
  and the provider-agnostic adapter contract frozen (section 10)

Out of scope for v1 (book P2/P3, deferred):

- dependency-matrix-driven planning across many tasks
- mutation testing (Stryker-equivalent) and the critical-tier adversarial verifier
- model eval flywheel and automated routing updates
- adapter *implementations* for non-Claude-Code providers. The contract, the routing config
  and the patch-based enforcement path are built in v1; the API and CLI adapters are written
  when a second provider actually exists.
- a PyPI release: v1 installs from the git repository (pipx or a clone) and `ppl setup` configures one machine

## 3. Authoritative decisions

These were decided by the owner and override any generic doctrine below.

| Decision | Value |
|---|---|
| Autonomous: create branch, commit, push | yes |
| Autonomous: create and update MR | yes |
| Autonomous: reply to reviewer threads | yes |
| Autonomous: resolve reviewer threads | NO. Only the remark author may resolve [R-MCP-RESOLVE-THREAD]. Globally denied by hook [R-MCP-RESOLVE-THREAD]. |
| Autonomous: tracker writes | only after merge is observed, in plain English. No pre-merge tracker writes. |
| Install location | code in a pipx venv or a git checkout, data under `~/.ppl`, each lane's hooks, agents and skill in its own start directory `~/.ppl/lanes/<TASK-ID>/`. Nothing is committed to the project repository. |
| Model routing | frontier on top, rails at the bottom (section 12) |
| Panel `destroy` | always prompts. Owner picks local-only or full cleanup (close MR, delete remote branch) per run, with typed confirmation for the remote half. |
| Panel spawning sessions | NO. The panel queues a resume request; it never starts a Claude session [R-PANEL-NO-SPAWN n/a]. |
| Source egress to third-party providers | default-deny. `allow_source_upload` is an explicit per-provider opt-in. |
| v1 scope | P0 + P1 + review loop + panel + routing config (section 2) |

Consequence: the pipeline terminates on approval, not on merge. Merge is performed by a
human maintainer. The tracker update fires only if and when the pipeline observes the merge.

## 4. Non-goals

- Not a universal framework. The workflow is fixed, and everything project-specific (build
  gates, guard shapes, task key, tracker and forge) lives in a harness (5.6).
- Not autonomous product decisions. Material decisions return to the owner.
- Not a second task registry. The tracker is the business truth; `state.json` is a recoverable
  execution snapshot and nothing more.
- Not measured by unattended run length. Measured by safe accepted changes.

## 5. Architecture

### 5.1 Layout

```
<checkout>/                      the code root, a git clone or the installed package
  bin/ppl                        shim on PATH
  ppl/                           the state machine package (the real controller)
    __main__.py cli.py           CLI entry point
    fsm.py store.py boundary.py budget.py control.py gitfacts.py routing.py run.py
    config.py                    config.toml in the data root: setup state, the claude binary, the default
                                 harness, the machine's lane limit
    lanes.py                     the lane registry (lanes.json under a lock) and the hooks' binding (5.4)
    lane_launch.py               `ppl lane`: start, resume, list and close a task window
    lane_harness.py              the harness commit a lane runs, exported with git archive
    lane_render.py               what a lane's session loads: settings, agents, skill plugin, MCP config
    setup.py                     `ppl setup`, the six-step onboarding wizard
    models.py                    tier models: `ppl models verify` probes and their record
    harness.py                   harness load, validate, add, apply (the default harness), the skill
                                 render and the run snapshot (5.6)
    lessons.py                   a finished run's evidence bundle for ppl-reflector, and the owner's review of its lessons (6.13)
    tomlout.py                   the TOML writer for the files setup rewrites
    schema.py                    brief and verdict field/shape checks (Python, not JSON Schema files)
    refusals.py                  refused role output: the refusal count and its park (6.6)
    forges/                      gitlab.py github.py: denied tools, role tools, skill fragments
    trackers/                    jira.py: tracker read and write tool names per MCP prefix
                                 github_issues.py: GitHub Issues through `gh`, its Bash write check
    panel/server.py              stdlib HTTP server, `ppl serve`
    panel/index.html             single-page dashboard
    studio/                      setup wizard, stack presets, md extraction, harness drafts
    demo/                        `ppl demo`: sandbox.py (throwaway HOME, data root, gh stand-in, a lane),
                                 sample.py (the sample repo and harness), script.py (the 24 steps)
    (no adapters/ package)       out of scope for v1 (section 2): a non-subagent role has no
                                  code path at all, `routing.dispatch` raises `SCHEMA_INVALID`
    _assets/                     the runtime assets the package reads, found by ppl/paths.py
      hooks/ppl_guard.py         PreToolUse cage
      hooks/ppl_dispatch.py      SubagentStart dispatch counter (telemetry only, cannot block - see 12.1)
      hooks/ppl_usage.py         SubagentStop token recorder (telemetry only - see 12.1)
      hooks/ppl_session.py       Stop, SessionEnd and Notification recorder (telemetry only - see "Hook engine" in 5.2)
      skill/                     SKILL.md and references/ skeletons, rendered per harness
      templates/ppl-*.md.body    the fixed body each generated agent definition is rendered around
      defaults/                  config.example.toml, routing.example.toml, harnesses/example-*
      rules.toml                 the rule matrix (5.5)
  tests/                         stdlib unittest suite
  tools/cage_check.py            subprocess-level proof of the guard hook
  docs/DESIGN.md                 this document
~/.ppl/                          the data root (PPL_HOME)
  config.toml                    per-machine settings, written by ppl setup
  routing.toml                   single source of truth: tier -> provider/model, role -> tier/params
  models.json                    which models `ppl models verify` proved, and when
  harnesses/<name>/              one installed harness, a git repository: harness.toml, skill/, templates/
  lanes.json lanes.lock          the lane registry and its writers' lock (5.4)
  lanes/<TASK-ID>/               a lane's start directory, the session's cwd, written by ppl lane only
    harness/<name>/              the harness at the commit the lane runs, exported
    settings.json                the four hooks, each ending in --task <TASK-ID>, and on a GitHub
                                 harness the OS sandbox profile
    agents.json                  the ppl-* agents, passed to claude as --agents
    plugin/skills/pipeline/      the orchestrator skill, the plugin antline, invoked as /antline:pipeline <link>
    mcp.json                     the MCP servers the harness names, copied from ~/.claude.json
    routing.toml                 routing.toml frozen when the lane started
    os_sandbox.json              the guard's facts for the profile (GitHub harness only)
    lane.json                    the worktree, checkout, branch and harness ppl lane made
  scratch/<TASK-ID>/             the run's scratch files (bodies, the reflector's answer)
  lessons/                       pending reflection markers and each harness's proposals (6.13)
  runs/<TASK-ID>/                durable state for one task
    state.json                   written only by ppl
    harness.json                 the harness snapshot `ppl init --harness` froze (5.6)
    control.json                 inbox: written by panel or `ppl control set`
    brief.json
    boundary.json
    baseline.json
    threads.json                 review-remark ledger: thread id -> sha -> {classification, last_note_id} (8, 6.6)
    remote_cleanup.json          (only when a full destroy is queued, 9.3)
    usage.json                   the orchestrator transcripts the usage hook reads, with offsets (12.1)
    evidence/<sha>/<check>.json
    verdicts/<sha>.json          the latest verdict on that sha
    verdicts/<sha>/<n>.json      every verdict recorded on it, n = 1, 2, ... (6.6)
    findings/<finding_id>.json   the findings registry (6.6a)
    parking.json                 (only when parked)
    lessons/bundle/              the evidence bundle ppl-reflector reads after the merge (6.13)
    log.jsonl                    append-only transition log
<repo.worktrees>/<repo>-<TASK-ID>/  the run's worktree on the branch <TASK-ID>-<slug>, made by ppl lane
```

### 5.2 Components

**Orchestrator** - the main Claude Code session of a lane, running the `pipeline` skill of
the plugin `ppl lane` rendered for it (`/antline:pipeline <link>`). Selects the
stage, compiles context, dispatches roles, runs deterministic gates, requests transitions
from `ppl`. It is the only *agent* allowed to perform external mutations (git push, MR
create, MR note, tracker write). It cannot edit code [R-UNROLED-REPO-WRITE] and cannot write `state.json` directly
[R-RUNS-WRITE-PROTECTION].
The one non-agent path to an external mutation is the panel's full-cleanup destroy, which
is an explicit operator action requiring typed confirmation and is executed by `ppl`, not by
a model (section 9.3).

**Role adapters** - the `ppl-*` agents a lane's session gets as `--agents` JSON, kept in
its start directory as `agents.json`, generated by `ppl lane` from the `routing.toml` it
froze and the harness commit it exported. Each declares its `description`, `prompt`,
`tools`, `model`, `effort`, `maxTurns` and `permissionMode`. There is no
`disallowedTools` key and no role-scoped `hooks` key in a generated agent - a role's rights
are the allow-list in `tools` plus the global `PreToolUse` guard, nothing else.
`routing.toml` supplies only the model and its params. The base tool list and description
come from `routing.BASE_TOOLS` in Python, and `routing.role_tools` adds only what the
harness names - the tracker's read tools and the knowledge tools for the briefer, the forge
adapter's review tools - so widening a role past that is a code edit, not a config edit.
No generated role holds a tracker write tool, and a harness that would grant one is refused
at validate and at render, the run tracker's under its own table and every adapter's under its
defaults alike (`trackers.role_write_patterns`) [R-JIRA-NO-ROLE-TOOL]. Subagents
cannot spawn subagents in Claude Code, so the "no recursive
delegation" rule from chapter 5 is enforced by the harness itself
[R-NO-RECURSIVE-DELEGATION n/a]. Section 10 defines the
provider-agnostic contract that lets a role move to a non-Claude model without touching the
workflow.

**Admin panel** - a loopback-only web app (`ppl serve`) that observes every run and issues
pause, resume, stop and destroy through a control file. It reads state and writes
`control.json`, and its stall ticker appends a `stall` event to a run's log for each stall it
announces and starts the notifier processes (6.9a). Section 9.

**State machine (`ppl/`)** - owns lifecycle, leases, budgets, evidence binding, parking
and recovery. Refuses illegal transitions [R-FSM-STAGE-GRAPH]. This is the component that makes the pipeline
engineering rather than prayer.

**Hook engine** - `ppl_guard.py` on `PreToolUse`, which can deny; `ppl_dispatch.py` on
`SubagentStart`, which cannot (12.1) and only counts [R-DISPATCH-HOOK-CANNOT-BLOCK]. Returns stable codes, not prose.
Besides the guard's `deny` events, the hooks append to the bound run's `log.jsonl`:
`ppl_dispatch.py` a `dispatch_start` event (`role`, `agent_id`) for each role it sees start,
`ppl_usage.py` the `usage` events (12.1), and `ppl_session.py`, on `Stop`, `SessionEnd` and
`Notification`, a `session` event with a `kind` of `stop` (`background`, the number of
background tasks still running, and `crons`, the number of session crons, each null when the
payload lacks it), `end` (`reason`) or `notification` (`type`). It prints nothing, decides
nothing, and a lane whose `settings.json` predates it still resumes [R-SESSION-HOOK-CANNOT-BLOCK].
A session event carries a kind and counts, never message text: a reason or a type is kept
only as a plain word of up to 40 lowercase letters and underscores, else null, and the last
assistant message and a notification's message are never logged [R-SESSION-EVENT-NO-TEXT].

**Evidence store** - `runs/<TASK-ID>/evidence/<candidate_sha>/`. Every receipt is bound to
the SHA it was produced on.

**Delivery adapters** - the forge adapter the harness names (`ppl/forges/`: GitLab through
the GitLab MCP server the harness names, or GitHub through `gh`) and the tracker adapter
the harness names (`ppl/trackers/`: Jira through the Atlassian MCP server, or GitHub Issues
through `gh`, where the issue writes are Bash commands that the adapter's `write_denials`
check reads word by word once the shell's quoting is removed, and the GitHub MCP server's
issue write tools match its `mcp_write_regex`).

### 5.3 Roles, routing and boundaries

| Role | Tier | Effort | Writes | Denied |
|---|---|---|---|---|
| orchestrator (main session) | the operator's session | - | state only via `ppl` CLI | Edit/Write on repo code; direct write to `runs/` |
| ppl-briefer | good | high | nothing - it returns the brief as JSON and the controller writes it | every path, it has no write tool |
| ppl-brief-challenger | good | xhigh | nothing - it returns its challenge as JSON, recorded with `ppl brief challenge` | every path, it has no write tool |
| ppl-code-worker | average | high | paths in `boundary.write`, main sources | test sources, the paths the run's test patterns match (the `[tests]` globs its harness snapshot froze, the Java defaults `**/src/test/**`, `**/*Test.java`, `**/*IT.java`, `**/*Tests.java` when absent) [R-ROLE-CODE-WORKER-TESTS] [R-TEST-PATTERNS-FROM-SNAPSHOT], git mutations |
| ppl-test-worker | average | high | test paths only [R-ROLE-TEST-WORKER-MAIN] | main sources for writes [R-ROLE-TEST-WORKER-MAIN]; its own Read/Grep/Glob and Bash reads of them are denied by the guard hook [R-TEST-WORKER-READ-TOOLS] [R-TEST-WORKER-BASH-READS] |
| ppl-verifier | good | xhigh | nothing | Edit, Write, MultiEdit, Bash, all git mutations |
| ppl-review-responder | average | high | nothing | posting directly; it drafts, orchestrator posts |
| ppl-reflector | the briefer's | the briefer's | nothing - it returns lesson proposals as JSON | every path, it has no write tool [R-ROLE-READONLY-NO-WRITE]; a `routing.toml` without `[roles.ppl-reflector]` routes it as a copy of the briefer's entry without `by_risk` |

Rationale for routing: chapter 8. The stronger tier is used where the solution space is wide
(briefing, verification). The `average` tier executes on rails. The subscription window is
the real budget - workers are the token hogs, so they stay on `average`. Which model a tier
names is the operator's choice in `routing.toml`, see `ppl/_assets/defaults/routing.example.toml` and
12.2.

### 5.4 The cage

Prompts explain intent. Hooks decide what is physically possible.

`ppl_guard.py` fires on `PreToolUse`. The registered matcher (README.md "Hooks") is `.*`:
every tool call reaches the hook, and the hook itself decides which names it acts on,
returning nothing for the rest. An explicit tool list is the fragile alternative: a tracker
server registered under a prefix the list does not name, or a read tool it leaves out, is a
denial the hook never sees, and a denial the hook never sees cannot fire, however correct the
code behind it reads [R-GUARD-MATCHER]. So `ppl doctor` judges whatever matcher is registered:
every tool name the cage acts on (`ppl/_assets/hooks/ppl_guard.py:GUARDED_TOOL_NAMES` - the four editing
tools, the three read tools, Bash, Monitor and PowerShell, which the guard reads as Bash
[R-GUARD-SHELL-TOOLS], the forge adapters' denied tools, the tracker write tools
under every default prefix, the agent tools and WebFetch) must be a full regex match of some
registered guard entry's matcher, the names left uncovered are reported per settings file as
`uncovered` under a top-level `matcher` verdict of `ok` or `incomplete`, and `ppl init` refuses
`SCHEMA_INVALID` to create a run while a confirmed registration leaves any of them uncovered
[R-GUARD-MATCHER]. That list holds the default tracker prefixes and the
default forge server names only, so an operator who keeps an explicit matcher and names a
custom tracker prefix or `forge.mcp_server` in the harness covers those names by hand. The
GitHub MCP server's issue writes are not on it: the tracker gate and the role ban match them
under any server name, and many installs have no GitHub MCP server, so `ppl doctor` and
`ppl init` only warn, and refuse nothing, when a registration's matchers cannot pass
`mcp__github__add_issue_comment` (`matcher_warning`) [R-GUARD-MATCHER]. The `.*` that
`ppl setup` registers passes every one of them.

The tracker gate reads its MCP prefixes and write operations from the run's harness snapshot
(5.6). The defaults are the Atlassian server's two registration names, `mcp__atlassian__`
(added by hand) and `mcp__claude_ai_Atlassian_Rovo__` (added through claude.ai), each with its
numbered duplicates (`_2__`, `_3__`), and a harness's `tracker.mcp_prefixes` replaces them
rather than extending them, with a `ppl harness validate` warning when none of the defaults is
kept. The write operations come from the same snapshot, and the adapter's defaults stand in only
when the snapshot is missing or malformed: comment, edit, transition, worklog, create,
`executeWrite`, `executeDestructive`, Confluence page create and update and page comments, graph
context add, covering the names the server has used across builds, so an older or newer
registration is gated. The gate matches the write operations by name under any of those
prefixes (`is_tracker_write_tool`), never an exact tool name under one of them, and denies them
until the run reaches `merge_watch` and `ppl merge observed` has recorded the merged SHA in
`state.mr.merged_sha` [R-JIRA-GATE]. Before the merge every known tracker is shut, whatever
tracker the run names: the gate adds every other tracker's write tools under that adapter's
defaults (`tracker_mcp_write`), so a GitHub Issues run still gates the Atlassian write tools and
a Jira run gates the GitHub MCP server's issue writes under any `mcp__<server>__` prefix
[R-JIRA-GATE]. A tracker written through a CLI waits on the same check (`tracker_gate_denial`):
every CLI adapter's Bash write check (`write_denials`, today GitHub Issues through `gh`) reads
the orchestrator's Bash commands on every run, whatever the run's snapshot holds, and a `gh
issue comment`, an issues write through `gh api` or a GraphQL issue mutation is denied
`OWNER_DECISION` until the merge is recorded, like an MCP write [R-TRACKER-CLI-GATE]. A brace
or a pathname glob in a `gh` call is read as a write too, except a glob inside a word that
opens with a literal, unquoted `--jq=` or `-q=`, which stays the jq flag whatever the shell
makes of it, and each such deny ends with what the check read, so an over-deny says what to
respell [R-TRACKER-CLI-GATE]. The check reads the clock between commands and words, and a
command it has read for longer than `READ_BUDGET_SECONDS` (0.5 s) counts as a write, since a
hook past its own timeout lets the call through [R-TRACKER-CLI-GATE] [R-TRACKER-CLI-NO-ROLE]. A role is
denied a tracker write through a CLI before and after the merge, run or no run, since the
tracker is the orchestrator's [R-TRACKER-CLI-NO-ROLE], and a call to any known tracker's MCP
write tool the same way, the defaults of every adapter and the run's own prefixes alike
(`any_tracker_write_tool`) [R-JIRA-NO-ROLE-TOOL]. On a run in the OS sandbox a
role reaches GitHub through none of a renamed `gh` binary, an API host held in a variable, an
interpreter or a script file: its Bash cannot reach github.com [R-OS-SANDBOX-NETWORK] and
cannot leave the sandbox [R-OS-SANDBOX-ROLE-NO-ESCAPE], and what stays lexical is the
orchestrator's own stage gate [R-TRACKER-CLI-GATE]. A run started with `--no-os-sandbox`, or on
Windows, keeps the old residual: the check reads the command's words, so those shapes are not
seen, and the boundary that would close them is a GitHub credential the role sessions never
hold [R-TRACKER-CLI-GATE]. The hook reads `agent_type` from the stdin
payload (present when the hook fires inside a subagent), loads the `runs/<task>/boundary.json`
of the run its `--task` names, and returns:

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "BOUNDARY_VIOLATION source/ledger/X.java is outside the write boundary for ppl-code-worker"
  }
}
```

The reason string is always `"<CODE> <message>"` - a stable code, a space, then a free-text
message. `<CODE>` is one of the codes in section 13 (`BOUNDARY_VIOLATION` for every cage
denial in this section, `OWNER_DECISION` for a pause/stop/destroy or a tracker write before
`merge_watch` or before the merge is recorded).

**What the hook is scoped by.** Every hook command carries its lane's task as `--task <id>` on
its own command line, which `ppl lane` renders into the lane's settings, so a hook knows its run
from that, never from the payload or a pointer shared by every session [R-LANE-HOOK-BINDING].
Five denials are global and are decided before the bound run is looked up (`ppl_guard.py`'s
`decide()`, before `bound_state()` is called): the denied forge tools and forge Bash commands,
the repo landmines, the `runs/` write protection, a `ppl-*` role invoking a state-changing `ppl`
CLI subcommand of its own, and a `ppl-*` role writing a tracker, through its CLI or a tracker
MCP write tool - all in the table below [R-GUARD-GLOBAL-DENIALS] [R-TRACKER-CLI-NO-ROLE]
[R-JIRA-NO-ROLE-TOOL]. They fire in every session and every directory, lane or no lane. A
session whose hooks carry no `--task` is in no lane: a `ppl-*` role there is denied every other
call, and any other session meets the global denials alone [R-LANE-ROLE-OUTSIDE]. A `--task`
that is malformed, or names a lane the registry does not hold, or a registry the hook cannot
read, fails closed: a role is denied every call, and any other session keeps `Read`, `Glob` and
`Grep` only [R-LANE-HOOK-BINDING]. In a lane session everything else belongs to its run,
whatever the session's cwd: the hooks fire only in the window `ppl lane` started for that run,
so neither the cwd nor the written path has to place the call. Below, and in the rule matrix,
the active run is that bound run. A consequence, and an intended
one (5.3): a write landing inside the run's repo from a session carrying no `agent_type` - the
orchestrator itself - is denied `BOUNDARY_VIOLATION`, because only the two worker roles write
the tree [R-UNROLED-REPO-WRITE]. A session writing paths outside that repo, with no `ppl-*`
role, is not touched by any of this.

Denies, in addition to per-role boundaries, each row naming the rule-matrix id that carries
its deny test [R-DOC-RULE-IDS]. Not everything below is global - the "Scope" column says,
for each row, exactly what `ppl_guard.py` requires before it fires:

| Rule | Reason | Scope |
|---|---|---|
| `git add -A` / `git add .` [R-GIT-ADD-ALL] | git add -A can sweep a live credential into a commit, add explicit paths | global, no run required |
| bare `git stash` / `git stash pop` / `clear` / a `drop` that names no `stash@{N}` [R-GIT-STASH] | stash stack is shared across worktrees and other sessions. The recipe is `push -m <tag>`, `apply <sha>`, then `drop stash@{N}` at the index the entry is re-found at, so an explicit drop is allowed and a bare one, which takes the top entry, likely another session's, is not | global, no run required |
| `git push --force` / `--force-with-lease` / `-f` in any short cluster / a `+` refspec (`+main`, `+HEAD:main`) on shared refs [R-GIT-FORCE-PUSH] | irreversible | global, no run required |
| `git reset --hard` [R-GIT-RESET-HARD] | it discards worker output that has no receipt | global, no run required |
| the forge adapter's denied tools (GitLab and GitHub): resolving a thread [R-MCP-RESOLVE-THREAD], merging [R-MCP-MERGE-MR], approving or submitting a review [R-MCP-APPROVE-MR], taken as the union of both adapters' defaults plus the run's own server name [R-FORGE-DENIALS-FROM-ADAPTER], and the same three under any other server name, as an argument of a wider tool, a raw API or GraphQL call or a `/merge` or `/approve` line in a note | owner rules: only the remark author resolves, the pipeline ends at approval and merge is a human action, the pipeline never approves its own merge request | global, no run required |
| `gh pr merge`, `gh pr review --approve` and a `gh api graphql` call carrying `resolveReviewThread`, as Bash [R-FORGE-GH-NO-APPROVE-MERGE] | the same three owner rules, through the GitHub CLI | global, no run required, whatever forge the run names |
| `glab mr merge` or `accept`, `glab mr approve`, `glab mr note resolve`, `--auto-merge`, a `glab api` call that does one of the three, and the `git push` options that arm auto-merge, as Bash [R-FORGE-GLAB-NO-APPROVE-MERGE] | the same three owner rules, through the GitLab CLI | global, no run required, whatever forge the run names |
| a `git push` that reaches or deletes the default branch, or that does not spell its destination `refs/heads/<branch>` [R-PUSH-DEFAULT-BRANCH] | a push to the default branch is a merge nobody reviewed, and `push.default`, `remote.origin.push` or a symbolic ref can send a short name there | lane session |
| an MCP call that can change a branch on the forge: a file commit, an applied suggestion, a server-side rebase, a deleted or unprotected branch, a raw write [R-LANE-FORGE-BRANCH-WRITE] | such a change is no commit of the run, so no gate, verifier or write boundary sees it | lane session |
| a write under the data root's `runs/` through Edit/Write/MultiEdit/NotebookEdit [R-RUNS-WRITE-PROTECTION], or through a Bash write-shaped construct whose resolved target lands under the runs directory - absolute, `~`, after a `cd`, `pushd` or `popd`, through a `(` subshell or `{` group, behind `env -C` or a wrapper verb (`command`, `builtin`, `exec`, `nohup`, `nice`, `time`, each read by its basename when spelled by a path), with the redirect glued or spaced, relative to the session cwd or through a symlinked alias - or a removal (`rm`, an `rm`-source `mv`/`git mv`, `git rm`, `rsync --delete`) that holds it (`rm -rf ~/.ppl`), or a copy into a directory that places a source's own name on it (`cp -r x/runs ~/.ppl`; a copy into `~` under another name writes beside runs/), or that names the runs directory literally [R-RUNS-BASH-WRITE] | state integrity. Sole carve-out: `control.json`, the panel's inbox (section 9.2), and in the Bash check for the unroled operator session only - a role that rewrote it could lift the operator's pause. An interpreter invocation (`python3 -c "open(path,'w').write(...)"`) or a quoted `sh -c` string models neither shape and is not caught, and a target spelled through a variable (`$HOME/...`) is not resolved, so only a pipeline-scoped session is denied it [R-GUARD-BASH-WRITE-BOUNDARY] - see R-RUNS-BASH-WRITE's residual | global, no run required |
| direct writes to the repo tree by any role whose provider is not a Claude Code subagent [R-APPLY-PATCH-BOUNDARY] | such a provider has no hooks at all to deny anything with; the guarantee is architectural (no direct write path exists for it), backed by `ppl apply-patch`'s separate diff validation (section 10.1) - `ppl_guard.py` makes no check of its own here | not a hook check |
| tracker write tools, of every known tracker whatever tracker the run names, until the run is in `merge_watch` and the merge observed on the forge is recorded with `ppl merge observed` [R-JIRA-GATE] | owner rule: tracker writes only after merge | requires an active run; scoped as described above (the `isolated` broadening included) - **not** global, and not enforced at all when no run is active |
| a Bash command that writes a tracker through its CLI - every CLI adapter's write check, today GitHub Issues through `gh` (an issue write verb, a `gh api` call that writes an issues route, a GraphQL issue mutation) - whatever tracker the run names, until the run is in `merge_watch` and the merge is recorded with `ppl merge observed` [R-TRACKER-CLI-GATE] | owner rule: tracker writes only after merge, through a CLI as through MCP | requires an active run; scoped like the tracker write tools above - **not** global |
| a tracker write, when `agent_type` is one of the roles in `boundary.ROLE_RULES`, before or after the merge: a Bash command that writes a tracker through its CLI [R-TRACKER-CLI-NO-ROLE], or a call to a tracker MCP write tool of any known tracker, every adapter's defaults and the run's own prefixes [R-JIRA-NO-ROLE-TOOL] | the tracker is the orchestrator's, and a worker holding `Bash` could otherwise comment on or close the issue before anyone reviewed the change; issue reads and tracker read tools stay allowed | global, no run required - fires by `agent_type` alone, before `bound_state()` is even looked up |
| every state-changing `ppl` CLI subcommand, when `agent_type` is one of the roles in `boundary.ROLE_RULES` [R-GUARD-PPL-CLI-DENIED] | `ppl-code-worker` and `ppl-test-worker` both hold `Bash`, and none of the write checks above sees a `ppl <command>` invocation - it writes through ppl's own API, not a shell redirect or a tracked path, so a worker driving its own CLI could mark its own blocking finding fixed or open its own done gate. Read-only lookups (`ppl show`, with `--task <id>` and not a positional id, `ppl status`, `ppl doctor`, `ppl metrics`, `ppl findings list`, `ppl control get`, `ppl routing show`, `ppl approval check`, `ppl mr state`, `ppl review pending`) stay allowed | global, no run required - fires by `agent_type` alone, before `bound_state()` is even looked up |
| a write-shaped Bash construct (a redirect - `>`, `>>`, `&>`, `>|`, glued to a word like `echo x>f` or spaced, a `cd`'s own redirect included - `tee`, `sed -i`, `cp`, `mv`, `dd`, `rm`, `touch`, `truncate`, `ln`, `install`, `rsync`, `git rm`/`git mv`/`git checkout <ref> -- <path>`/`git restore`; `patch`, `git apply` and the whole-tree git rewriters fail closed as unnameable) whose target resolves inside the active run's repo [R-GUARD-BASH-WRITE-BOUNDARY] | the structured write boundary (`is_role` / `hits_repo` / `boundary.check_path`) covers Edit/Write/MultiEdit/NotebookEdit only, and both workers hold Bash, so `ppl/_assets/hooks/ppl_guard.py:bash_write_boundary_deny` extracts the target out of every such construct and runs it through the same per-role decision `check_path` makes | active run, any writing role or an unroled session - fires whenever the resolved target lands inside the repo, whatever the session's cwd, mirroring R-UNROLED-REPO-WRITE's own "the target path is the honest question" |

**A command written over lines.** The shell drops a backslash and the newline after it before
it reads a word, so every check reads such a command joined. A backslash that ends a comment or
a line of a here-document joins nothing, so a command that may hold either is checked as
written too, and a refusal of either reading is the decision [R-GUARD-CONTINUED-LINES].

**How the `ppl`-CLI row reads a command.** Every occurrence of the word `ppl` in the command
is scanned, not only the first, and the command denies if ANY of them does not parse into a
known read-only pair - an unparseable occurrence denies rather than defaults to allow, because
a false allow here is a role opening its own gate [R-GUARD-PPL-CLI-DENIED]. A variable (`P=ppl;
$P transition done`), a `bash -c` wrapper or a pipe into `sh` keeps the literal word `ppl`, so
the same scan denies it [R-GUARD-PPL-CLI-DENIED]. Invoking the module directly (`python3 -m
ppl` / `python3 -m ppl.cli` / a bare `ppl.cli` token) is matched exactly like the word `ppl` -
same allowlist, same fail-closed default - because it is a realistic accident (a worker whose
`PATH` lacks `ppl` reaches for `python3 -m` with no intent to evade anything), not because it
closes the class. Quote-splitting (`p''pl`, and by the same reasoning base64 or any other
shell-quoting or encoding trick) is left uncaught on purpose: a lexical matcher cannot win that
arms race, and chasing one instance would buy a longer regex and a false sense of completeness,
not a closed class [R-GUARD-PPL-CLI-DENIED].

**Bash write boundary.** `ppl/_assets/hooks/ppl_guard.py:bash_write_boundary_deny` extracts the target out
of every write-shaped Bash construct `BASH_WRITE_SHAPES` knows how to spot - a redirect (`>`,
`>>`, `>|`, `&>`, `&>>`, the csh-style `>&`, found outside quotes on the raw segment text so a
word-glued form like `echo x>f` is a target and a quoted `>` or a `>(` process substitution is
not, fd dup forms like `2>&1` excluded), `tee`,
`sed -i`, `cp`, `mv`, `dd`'s `of=`, `rm`, `touch`, `truncate`, `ln`, `install`, `rsync`, and
`git rm`/`git mv`/`git checkout <ref> -- <path>`/`git restore` - and runs it through the same
per-role decision the structured tools get, for a role and for an unroled session alike. It
tracks a `cd` across `;`/`&&`/`||`/newline-separated segments, a bare `&` included, whose list
runs in a subshell and gives the cwd back, and across a pipe too, although a pipe stage's cd
does not move the shell (see R-RUNS-BASH-WRITE's residual), so a relative target resolves
against the command's own effective directory, not only the session's launch cwd. Every
occurrence is scanned, not the
first [R-GUARD-BASH-WRITE-BOUNDARY]. The verb is read behind the words that stand in front of a
command: `then`, `do`, `else`, `!` and the other reserved words, a case pattern's `)` and a
function's `f() {`. A `cd` there may run or not, so such a command is judged twice, with every such
`cd` followed and with none, and either refusal stands [R-GUARD-BASH-WRITE-BOUNDARY].
`ln [-s] [-f] target linkname`, `install ... source dest`
and `rsync ... source dest` write their LAST positional argument, exactly like `cp`/`mv` -
checking the first (the symlink's target, or the source being copied) would be a false deny
that reads as coverage while denying the wrong path [R-GUARD-BASH-WRITE-BOUNDARY]. With `-t DIR`
the paths are the sources' names in `DIR`, and a value behind the operands (`-S .bak`) is judged
beside the operand before it, since GNU's tools read an option there and BSD's do not. The write
shapes are proven against the code worker specifically: the test worker's read allowlist
rejects any shape it does not recognise, so a missing write shape would stay hidden behind it
for that role and show only for the role without that extra layer [R-TEST-WORKER-BASH-READS]
[R-GUARD-BASH-WRITE-BOUNDARY].

Unlike the structured-path branch above, landing outside the repo is not itself a violation
here: a role's Bash legitimately writes build logs and rc files outside the repo (the gates
recipe chains `<build> > /tmp/x.log 2>&1; echo $? > /tmp/x.rc`), so this only ever fires for a
target that resolves inside the active run's repo - the same "the target path is the honest
question, not the cwd" principle this section already states for R-UNROLED-REPO-WRITE
[R-GUARD-BASH-WRITE-BOUNDARY]. Fail closed on anything this cannot pin down to a concrete path:
a command substitution anywhere in the command, an ambiguous `sed -i`, `-Ei` or `--in-place` (GNU's
optional attached suffix and BSD's mandatory separate one cannot be told apart lexically), a
`tee`/`cp`/`mv`/`rm`/`touch`/`truncate`/`ln`/`install`/redirect missing its argument, a
single-argument `ln` (linkname implied by cwd and basename rather than named), a relative path
after a `cd` this cannot resolve (`cd`, `pushd` and `popd` are tracked - `popd` on an empty stack
keeps the cwd - a `(` subshell's cd ends at its `)` read outside quotes, and `env -C` moves only
the command env runs, never the shell's redirect, which the shell opens in the pre-cd cwd, and
`env`, `command`, `builtin`, `exec`, `nohup`, `nice` and `time` in front of a verb are taken
off, nested ones too, each read by its basename when spelled by a path, while `sudo` and `xargs`
are not), and `patch`, `git apply` and the whole-tree rewriters
(`merge`, `rebase`, `cherry-pick`, `pull`, `revert`, `clean`), whose paths come from a diff or
a ref rather than the command line [R-GUARD-BASH-WRITE-BOUNDARY]. That fail-closed deny only
fires in a lane session, where every call is the run's whatever its cwd, so a session in no
lane running an ambiguous `sed -i` somewhere else on the machine is not denied merely because
some lane is running [R-GUARD-BASH-WRITE-BOUNDARY]. The unnameable shapes matter more than a
redirect variant usually would: the done gate exempts test paths from its boundary check because the test
worker legitimately writes them, so nothing after the hook catches a code worker that reached a
test source through a shape the hook did not know.

What this still does not close, stated plainly rather than left for the worker to assume from
"a hook denies anything else": an interpreter invocation - `python3 -c
"open('<path>','w').write(...)"`, and the same in any other language a role's Bash can reach -
writes the same path with no redirect, `tee`, `cp`, or any other lexical shape this module
looks for, and is not caught [R-GUARD-BASH-WRITE-BOUNDARY]. This is the same class of gap as
`p''pl` quote-splitting and the test worker's execution channel: a lexical scan of a shell
string cannot close an arbitrary-code channel, and chasing one shape (`python3 -c`) would buy a
longer regex and a false sense of completeness, not a closed class, when `perl -e`, `ruby -e`,
`node -e` and an unbounded number of others reach the identical result
[R-GUARD-BASH-WRITE-BOUNDARY]. Both worker templates and R-RUNS-WRITE-PROTECTION say this rather
than claim a coverage this module does not have [R-GUARD-BASH-WRITE-BOUNDARY]
[R-RUNS-WRITE-PROTECTION].

**What this actually buys**, stated once rather than left to be inferred: this cage catches
shortcuts, not a determined role. Every lexical check in `ppl_guard.py` is a speed bump against
an agent taking the easy path, not a proof no path exists. The lease is a second fence, and a
narrower one: `require_current_generation` (6.9) refuses a write that cannot produce the run's
current generation [R-LEASE-STALE-WRITE], and it guards exactly `ppl brief challenge`, `ppl
evidence add`, `ppl verdict`, `ppl findings add|status|delete`, `ppl review answered` and `ppl
apply-patch`. The other state-changing commands, `ppl transition done` and `ppl stage enter`
among them, take no generation, so against a role driving them the `ppl`-CLI row above is the
only fence, and it is lexical [R-GUARD-PPL-CLI-DENIED].

Post-check as second layer: `ppl transition done` lists the paths that differ between
`base_sha` and HEAD and refuses if one escapes the boundary (6.4 rule 4, with the test-
path exemption stated there) [R-DONE-DIFF-BOUNDARY]. That is the only place the post-check runs in v1 - the earlier
stage transitions do not diff - so during a stage the hook is what catches the modelled
write shapes (the lexical checks above, with the same residual "what this actually buys"
already discloses: an interpreter invocation is not one of them) [R-GUARD-BASH-WRITE-BOUNDARY],
and before the run is closed the terminal gate is what checks the diff against the boundary
on disk [R-DONE-DIFF-BOUNDARY] - itself one of the "six of the seven done conditions read
documents the same session wrote" R-DONE-GATE's own residual admits, so this too is a check
against recorded state, not an independent proof.

**Test-worker read isolation.** The test worker holds the same tools as the code worker, Bash
included, and nothing above constrains a *read*. Two denials close the deliberate and casual
half of that gap, and they are built to two different standards, stated once here rather than
left for a reader to assume:

`Read`, `Grep` and `Glob` arrive as structured tool calls carrying a path argument (or, for
Grep/Glob, none at all - the tool then searches the session's cwd). That half is exact: a
field is read off the payload, not guessed at from text, and an omitted path resolves to the
cwd rather than being treated as "unscoped, therefore allowed" - a search with no resolvable
root is unclassifiable, and unclassifiable denies here exactly as it does everywhere else in
this section [R-TEST-WORKER-READ-TOOLS]. What the worker may read is what it may write: a path
one of the run's test patterns matches, or the very directory a `<prefix>/**` pattern covers -
`tests` under `tests/**`, every `src/test` under `**/src/test/**`, never `pkg/tests` - and a
directory that is merely named `test` or `tests` is not readable unless a pattern says so
[R-TEST-WORKER-READ-TOOLS] [R-TEST-PATTERNS-FROM-SNAPSHOT]. Outside the run's repo it reads its
`brief.json` and the `.log` and `.rc` files of the run's scratch directory, each by its own path,
and any other path there is denied, since the project's own checkout, another lane's worktree, a
saved diff and a session transcript hold the implementation too [R-TEST-WORKER-READ-TOOLS]. A
test-worker path, or a Glob pattern, with a `..` segment is refused outright, and so is a
test-worker write target with one: the guard collapses `..` before a symlink is followed and the
kernel after, so `tests/link/../shop/cart.py` would reach `src/shop/cart.py` through a link in a
test directory [R-TEST-WORKER-READ-TOOLS] [R-ROLE-TEST-WORKER-MAIN]. A link there still leads a
glob or a link-following read (`cat tests/*/cart.py`, `grep -R`) elsewhere. No role can plant
one - `ln` is outside the test worker's Bash and the code worker may not write a test path -
short of the test worker running its own tests or the repository committing it
[R-ROLE-CODE-WORKER-TESTS] [R-TEST-WORKER-READ-TOOLS].

`Bash` is one opaque string, so this half is lexical - and it is an ALLOWLIST, not a
blocklist, because the requirement is that any command shape that cannot be classified is
denied [R-TEST-WORKER-BASH-READS]. A blocklist cannot satisfy that requirement, because an unrecognised command is by
construction unclassified and therefore allowed under a blocklist [R-TEST-WORKER-BASH-READS] -
and naming more verbs would not fix it, since `python3 -c "print(open('x').read())"` alone
subsumes every reader anyone could name, and so does `perl -e`. A blocklist misses every reader
nobody told it about (`nl`, `tac`, `cut`, `od`, `xxd`, `strings`, `more`, `diff`, `git log -p`,
`git blame`, `git cat-file`, a `while read ... < file` redirect) without any new trick.

The allowlist: the whole command is split into segments (`;`, `&&`, `||`, `|`, newline), and
every segment must match one of a small set of shapes this role is derived to need, or the
whole command denies [R-TEST-WORKER-BASH-READS]. The shapes: the build shapes the run's harness
snapshot declares, matched token by token with flags and goals in whichever order the recipe
puts them [R-GUARD-SHAPES-FROM-SNAPSHOT]; the `echo` the recipe's own `; echo $? > <file>`
exit-code idiom depends on (echo never reads a file itself, so any invocation of it is
allowed, not only that exact shape); `git status`, `git add` of test paths only, and `git
commit`; `ls`; and reading a test source with `cat`/`head`/`tail`/`grep`/`rg`
[R-TEST-WORKER-BASH-READS]. `sed`, `awk` and `less` are not on that list: a sed script reads
(`r`), writes (`w`) and runs (GNU `e`) files, awk's `getline` reads any file, and less runs
`LESSOPEN` preprocessors and opens another file on `+:e`. Each read verb takes only the options
the guard classifies, read getopt-style (bundled, glued, or in the next word), and none whose
value names a file - `grep -f`/`--file`/`--exclude-from`, `rg -f`/`--file`/`--ignore-file` -
so a pattern comes only from `-e` or the first positional and every other operand is a path the
guard judges; any other option denies, because `grep` is GNU, BSD or
ugrep depending on the machine and the unlisted options include ones that read a file (ugrep
`--config`) or run a program (ugrep `--filter`, rg `--pre`) [R-TEST-WORKER-BASH-READS]. An
export, or a build shape's env prefix, of `IFS`, `GREP_OPTIONS` or `RIPGREP_CONFIG_PATH`
denies too, since each changes what an allowed command reads [R-TEST-WORKER-BASH-READS].

A read verb with no path operand is not assumed to be filtering a pipe. `rg` is recursive by
default with no path operand at all, and `grep -r`/`-R`/`--recursive` (bundled or not - `-rn`
counts) defaults to the cwd, and neither reads stdin, piped or not. So the classifier first
asks whether the verb is a tree-read regardless of an operand - `rg` always is, `grep` is
whenever a recursive flag is present - and only answers "yes, it is filtering a pipe" for the
remaining verbs when a real `|` fed the segment, never merely because the path list came up
empty [R-TEST-WORKER-BASH-READS].

`git diff` and
`git show` are not in the allowlist at all, not even restricted to a test pathspec - the role
has no documented need for either, and keeping a restricted form was still more surface than
derived. A command substitution (`$(`, a backtick) anywhere in the raw string denies the
whole command before any segment is even classified: it is the one construct that could
smuggle an unrelated read inside an otherwise-allowed shape's own argument (a module name, a
commit message, a file argument) [R-TEST-WORKER-BASH-READS]. A parenthesis outside quotes denies
its segment wherever it stands, a redirect's target and an assignment's value included, since zsh
runs the command inside a `=( )` and inside a glob's `(e:...:)`, and no shape needs one
[R-TEST-WORKER-BASH-READS]. A read or `git add` path is judged as written, so a path the shell would rewrite before opening it is unclassifiable and denies,
naming the expansion: a brace (`tests/{x,../src/a.py}` matches `tests/**` and reads `src/`), a
parenthesis (a pattern group, or a zsh glob qualifier that can run code), `$` or a backtick, a
leading `=` or `~user`, a `..` segment, and a glob segment starting with `.` or `[`, which can
match `.` or `..` [R-TEST-WORKER-BASH-READS]. A plain glob such as `tests/*.py` stays allowed, since
whatever it expands to sits where it says - unless a symlink already in a test directory points
elsewhere, which this lexical check cannot see [R-TEST-WORKER-BASH-READS]. Every other word after
a read verb - the pattern, an option, its value - is checked as well, since its expansion
becomes operands the guard never judged (`grep {x,../src/a.py} tests/x.py` reads `src/`): a `$`
or a backtick denies even quoted, as double quotes still expand it, and a brace, a group, a glob
or a leading `~` or `=` denies when unquoted, read off the guard's own quote mask, so
`grep 'foo.*bar'` and `grep '{a,b}'` stay allowed [R-TEST-WORKER-BASH-READS].

Conservative deny is the deliberate direction throughout: a false deny costs one clarifying
round, a false allow silently hands the test worker the one thing its independence depends on
not seeing. What this still does not chase, named rather than quietly patched over (the same
call as for `p''pl` quote-splitting): `bash -c '...'` denies via a leftover
unbalanced quote making the tokenizer raise on the wrapped segment, not by recognising the
wrapper - a false deny in the accepted direction, since it also denies a `bash -c` wrapping an
otherwise-allowed read of a real test source [R-TEST-WORKER-BASH-READS]. A shell input
redirect (`< file`) has no
dedicated handling and happens to deny in every shape checked, which is incidental to the
classifier rather than a designed protection [R-TEST-WORKER-BASH-READS].

Two channels stay open on purpose. First, `ppl` assembles no dispatch payload on the v1
subagent path - the orchestrator composes the prompt itself - and the dispatch is checked only
lexically. The guard hook sees the orchestrator's Agent tool call before the subagent exists
and denies a `ppl-test-worker` dispatch whose prompt carries patch syntax, or two or more lines
the implementation added since `base_sha` that the brief does not carry
[R-TEST-WORKER-DISPATCH-LEAK]. The same content in other words passes
[R-TEST-WORKER-NO-DIFF n/a]. Second, and this is the one that cannot be closed while
the worker still has to run its own tests, a compiler error names the offending method, a
stack trace names classes, a failing assertion prints the actual value, and the build's own
output carries all of that back through the same Bash call the worker used to invoke it - no
hook filters a tool result after the fact [R-TEST-WORKER-EXECUTION-CHANNEL n/a]. What this
delivers is narrower than sealed isolation: it removes deliberate and casual lookup, and
leaves that execution-shaped channel open, because closing it is not possible without
stopping the worker from verifying its own tests at all [R-TEST-WORKER-EXECUTION-CHANNEL n/a].

**The code-worker mirror, decided.** `ppl-code-worker` is not given the matching read
restriction. Doctrine's "the implementation worker does not touch tests" is about *writes* -
one agent writing both the code and the test that checks it is the profanation the two-worker
split exists to prevent. A worker reading the tests it must satisfy while it implements is
ordinary TDD, not that failure mode: the property under protection is the test's independence
from the implementation, not the reverse, and the code worker already sees the tests' content
regardless the moment it runs them, so denying its reads would buy nothing structural
[R-CODE-WORKER-READS-UNRESTRICTED n/a].

Worktree isolation is used for change isolation, not as a security sandbox. Stated
explicitly so nobody mistakes convenience for protection.

**Per-lane resources.** A worktree separates files and nothing else. It gives each lane its
own working tree and its own `git status`, and that is the whole of what it gives: not a test
database, not a port, not a temp directory, not a queue, not object storage. A typical
project's local development environment makes the shared surface concrete: one database, one
object store, one message broker, a fixed set of ports, all shared across every worktree on
the machine, and integration tests that use Testcontainers bind host Docker resources the same
way, against the same shared daemon. Two lanes running integration tests at the same time, in
two worktrees, would collide on all of the above: the same schema, the same bucket names, the
same broker, the same bound ports. So the limit that matters is the harness's own:
`harness.toml` `[lanes] max`, an integer from 1 to 9 and 1 when absent, is how many lanes of
that harness run at once, beside the machine's `config.toml` `[lanes] max` (1 to 9, 3 when
absent), and `ppl lane` refuses `BUSY` at either limit, naming the lanes that hold the slots,
before it makes a branch, a worktree or a start directory [R-LANE-RESOURCE-ISOLATION]. A
harness raises its limit only when its gates separate what they share: the lane number
reaches its gate commands and `[env]` values as `<lane>` when `ppl lane` renders the skill
(`PORT = "80<lane>"` gives lane 2 the port 802), and the session as `PPL_LANE`. No code
checks that they do, and lanes of two harnesses share whatever their projects share
[R-LANE-RESOURCE-ISOLATION].

**A run belongs to its lane.** `ppl init` runs in the session `ppl lane` started for the task,
which `PPL_TASK` or the cwd binds, and refuses outside it; the run takes the lane's worktree as
its repo [R-LANE-INIT-INSIDE] and the harness the lane exported [R-INIT-HARNESS-APPLIED]. The
`isolated` flag and the `runs/ACTIVE` pointer are gone: every call of a lane session is its
run's, so the tracker-write gate (9.2) and the operator pause (9.2) reach the unroled main
session (the orchestrator, which carries no `agent_type`) from any cwd, and a session in no
lane meets neither [R-LANE-HOOK-BINDING]. A `ppl` command without `--task` takes its run from
`PPL_TASK`, else from the lane whose start directory or worktree holds its cwd.

**The `os_sandboxed` flag.** On a harness that reaches GitHub, `ppl init` also requires
that this session runs inside Claude Code's OS sandbox with GitHub denied
(`doctor.os_sandbox_facts()` reports `"on"`), with the profile in the lane's `settings.json`
equal to the one its `os_sandbox.json` records and nothing in a settings source the lane
session loads undoing it, and that the guard is registered in the lane's `settings.json`
alone, and refuses with `SCHEMA_INVALID` naming the first failing fact
otherwise [R-OS-SANDBOX-INIT-REQUIRED]. `--no-os-sandbox` skips the check. The run records
`os_sandboxed` true or false (false for a harness that does not need the profile), the card
shows `OS sandbox: on|off` for a run whose frozen harness needs it, the panel row carries the
field, and `ppl metrics` warns `OS_SANDBOX_OFF` for a GitHub run that started without it.

**Leaving the OS sandbox.** A pipeline command reaches GitHub only outside Claude Code's OS
sandbox, which takes `dangerouslyDisableSandbox: true` on the Bash call, so the guard decides
who may set it (`ppl/escape.py`), first and before any other check
[R-OS-SANDBOX-ROLE-NO-ESCAPE]. A ppl-* role is denied from the call and its `agent_type`
alone, before any file is read, run or no run [R-OS-SANDBOX-ROLE-NO-ESCAPE]. A call of any other
tool whose input carries the flag is decided the same way, never passed as unflagged
[R-OS-SANDBOX-ROLE-NO-ESCAPE]. While
the session's guard facts exist (in a lane, the `os_sandbox.json` `ppl lane` rendered into its
start directory) or the session is bound to a run, every flagged call is the pipeline's
whatever its `cwd`, since a `cwd` and the run's recorded repo are both in a role's reach: any
other subagent, or a call carrying an `agent_id`, is denied, and the unroled session always
meets the shape check [R-OS-SANDBOX-ROLE-NO-ESCAPE] [R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. With
neither, a flagged call goes on to the guard's other checks. The unroled orchestrator leaves
the sandbox only for one plain command, with no separator, redirect, subshell, group, glob,
expansion, comment, newline or leading assignment outside single quotes and nothing zsh reads
otherwise than a POSIX shell, whose `argv0` is spelled exactly as a binary `ppl lane` pinned
in the lane's `os_sandbox.json`, in a shape from the guard's table
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. For gh that table holds `issue view` and `issue comment`,
`pr create`, `pr view`, `pr checks` and `pr close`, `api user`, a review reply and `auth
status`, each naming the harness's own repository, with any body file a plain file directly
in the run's scratch directory [R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. For ppl it holds `tracker
fetch --task` for the active run, `review fetch --pr <n>`, `doctor --forge`, `lane close`,
bare or naming the active run, and the two lessons shapes, which write `PPL_HOME/lessons`
outside every lane's write scope: bare `lessons pending`, which claims the pending markers
stamped with the lane's harness, and `lessons record --task <T> --file <scratch>/<lane
task>/lessons-<T>.json`, where `T` is the lane's own run or one whose marker the lane claimed;
nothing may set `PPL_TASK` or wrap `ppl` in front of either [R-OS-SANDBOX-ORCHESTRATOR-SHAPE].
For git (`ppl/escape_git.py`) every shape starts with
the fixed `-c` words of `escape_git.PINNED_CONFIG`, in this order and as its only `-c` words:
`core.hooksPath=/dev/null`, `core.sshCommand=ssh`, an empty `credential.helper` and
`core.askPass`, `protocol.ext.allow`, `protocol.file.allow` and `protocol.allow` `never`,
`protocol.ssh.allow=always`, `protocol.git.allow=never`, `push.gpgSign=false`, an empty
`gpg.program` and `core.alternateRefsCommand`, `core.fsmonitor=false`, `gc.auto=0` and
`maintenance.auto=false`, each after its own `-c` (`<pinned -c>` below)
[R-OS-SANDBOX-GIT-CONFIG]. It holds `<pinned -c> -C <checkout> fetch --no-recurse-submodules
origin <default branch>`, word for word ppl's allow entry, so no submodule is fetched with its
own config, and, in the run's repo, `<pinned -c> -C <repo> push --no-verify --no-follow-tags
--no-recurse-submodules [-u] origin refs/heads/<branch>:refs/heads/<branch>` or the same
three words then `origin --delete refs/heads/<branch>`, the branch being the one git reports
HEAD on, never the default branch, and a plain name with no `/`, `:` or `+`
[R-OS-SANDBOX-GIT-CONFIG]. The qualified refspec pins the destination ref, and the command line
switches tags and submodules off whatever the operator's global config, which the guard cannot
read, says [R-OS-SANDBOX-GIT-CONFIG]. The pinned `-c` words win over a local config a role
rewrites between the guard's check and the call for every key known to run a program at
fetch or push time, and leave ssh the one transport, so an https remote is refused under the
profile, fetch included: give the checkout an ssh remote [R-OS-SANDBOX-GIT-CONFIG]. A
redirect to another ssh host still sends the content there with the operator's key, as the
rule's residual says, until fetch and push run through a gitdir ppl owns.
Before it lets one through the guard runs the pinned git on that repository, each call held
to 0.2 s, and denies unless its local and worktree config set only keys that run nothing,
with no include, and give the remote one url, the forge repo on github.com
[R-OS-SANDBOX-GIT-CONFIG]. Both gh and ppl run only from a `cwd` that is the lane's start
directory or lies under it, which the profile write-denies, and outside every write-scope
entry, so neither loads a repo a role wrote: being outside the write scope alone is not
enough, since a temp directory is sandbox-writable and in no entry
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. An
allowed ppl command trusts no run file a role can write: `ppl tracker fetch` and `ppl review
fetch` take their repository from `os_sandbox.json`, with no git run in the run's repo, and
refuse a run snapshot that names another, and refuse with `EXTERNAL_BLOCKED` to write or append
through a run directory or a log that is a link or has a second hard link
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. `ppl review fetch` also refuses with `EXTERNAL_BLOCKED` a
pull request with more than one page (100) of review threads, whose later threads would read
as unresolved [R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. A command the check
lets through still meets the tracker gate and the forge denials below it
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE] [R-TRACKER-CLI-GATE]. Where the guard cannot decide a
flagged call it denies it: an internal error, a non-string `agent_type`, an unreadable
`os_sandbox.json` or run state, a lane the registry cannot confirm, or a missing
`os_sandbox.json` while a run is active, the facts cases saying that `ppl lane` renders the
facts and naming the owner's restart of the lane, or, for a run whose harness snapshot needs
no profile, telling the orchestrator to run the command without the flag
[R-OS-SANDBOX-FAIL-CLOSED]. Run files are opened without blocking and read only when regular, so a FIFO a role leaves in `runs/` is refused
rather than holding the hook past its timeout, which would deny nothing
[R-OS-SANDBOX-FAIL-CLOSED]. The hook and `ppl/escape.py` also read no run file or facts file
over 1 MiB (`store.HOOK_READ_LIMIT`), so a huge sparse file a role leaves there is refused
unread, and the role's GitHub MCP, WebFetch and edit-tool checks are decided before any run
file is read [R-OS-SANDBOX-FAIL-CLOSED] [R-OS-SANDBOX-PROTECTED-PATHS].

**The edit allowlist.** Edit tools run outside the OS sandbox, so the profile does not confine
them. While the session's guard facts exist every session the guard sees is in scope, and an
edit tool writes only inside the facts' `write_scope` and Claude Code's own `~/.claude/projects`
and `~/.claude/plans`, and never under a `deny_write` entry even inside an allowed root
(`ppl/escape_paths.py`) [R-OS-SANDBOX-PROTECTED-PATHS]. A path with leading or trailing
JavaScript whitespace or a control character is denied, and the rest is resolved right before the
call [R-OS-SANDBOX-PROTECTED-PATHS]. While an OS sandbox profile is applied no guarded session
can therefore edit ppl's own source, `~/.claude` outside projects and plans, or a file outside the
write scope with an edit tool [R-OS-SANDBOX-PROTECTED-PATHS]. The profile write-denies the same
protected paths to sandboxed Bash, so the deny wins over a write grant from any settings source,
though how Seatbelt holds an entry that names a file is unverified until the live rehearsal,
and `ppl harness validate` refuses an `[os_sandbox] allow_write` entry that is or holds the
home directory or a protected path [R-OS-SANDBOX-PROTECTED-PATHS]. `ppl doctor` lists another
settings file's write grant over a protected path, and any unix socket allowance, under
`os_sandbox.undoing`. It also lists, as `foreign_bash_hooks`, every other `PreToolUse` hook
whose matcher may pass Bash (a missing, empty or `*` matcher, one a search finds in `Bash`, and
one that does not compile), from the settings sources the lane session loads (its
`settings.json`, its start directory's `.claude/settings.local.json` and the managed settings)
and each enabled plugin's `hooks/hooks.json`, by the command's first word or script name, or the
interpreter alone for inline code, never its arguments: one that rewrites a
call with `updatedInput` may keep or drop `dangerouslyDisableSandbox`, which is unverified, so
`ppl init` warns on a GitHub run that they should be removed or disabled for pipeline sessions
[R-OS-SANDBOX-INIT-REQUIRED]. Without the facts the allowlist stands aside and the older path
rules apply. An MCP server runs outside the OS sandbox and is not
checked here, so a harness should name no file-writing one: `ppl lane` copies the servers
the harness names from `~/.claude.json` into the lane's `mcp.json`, and the session loads
those alone [R-OS-SANDBOX-PROTECTED-PATHS]. A role's call to a GitHub MCP tool is denied
[R-FORGE-GH-MCP-NO-ROLE], and so is its WebFetch of a github.com URL [R-WEBFETCH-GITHUB-NO-ROLE].

**Where the guard is registered.** A lane's hooks come from the `settings.json` `ppl lane`
renders into its start directory and carry that run on their own command line
[R-LANE-HOOK-BINDING], and the payload's session identity stays unchecked
[R-ISOLATION-SESSION-IDENTITY n/a]. The lane's session starts with `--setting-sources local`,
which keeps the Claude home's `settings.json` and a project `settings.json` out of it, so in a
lane `ppl doctor` reads the two settings sources the session does load: the lane's
`settings.json` (`"local"`) and its start directory's `.claude/settings.local.json`
(`"start_local"`), a file `ppl lane` does not write. It reports the guard there as `"local"`,
`"start_local"`, `"both"`, `"none"`, or `"unknown"` (a settings file exists but could not be
read or parsed), the second side's unreadable file making the whole `"unknown"`. Outside a lane
`ppl doctor` checks the machine alone: the setup steps, the models, the default harness with
its forge and tracker checks, and the Claude Code binary. `ppl init` refuses `SCHEMA_INVALID` a
lane whose `settings.json` cannot be read, registers no guard or registers one whose command
line does not end in `--task <the task>` [R-LANE-INIT-INSIDE], and reads the lane's two sources
for the matcher [R-GUARD-MATCHER] and the hook's shape [R-DOCTOR-HOOK-SHAPE].

Two blind spots of that report: `PPL_CLAUDE_HOME` fully substitutes for `~/.claude` when set
in the environment, which is a deliberate test seam (the suite uses it to stay out of the real
settings), so a stray value of that variable in a real invocation makes `ppl doctor` and `ppl
lane` read an unrelated, likely-empty directory in place of `~/.claude` and the
`~/.claude.json` beside it, where `ppl lane` then finds none of the harness's MCP servers.
And `doctor._has_guard` matches the
literal substring `ppl_guard.py` in a hook's `command`, so a different checkout's guard hook,
at a different path on the same machine, reads as this one's. Every call of a lane session is
its run's, and still an unroled session's ordinary file write outside the run's repo is
untouched [R-UNROLED-REPO-WRITE].

### 5.5 The rule matrix

A document that claims enforcement drifts from the code silently: prose and code move apart
and nothing mechanical notices, so a claim that the dispatch cap holds at stage boundaries, or
that `ppl apply-patch` validates every worker patch, reads true long after it stopped being
true. `ppl/_assets/rules.toml` and `tests/test_rule_matrix.py` exist to make that drift fail the suite. The
matrix is deliberately not a document - a document would drift the same way.

`ppl/_assets/rules.toml` carries one row per rule: its `statement`, what `scope` it applies to, the
`event` that fires it, whether `enforcement` is `blocking`, `soft` or `n/a`, the
`hook_or_check` that performs it, a `deny_test` proving the refusal, an `allow_test` proving
the legitimate case still passes, an `owner`, and the `residual`. `ppl/rules.py` loads and
validates it. The test asserts, and the assertions are the point: a `blocking` row must name
a deny test that exists, whose body carries the rule id, and whose body actually asserts a
refusal - a rule id in a comment proves nothing; an `n/a` row must carry a residual; every
claim sentence in the scanned documents must name a row; every marker, in a claim sentence or
not, must resolve to a row; a citation of an `n/a` row must disclose it in the marker; a
`blocking` or `soft` row must name a check that is really in the tree; and every entry in the
guard's three deny tables must map to a `blocking` row - the single `BASH_WRITE_SHAPES` regex
is checked to exist, not swept [R-DOC-RULE-IDS]
[R-MATRIX-GUARD-SELF-DESCRIBING]. A row pointing at a test that does not exist, or at a test
that does not know which rule it proves, is the same family of lie as a document claiming a
check nothing performs. An `allow_test` is only checked to exist - it is not required to name
its rule.

The scanned documents are this one, `README.md` and every file of the skill rendered for
both example harnesses, `example-maven` and `example-generic`: `SKILL.md`, the one that
matters most since the orchestrator reads it at runtime, and every `references/*` file it
reads on demand, forge and harness fragments included as rendered.

A claim sentence is one containing any of these words, matched case-insensitively:

```
enforced  enforces  denies  denied  refuses  refused  rejected  cannot  impossible  must not
may not  may only  only ... may  never  prevents  stops  binds  ensures  guarantee
```

Such a sentence names its row with a trailing marker placed inside the sentence, before its
final period, and a citation of a row that enforces nothing says so in the marker itself
[R-DOC-RULE-IDS]:

```
... is denied `BOUNDARY_VIOLATION` [R-UNROLED-REPO-WRITE].
... a paraphrase in the dispatch prompt is not detected [R-TEST-WORKER-NO-DIFF n/a].
```

The marker was chosen over matching the row's `statement` text, which would break on any
rewording, and over a separate index section, which is a second document free to drift from
the first. The ` n/a` disclosure exists because a marker alone made a claim look covered
while citing a row that admits the thing was not built, and because it puts a later
downgrade in the diff of the document, not only in the diff of the table. A table row is one
unit and carries its id in the first column; a table header names columns and claims nothing.

Three enforcement values, and the distance between them is the whole point. `blocking` means
code refuses the action [R-DOC-RULE-IDS]. `soft` means code notices, warns or filters and the
action still goes through. `n/a` means nothing here enforces it - and an `n/a` row must say
which kind it is, because "there is nothing to build here" (`PROPERTY:`) and "this is needed
and was never built" (`GAP:`) read identically otherwise, which is exactly how a real hole
passes for a normal exception [R-DOC-RULE-IDS].

What the matrix does not catch, stated plainly so nobody reads more into a green suite than
is in it:

- The claim-word list is finite. A claim phrased without any of those words - "`ppl
  apply-patch` validates every patch", say - is seen by nothing: the sentence scan only
  looks for those words, and the check-exists assertion iterates rows, not sentences, so it
  covers that class only for a claim someone already wrote a row for
  [R-DOC-KEYWORD-FREE-CLAIM n/a].
- A marker proves a row exists, not that it is the right row. A claim citing a plausible but
  wrong row passes.
- The table is seeded from the scanned documents and the design's rule families, not
  from a sweep of the code, so a new refusal added to `ppl` with no row is noticed by nothing
  [R-MATRIX-SCOPE n/a].
- The opposite motion - relabelling a rule the code still enforces as `n/a`, inventing a
  residual for it and correcting the counts below - is caught for the guard's three deny
  tables and nowhere else [R-MATRIX-DISOWNED-RULE n/a].
- A deny test is checked for a refusal *shape*, and that is a heuristic over the text of a
  test, not a proof that the test exercises its rule. The rule id may be named in a comment,
  because saying which rule a test enforces is prose; the refusal is looked for in the code
  only, with comments and docstrings stripped, because prose cannot prove one
  [R-DOC-RULE-IDS]. That split is
  load-bearing - without it, a body whose comment line happens to contain "unknown" passes
  the check while asserting nothing - but even with it, this

  ```
  # rule: R-GIT-ADD-ALL
  self.assertIsNotNone(decide(payload(None, "Bash", {"command": "ls"})))
  ```

  asserts a refusal of something, and nothing checks it is the refusal the row describes
  [R-DOC-RULE-IDS].

As of this commit the table carries 218 rows: 168 `blocking`, 24 `soft` and 26 `n/a`. Of the
`n/a` rows, 15 are `GAP:` - a rule this design names and no code performs - and 11 are
`PROPERTY:`. The gaps are the honest output of the matrix: a lane session resumed by hand
without the lane flags having no guard at all, the stage 6 preconditions being unchecked
before the push, the session identity a lane's hooks leave unproven (5.4), the
harness gate recipes of section 11, the three blind spots the matrix has as GAP rows
of its own, a foreign finding's owner not actually being notified (6.6a), the dollar budget
being spent before a dispatch, whose
cost is known only after it, so the cap is checked at the next stage boundary instead (12.1),
and six rules only prose or a convention holds: the content of a tracker write, the panel's
own state writes, the studio's write surface, the briefer returning `SPEC_GAP` instead of
inventing, the baseline suite finishing before implementation starts, and the keys inside a
provider's `params`.
These counts are read back out of `ppl/_assets/rules.toml` by the suite, so this paragraph cannot drift
from the table it describes [R-DOC-RULE-IDS].

### 5.6 Harness

A harness is everything project-specific, kept outside the project repository in an installed
directory `~/.ppl/harnesses/<name>/`: `harness.toml` (repo path and default branch, task key
pattern and URL template, `[tracker]`, `[forge]`, `[tests]`, `[knowledge]`, `[env]`, the `[[gate]]` build
recipes and the `[[guard.shape]]` command shapes), `skill/` fragments and `templates/` role
overlays. Two examples ship in `ppl/_assets/defaults/harnesses/`: `example-maven` (GitLab, Maven gates) and
`example-generic` (GitHub, make gates). `ppl harness add` installs one from a directory or a
git URL, `ppl harness validate` checks it.

`[tracker] kind` is `jira` or `github-issues`, and `ppl/trackers/` holds one adapter per kind.
`jira` is read and written through the Atlassian MCP server and takes `mcp_prefixes`,
`write_operations` and `read_tools`. `github-issues` goes through `gh` and takes `repo`
(owner/name, required, so validation runs no git) and `task_prefix` (capital letters or digits,
default `GH`, task keys read `GH-123`). Each adapter also exports `task_defaults(table)`, the
`[task]` key pattern and URL a table implies, and `doctor_check(table)`: Jira is not probed, and
GitHub Issues runs `gh auth status` then `gh issue list -R <repo> -L 1`, 20 s each. `ppl setup`
asks for the tracker in the forge step (a GitHub forge suggests `github-issues`, GitLab suggests
`jira`, a non-interactive run without an answer keeps the harness's own), proposes `repo` from
`git remote get-url origin`, writes the new kind's table and `task_defaults` on a change, and fails
the step when the check fails. `ppl doctor` reports the same check as `tracker` next to `forge`.
The studio's draft carries `trackers`, a `{tracker, task}` table per kind, and its kind select swaps
`[tracker]` and `[task]` alone, keeping an edited table per kind so a swap back loses nothing. A
`github-issues` offer without a GitHub remote has no `repo`: the form's check reports it and the
draft installs once it is filled.

`[tests] sources` lists the globs that name the project's test files, one glob per alternative
(`glob_match` has no brace expansion). A harness with no `[tests]` table means the Java defaults
(`boundary.TEST_PATTERNS`), and `harness.snapshot` always freezes the list into the run as
`tests.sources`. Validation refuses an empty or non-string list, braces (asking for one glob per
alternative), character classes, backslashes and a leading `!` (read literally), an absolute,
`./`, `..` or empty segment and a trailing `/` (they match nothing repo-relative, which would
hand the tests to the code worker), and any glob matching a path of `boundary.PRODUCT_PROBES`
[R-HARNESS-TEST-GLOBS-SANE].

The run reads that frozen list, never the live harness: the guard hook, the done gate and `ppl
apply-patch` split test sources from product code by the run's test patterns, the
`tests.sources` of `runs/<task>/harness.json`, and a snapshot with no `tests` key or no file at
all means the Java defaults, so a run started before `[tests]` existed keeps its behavior
[R-TEST-PATTERNS-FROM-SNAPSHOT]. A snapshot that cannot be read or parsed, a link or any other
non-regular file at that path (`ppl` never writes one there), or a `tests` table that is
malformed or names a glob validation refuses, is not read as "no test sources", which would
hand every test to the code
worker: the guard denies `OWNER_DECISION` each write of `ppl-code-worker` and `ppl-test-worker`
inside the repo and each `ppl-test-worker` dispatch, the test worker's reads find no test path
and deny `BOUNDARY_VIOLATION` naming the snapshot, `ppl transition done` carries a blocker naming
the harness snapshot, and `ppl apply-patch` refuses `OWNER_DECISION`, all in one wording
(`boundary.unknown_patterns_reason`) [R-TEST-PATTERNS-FROM-SNAPSHOT]. No
`ppl` command rewrites a snapshot, so the owner restores it or re-inits the run. The split is by
path, so tests inside product files (Rust `#[cfg(test)]`, doctests) are not split.

`memory.toml` holds the harness's lessons: entries of a role, a cue, a lesson of at most 300
characters each, the evidence they came from, how often reflection proposed them and a status
(`format = 1`, one `[[entry]]` table per lesson). The file belongs to one harness, and a lesson
reaches another harness only when the owner copies it by hand. A harness holds 12 active entries per role at most, and
`harness.load` reads the file, so a harness whose `memory.toml` is invalid is invalid
[R-MEMORY-CAP]. Cue and lesson are stored as the clean one-line text `memory.clean` returns, not
as markdown, because lesson text is data and not instructions.

`ppl lane` renders the active entries of a role as a "Lessons from earlier runs" section
after that role's project notes, and the orchestrator's as the same section at the end of the
skill. Cue and lesson are cleaned again at render, so a hand-edited file puts no heading, comment
or include marker into a prompt [R-MEMORY-TEXT-CLEANED]. `ppl init` freezes the entries active at
that moment into `harness.json` as `memory`, so an entry accepted later is not in that run's
snapshot [R-LESSONS-PAST-ONLY n/a]. A lane renders its agents and skill, lessons included, from
the harness commit `ppl lane` exported, and `ppl lane` refuses while the installed checkout has
uncommitted changes, so a `memory.toml` edit reaches no run until it is committed
[R-MEMORY-APPLIED]. A lesson is prompt text and grants nothing, the
guard never reads it [R-MEMORY-NEVER-GRANTS n/a].

`ppl harness validate [--json]` runs `harness.verify`, the check the studio runs on a draft or a
saved harness file, and prints its `{errors, warnings}` [R-STUDIO-SAME-VALIDATION]. Every load of
a harness refuses `HARNESS_INVALID` one with no `[[gate]]` named `focused-tests`, or whose
`focused-tests` command does not carry `<test_class>`, since `ppl transition done` wants a pass
receipt under that name [R-HARNESS-FOCUSED-TESTS-REQUIRED]. It also refuses a table or key
`harness.KNOWN_KEYS` does not list (`[env]` keys stay free), naming the nearest known one, a gate
placeholder other than `<test_class>`, `<worktree>`, `<TASK-ID>`, `<SHA>` and `<GENERATION>`
that neither `skill/gates.md` nor `skill/extra-gates.md` names outside a verbatim copy of a gate
command (example-maven's `<module>` is named in its `gates.md`, an echo of the command such as the
studio's generated `gates.md` vouches for nothing), and a `templates/*.part` for a role that is not one of the seven
[R-HARNESS-UNKNOWN-KEY]. Any other file under `skill/` or `templates/` is a warning, as is a
`knowledge.skills` name not found under `~/.claude/skills` (a plugin skill lives elsewhere), and
a focused-tests command no `[[guard.shape]]` lets the test worker run.
`harness.verify` and `ppl harness apply` refuse a rendered `SKILL.md`, a rendered skill file
under `references/` or an agent file over its hard cap, three times the largest file of its kind
the shipped examples rendered when the caps were measured (`harness.SKILL_MEASURED_BYTES`,
`harness.REFERENCE_MEASURED_BYTES`, `harness.AGENT_MEASURED_BYTES`), and `harness.verify` warns
over 1.5 times that [R-HARNESS-SIZE-CAP]. Every harness fragment renders into a reference, so a
fragment that grows one past its cap is refused there [R-HARNESS-SIZE-CAP].
`SKILL_MEASURED_BYTES` predates the split by stage below, and the budgets that keep the shipped
skill small are tests: on both examples `tests/test_skill_contract.py` holds the rendered
`SKILL.md` to at most 14,000 bytes and each stage reference to at most 10,000 bytes.

`ppl lane` renders the agents and the orchestrator skill into the lane's start directory, from
the harness commit it exported, so nothing is rendered ahead of a run. `ppl harness apply
<name>` checks a harness, as `ppl harness validate` does and at its commit, and records it in
`config.toml` `[harness] active` as the default harness, the one `ppl lane` runs when it is
given no `--harness` and no installed harness's `[repo] path` holds the cwd; it writes nothing
else. The skill is rendered from the `ppl/_assets/skill/` skeletons plus the
forge and harness fragments, carries a generated notice, and the render refuses while any
include marker is unresolved [R-SKILL-GENERATED]. The harness fragments are `skill/gates.md`,
`skill/extra-gates.md`, `skill/baseline.md` and `skill/tracker-close.md`, the last one the
note the orchestrator writes to the tracker after the merge (default: a short comment saying
what was done and how to check it). A fragment's `<default-branch>` is replaced with
`repo.default_branch` at render time, and `<worktree>`, `<TASK-ID>`, `<SHA>` and
`<GENERATION>` stay as written for the orchestrator to fill in at run time.

`SKILL.md` is read whole on every invocation, so it keeps what every stage needs: the exit
codes, "Always start here" (recovery, the lease, `--from`, reading `ppl doctor`), a stage map
naming each stage's reference, the operator commands and the hard rules. Each stage's procedure
is its own `references/stage-<n>-<name>.md`, read when the run enters that stage, and what a
`ppl doctor` result other than `local` means is in `references/guard-hook.md`.
`run.STAGE_REFERENCES` maps each stage of `fsm.STAGES` but `parking` and `escalation` to its
reference, and `ppl stage enter <s>` prints `Before anything in this stage, read
references/stage-<n>-<name>.md` as its last line, after the stage and the generation.

A command sequence the skill states in more than one place is data in `ppl/sequences.py`: the
stage 7 close-out (`ppl review approved --sha <SHA>`, `ppl approval check`, `ppl stage enter
closure`, `ppl transition done`, `ppl stage enter merge_watch`), what is left of it in
`closure` before and after `ppl transition done`, and the after-merge record (`ppl merge
observed`). A `<!-- include: sequence/<name> -->` marker renders one in a skeleton or in a
forge fragment, and a forge fragment may carry no other marker [R-SKILL-GENERATED], so stage 7
and the review loop state the same close-out. `tests/test_skill_contract.py` walks every
sequence through the real CLI from the stage and lifecycle status it starts in, with git and
the done gate's evidence checks stubbed and a recorded baseline and accepted challenge on the
run, so a step the stage graph or a status precondition refuses fails the suite
[R-FSM-STAGE-GRAPH] [R-DONE-FROM-CLOSURE] [R-MERGE-WATCH-AFTER-DONE]. The closure entry check
reads the same stubbed evidence checks, which report no blocker unless a walk passes one
[R-CLOSURE-ONLY-WHEN-DONE-PASSES]. The same module reads
every rendered file of both example skills and fails on a `ppl` command or subcommand word
the parser does not have, and on a `ppl stage enter <s>` naming no stage of `fsm.STAGES`. It
also derives, by the same walk forward from a new run (every stage entry the CLI accepts and
`ppl transition done`), the lifecycle statuses a run can be in at each stage: `closure` is
the one with two, `in_progress` and `done`. A "from `<stage>`, run ..." instruction is walked
from each of them, or from the one status it names ("from `closure` with status `done`"), and
the suite fails when the CLI refuses a step from any of them, when the named status is not
one the stage can have, or when a stage's status-specific instructions leave one of its
statuses without an instruction [R-FSM-STAGE-GRAPH] [R-FSM-LIFECYCLE].

`ppl init` refuses `SETUP_INCOMPLETE` while
`ppl setup` has not recorded the models step (waived by `--skip-model-check`), the harness step
and the apply step as done [R-INIT-SETUP-COMPLETE]. A
harness added and applied by hand does not count as done, and the refusal names the `ppl
setup` step to run. It loads the harness its lane exported, never the installed one, and
refuses a `--harness` naming another [R-INIT-HARNESS-APPLIED], and refuses a task id that does
not match the harness's `task.key_pattern` [R-INIT-TASK-KEY-PATTERN].

`ppl init --harness` freezes the slice the cage enforces - `[task]`, `[tracker]`, `[forge]` and
the `[[guard.shape]]` rows - into `runs/<task>/harness.json`, and the hook reads that snapshot,
never the live harness, so an edit to the harness mid-run cannot widen what the cage allows
[R-GUARD-SHAPES-FROM-SNAPSHOT]. A test worker's build command must match one of the snapshot's
shapes token by token - argv0 exactly, every required flag with its value regex, exactly one
declared goal when `one_goal_of` is non-empty, any other token against `free_args` - or it is denied
[R-GUARD-SHAPES-FROM-SNAPSHOT]. A missing or unreadable snapshot yields zero shapes, so every
build command is denied rather than allowed by default [R-GUARD-SNAPSHOT-FAIL-CLOSED]. The
denied forge tools are the union of both adapters' defaults plus the snapshot adapter's names
under its configured server name, so a renamed server never un-denies a default name
[R-FORGE-DENIALS-FROM-ADAPTER]. `gh pr merge`, `gh pr review --approve` and a `gh api graphql`
call resolving a review thread are denied as Bash for every session, whatever forge the run
names [R-FORGE-GH-NO-APPROVE-MERGE]. `ppl-review-responder` holds Bash only under the GitHub
forge, as an allowlist of the adapter's read shapes, and under GitLab every Bash call it makes
is denied [R-REVIEW-RESPONDER-BASH-SHAPES].

The hook's own failure modes are decided the same way. When `decide()` raises, the call is
denied for any role in `boundary.ROLE_RULES` (all seven generated roles)
[R-GUARD-INTERNAL-ERROR-DENIES-ROLES]. Outside a lane it is
allowed for an unroled session, so a hook defect cannot lock the operator out of unrelated
work; in a lane, whose hook commands carry `--task`, an unroled session keeps only Read, Glob
and Grep, and a call the hook cannot read as a JSON object is refused
[R-GUARD-INTERNAL-ERROR-DENIES-ROLES]. In a lane the guard also gives its decision a
3.0 s deadline, inside the 5 s hook timeout, and a decision that outruns it is refused the same
way [R-GUARD-INTERNAL-ERROR-DENIES-ROLES]. A guard that never gets to decide, because it cannot
start, dies or is timed out, blocks the call too: its entry in the lane's settings carries
`"onFailure": "block"`, which Claude Code reads from 2.1.295 on, while an older one allows the
call [R-GUARD-INTERNAL-ERROR-DENIES-ROLES]. A call that asks to
run outside the OS sandbox is the exception: it is denied whoever makes it
[R-OS-SANDBOX-FAIL-CLOSED]. A role's Bash command
longer than 4096 characters is denied before any pattern runs, so a padded command cannot
outlast the hook's timeout [R-GUARD-ROLE-COMMAND-LENGTH]. In a lane session, every deny the guard returns is
also appended to the bound run's `log.jsonl` as a `deny` event with the role, the tool, the code and
the first 200 characters of the target, best effort, so a failed append never changes the
decision [R-GUARD-DENIAL-LOGGED]. The hook writes and flushes the decision before it appends,
skips a `log.jsonl` that is there but is not a regular file (a FIFO would block the append
until a reader appeared), and does not log the deny of the doctor's own probe below
[R-GUARD-DENIAL-LOGGED]. Every hook needs Python 3.11, and
`ppl lane` writes the interpreter that runs it into every hook entry of the lane's `settings.json`. Under an older
interpreter each hook reads the payload before importing anything from `ppl`, denies a call
whose `agent_type` starts with `ppl-`, and the guard in a lane every other call but Read, Glob
and Grep, writes one stderr line naming the version it found and
exits 0, where it used to die on import and leave every call allowed [R-GUARD-PYTHON-FLOOR].
`ppl doctor` runs every registered guard command once on an unroled Read of `/dev/null`,
marked with the session_id `ppl-doctor-hook-probe`, and
reports `hook_runs: false`, with the first stderr line and the remedy, the owner starting the
lane again from a terminal outside it (`ppl destroy --scope local --task <id>`, then `ppl lane
<link>`), when one does not exit 0 with an empty stderr. Before it runs a guard command it asks that command's interpreter for its version and
reports one older than 3.11 the same way (past `env` and its options to the program it runs). Per settings file it also reports `dispatch_hook:
registered|missing`, `usage_hook: registered|missing` and `hook_shape: ok|<problem>` for the guard,
dispatch and usage entries, read from the file and not run: `type` must be `"command"`, a `timeout` must be there, the interpreter must
be an absolute path to an executable file and the hook script an absolute path to a file. `ppl
init` refuses `SCHEMA_INVALID` while a guard entry has such a problem (of another type it never
fires), points at `ppl doctor` for the interpreter's version, and warns when a guard is
registered but the dispatch hook is missing or malformed, since the dispatch cap then counts
only the spends recorded by hand, or the usage hook is, since no tokens are then recorded, and
when a registered hook script is not under this install's `paths.root()/hooks` (a clone or an
older install left behind keeps running its own copy) [R-DOCTOR-HOOK-SHAPE].

For a GitHub forge or tracker, `ppl lane` also writes the OS sandbox profile into the lane's
`settings.json`: a `sandbox` block that denies
github.com and every subdomain to each sandboxed Bash command, the lane's write scope (5.7), a
denyWrite of the lane's start directory, the pins' directories, every path the edit allowlist
protects and the checkout's shared `.git` parts, a denyRead of
gh's config, git's credential store, `.netrc` and `~/.ssh` (`[os_sandbox] allow_ssh_read = true`
keeps `~/.ssh` readable for a build that needs ssh), and the `permissions.allow` entries for
nine read-only commands on the pinned `gh`, `git` and `ppl` paths [R-OS-SANDBOX-NETWORK]. A
`GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN` or `GITHUB_ENTERPRISE_TOKEN` in the session's
environment, or any variable whose value starts like a GitHub token (`ghp_`, `gho_`, `ghu_`,
`ghs_`, `ghr_`, `github_pat_`), reaches every sandboxed command, so `ppl doctor` and `ppl init`
name the variable, not its value. Content a role
writes, commits and scratch bodies, is published by the orchestrator unread, and the macOS
keychain stays readable from the sandbox unless the live rehearsal shows otherwise
[R-OS-SANDBOX-NETWORK]. It records the block and the entries it wrote, with the guard's facts
(the start directory as the workspace, checkout, worktree, default branch, repositories,
scratch root, pins, `write_scope`, the profile's `deny_write`), in the lane's `os_sandbox.json`.
`ppl lane`, `ppl harness apply` and `ppl setup` run from a terminal outside every lane, not
from a pipeline session: a lane's profile write-denies ppl's config, harnesses, the lane
registry and the start directories, which they write [R-OS-SANDBOX-PROTECTED-PATHS]. Under the
profile the rendered skill keeps the orchestrator's session in the start directory its gh
and ppl calls run from: stage 1 runs git with `-C`, and each gate recipe changes into the
worktree in a subshell, `(cd <worktree> && <gate>)`.
The lane's `settings.json` is written whole when the lane starts, and a harness that needs no
profile gets the hooks alone and no facts file.

### 5.7 Lanes

A lane is one task's Claude Code window and what ppl made for it: a registry slot, a worktree
on its own branch, and a start directory holding everything the session loads. Up to the
machine's `config.toml` `[lanes] max` lanes run at once (1 to 9, 3 when absent), and up to a
harness's own `harness.toml` `[lanes] max` of that harness (1 to 9, 1 when absent)
[R-LANE-RESOURCE-ISOLATION]. The registry is `PPL_HOME/lanes.json`: per lane its number, task,
harness and harness commit, the checkout and its default branch, the worktree, the start
directory, the session id and the claude process id. Its writers take `PPL_HOME/lanes.lock`, and the hooks read it
without the lock, since every writer replaces the file whole.

**Starting one.** `ppl lane <link or TASK-ID>`, run in a terminal:

1. Ends with `OWNER_DECISION` while `runs/ACTIVE`, the pointer of the ppl before lanes, names a
   run whose `state.json` exists and whose merge is not recorded, naming `ppl destroy --scope
   local --task <id>`: a lane cannot finish that run, so it is finished before the upgrade, or
   destroyed [R-LANE-LEGACY-RUN]. It ends with `BUDGET_EXHAUSTED` once the machine has spent
   `[budgets] usd_max_per_day` since local midnight [R-BUDGET-USD-PER-DAY].
2. Picks the harness: `--harness`, else the installed one whose `[repo] path` holds the cwd,
   else the default one `ppl harness apply` recorded.
3. Takes the harness's commit, origin's default branch after a fetch or the local `HEAD`
   without an origin, and refuses `OWNER_DECISION` while the installed checkout has uncommitted
   changes [R-MEMORY-APPLIED]. It exports that commit with `git archive` into a staging
   directory and renders everything below from the export.
4. Reads the task id from the link by the harness's `task.url_template`, or takes a bare id
   that matches `task.key_pattern`.
5. Claims the lowest free lane number, refusing `BUSY` at either limit
   [R-LANE-RESOURCE-ISOLATION].
6. Makes the branch `<TASK-ID>-<slug>` (`--slug`, `work` by default) and the worktree
   `<repo.worktrees>/<repo name>-<TASK-ID>` from a fresh default branch, origin's after a fetch
   or the local one, once the checkout's local config passes its check
   [R-LANE-LAUNCH-GIT-CONFIG]. A branch or a worktree path that already exists ends the call
   with `ILLEGAL_TRANSITION` naming the command that removes it, and so does a start directory
   an earlier lane of the task left, so the undo never deletes work the call did not make
   [R-LANE-LAUNCH-NO-CLOBBER].
7. Moves the export into the start directory `PPL_HOME/lanes/<TASK-ID>/`, makes
   `runs/<TASK-ID>`, `labels/<TASK-ID>` and `scratch/<TASK-ID>`, records the worktree, checkout, branch and harness
   in `lane.json`, and renders `settings.json`, `agents.json`, the skill plugin, `mcp.json`,
   the frozen `routing.toml` and, on a GitHub harness, `os_sandbox.json` (5.1, 5.6). The agents
   JSON may be at most 122,880 bytes, under Linux's 131,072-byte limit on one argument, else
   the call ends with `SCHEMA_INVALID` naming the largest role. `mcp.json` copies the servers
   the harness names from the operator's `~/.claude.json` only (the user-scope entries, and the
   local-scope entry of the checkout): the forge's server must be there, and one of the
   tracker's prefixes; a server reachable only as a claude.ai connector is not in that file,
   and the call ends with `SETUP_INCOMPLETE` saying to add it with `claude mcp add --scope
   user`. A project's own `.mcp.json` and settings files are never copied into the lane, since
   whoever commits to the project would otherwise choose what the session starts outside the
   OS sandbox [R-LANE-PROJECT-MCP-NOT-COPIED].
8. Runs claude in the start directory with the run's own flags and nothing else, adding
   `PPL_LANE`, `PPL_TASK` and an absolute `PPL_HOME` to the environment it inherits:

   ```
   <claude binary> --session-id <uuid> --setting-sources local --settings <start>/settings.json
     --agents <agents JSON> --plugin-dir <start>/plugin --strict-mcp-config
     --mcp-config <start>/mcp.json --add-dir <worktree> --permission-mode acceptEdits
     -n <TASK-ID> "/antline:pipeline <link>"
   ```

   With `[stall] keep_awake = true` on macOS the line is run under `caffeinate -i`, which keeps
   the machine from idle sleep until claude exits, and so is the line of `ppl lane resume`.
   `--risk <tier>` records the run's risk tier in the lane's registry entry for `ppl init` to
   take (12.3).

   `--no-exec` prints `{argv, env, cwd}` instead, `env` holding only what ppl adds. A failure
   after the export, a missing claude binary included, undoes newest first exactly what the
   call made (the slot, the start directory, the run directories, the worktree, the branch)
   and names the cause.

`--setting-sources local` keeps the Claude home's `settings.json` and a project's settings
out of the session, so the operator's own hooks do not run there, and `--strict-mcp-config`
keeps every MCP server but the lane's out. `acceptEdits` takes in edits under the session's
cwd, so the start directory is protected whole [R-LANE-START-DIR-PROTECTED].

**Around a running lane.** `ppl lane list [--json]` prints every lane, its stage, whether its
window is open (the recorded claude process exists) and the `ppl lane resume <TASK-ID>` that
reopens it; resume starts the session again with `--resume <uuid>` and the same files, no new
slot and no new render. It refuses `SETUP_INCOMPLETE` first while a hook entry of the lane's
`settings.json` names an interpreter or a script that is gone, or an interpreter older than
3.11, since Claude Code allows every call whose hook cannot start, and `ppl doctor` in the lane
lists the same under `lane_hooks` [R-GUARD-PYTHON-FLOOR]. A session resumed by hand with `claude --resume` and without the lane
flags has no guard, no OS sandbox and no ppl agents [R-LANE-BARE-RESUME n/a]. A slot is freed
by `ppl lane close`, which the stage-8 skill runs, or by `ppl destroy --scope local`. Close
frees the slot only once `state.json` records the merge and no reflection marker of the run is
pending, and keeps the start directory and the worktree for destroy; it trusts the recorded
merge, which the lane's own sandbox can write, so a forged merge frees a slot early
[R-LANE-RESOURCE-ISOLATION]. Local destroy removes the session's own cwd and worktree, so in a
lane it is the owner's step, run in a terminal outside the lane, after the orchestrator has
done the remote half of a full destroy; under the profile the session cannot run it, inside the
sandbox or out [R-LANE-CROSS-WRITE] [R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. It takes the worktree,
checkout and branch from the registry entry, else from `lane.json`, never from `state.json`,
which the lane's sandbox can write [R-LANE-CROSS-WRITE].

**Between lanes.** A session bound to a lane writes no other lane's worktree and no project
checkout outside its own worktree, and runs no `git worktree` but `list` [R-LANE-CROSS-WRITE];
writes no lane's start directory, `PPL_HOME/lanes` or the registry
[R-LANE-START-DIR-PROTECTED]; drives no other lane's run through `ppl` [R-LANE-CROSS-TASK]; and
writes neither the checkout's shared `.git/config`, `.git/hooks` and `.git/info` nor another
lane's git dir [R-LANE-SHARED-GIT-DIR]; pushes to no default branch and spells every push's
destination in full [R-PUSH-DEFAULT-BRANCH]; and changes no branch through a forge's MCP server
[R-LANE-FORGE-BRANCH-WRITE]. The guard's Bash half of each is lexical, so protect the default
branch on the forge as well. The boundary
for a harness with the OS sandbox profile is the profile's write scope, which holds only the
lane's own `runs/<TASK-ID>`, `scratch/<TASK-ID>` and `labels/<TASK-ID>`, of the checkout's
`.git` only `objects`, `refs`, `logs` and the lane's own `worktrees/<id>`, its own worktree and
the harness's `[os_sandbox] allow_write`: never the checkout's working tree, another lane's run
or worktree, another task's labels, the run archive or the registry [R-LANE-CROSS-WRITE]. A harness with no profile
has the guard alone. Under that scope a git that rewrites `.git/packed-refs` (deleting a packed
branch, `git pack-refs`), gc and maintenance, git-lfs, submodules, rerere and any git config
write fail in a lane, and automatic gc and maintenance fail quietly: the owner's live rehearsal
is still to show how often a run needs one [R-LANE-CROSS-WRITE]. The shared `objects`, `refs`
and `logs` stay writable to every lane on the checkout, so a lane's sandbox can still move
another lane's branch, or delete or corrupt the object store and with it every lane's unpushed
commits and the checkout's own history; a later plan gives each lane a clone that borrows the
checkout's objects through alternates, which leaves the checkout's `.git` read-only to every
lane [R-LANE-CROSS-WRITE]. The `ppl` commands a lane runs
inside the sandbox write only its own run's files, `ppl label` its own task's labels, which
`ppl lane` makes with the run's directories; `ppl lane close` and
the two lessons commands leave it as pinned orchestrator shapes (5.4)
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE].

## 6. State machine

### 6.1 Vocabulary

```
task lifecycle:  planned -> ready -> in_progress -> done
                                  \-> blocked
                                  \-> failed

run stages:      admission -> baseline -> briefing -> implementation -> tests
                 -> gates -> verification -> mr -> review -> closure
                 closure -> merge_watch (optional tail, see 8)
                 any -> parking
                 any -> escalation
```

The task reaches `done` when the MR is approved on the current head SHA - that is the
owner-defined end of the pipeline. The close-out runs `review -> closure`, `ppl transition
done`, then `closure -> merge_watch`, and `ppl transition done` refuses in any stage but
`closure`, so a run cannot end with stage `review` and status `done` [R-DONE-FROM-CLOSURE].
`ppl stage enter closure` itself refuses with `ILLEGAL_TRANSITION`, naming the done gate's
blockers, while `ppl transition done` would refuse on the current head, since `closure` has
no edge back to rework: a run that still needs it stays in `review`, where re-entering
Stage 3 is legal [R-CLOSURE-ONLY-WHEN-DONE-PASSES].
`ppl stage enter merge_watch` in turn refuses until the status is `done`, since
`merge_watch` has no way back to `closure` [R-MERGE-WATCH-AFTER-DONE].
`merge_watch` is an optional low-frequency tail that exists only to observe the human merge
and fire the post-merge tracker update. It cannot change the lifecycle
[R-MERGE-WATCH-TERMINAL].

Task lifecycle is the only business truth. The run stage explains where the orchestrator
stopped and does not become a second registry.

### 6.2 Transition ownership

- orchestrator selects the task and takes the lease
- roles produce artifacts; no role may declare its own work done
- the verifier produces a verdict but does not close the task
- `ppl` binds the verdict to the candidate SHA [R-DONE-SHA-BINDING] and performs the terminal transition
- recovery reconciles facts but makes no lifecycle decision on its own
- resuming from parking DOES restore the lifecycle status it needs, though: `ppl stage
  enter <resume_stage>` moves `status` from `blocked` back to `in_progress` when the run
  is leaving the "parking" stage, so a parked-then-resumed run can still reach `done`
  [R-PARK-RESUME-RESTORES-LIFECYCLE]. Without it, `_LIFECYCLE_EDGES["blocked"]` (6.1) has
  no edge to `done` at all, and nothing else in the documented flow ever moves status back
  to `in_progress` - a run parked for any reason (a BLOCKED verdict, `ppl escalate`, a
  watchdog `TIMED_OUT`, an operator stop) stayed stuck at `blocked` forever. A run parked
  before it ever reached `in_progress` (still `planned`) is untouched by this - it takes
  the ordinary planned -> ready -> in_progress path baseline entry already handles.
- `_FORWARD["parking"]` and `_FORWARD["escalation"]` (6.1) are `set(STAGES) - {merge_watch}`
  for entering either stage from anywhere, on purpose - but a run LEAVING parking or
  escalation may only enter the one stage it was actually in when it parked or escalated,
  never any other real stage [R-PARK-RESUME-EXACT]. `ppl/fsm.py` stays a pure stage graph
  unaware of any one run's history and still accepts every real stage as a target from
  either one - `ppl/run.py:stage_enter` is the layer that narrows it, reading `resume_stage`
  from `parking.json` (or, for escalation, the `escalation_resume_stage` field `stage_enter`
  itself stamps on the way in) the same way `control.enforce` layers the pause gate on top
  of `fsm.check_stage` rather than folding it into the graph. A missing or untrustworthy
  record refuses every target rather than silently allowing one [R-PARK-RESUME-EXACT] -
  a parked run does not get to skip implementation, tests and
  verification just because something wrote to disk incorrectly.

The lease is a counter, not a lock file, for the same reason 5.4 declines a real lock on the
guard-hook registration check: a stale lock surviving a crashed hook is worse than an
imprecise counter. `ppl stage enter` mints a fresh `attempt_id` and reports the run's current
`lease_generation`; a worker captures that generation and must hand it back, unchanged, as
`--generation` on every `ppl evidence add`, `ppl verdict record`, `ppl review answered` and
`ppl apply-patch` call. `ppl recover` bumps the generation, and so does the watchdog (6.9)
the moment it parks a run for `TIMED_OUT` - nothing else does - so a worker that timed out,
was replaced, and only then comes back to write is refused with `ILLEGAL_TRANSITION`
[R-LEASE-STALE-WRITE]: it is still holding the generation `ppl recover` or the watchdog
left behind. A worker that instead re-reads its generation from `ppl show --json` after that
call would read the new value and pass - the fence only catches an attempt that
writes with the value it captured earlier, which is the design's premise (a returning
timed-out worker still carries what it had), not a gap in it.

### 6.3 `ppl` CLI surface

```
ppl --version                    # prints `antline <version>`
ppl demo [--keep]                # one issue through the real CLI and guard, offline, in a throwaway
                                 # sandbox, with stand-ins for the agents and gh. --keep leaves it
ppl setup [<step> ...]           # the onboarding wizard: paths, claude (the Claude Code binary, and
                                 # what an older ppl wrote into its workspace taken back), models,
                                 # harness, forge, apply - every step skippable and re-runnable
ppl harness validate|list|show|add|apply [<name>] [--source <directory or git url>] [--json]
                                 # add installs a harness, a plain directory committed as a new git
                                 # repository; apply checks it at its commit and makes it the default
                                 # harness of ppl lane, rendering nothing; validate --json prints
                                 # {errors, warnings} as the studio shows them
ppl lane <link or TASK-ID> [--harness <name>] [--slug <slug>] [--no-exec]
                                 # start a task window (5.7): claim a slot, export the harness at
                                 # its commit, make the worktree on <TASK-ID>-<slug> (slug default
                                 # work), render the start directory and exec claude there. The
                                 # harness defaults to the installed one whose [repo] path holds
                                 # the cwd, else the default one. --no-exec prints {argv, env, cwd}
ppl lane resume <TASK-ID> [--no-exec]
                                 # the lane's session again, with the flags it started with
ppl lane list [--json]           # every lane: number, task, harness, stage, whether its window
                                 # is open, and the resume command
ppl lane close [<TASK-ID> | --task <TASK-ID>]
                                 # frees the slot of a merged run whose reflection is not pending;
                                 # the start directory and the worktree stay for ppl destroy
ppl models verify|status         # probe the tier models, show what is verified and when
ppl init <TASK_ID> --tracker-url <url> [--harness <name>] [--repo <path>]
         [--os-sandbox | --no-os-sandbox] [--risk low|normal|high] [--skip-model-check]
                                 # runs only inside the task's lane [R-LANE-INIT-INSIDE]: the run
                                 # takes the lane's worktree and the harness it exported, so a
                                 # --repo or --harness naming another is refused SCHEMA_INVALID.
                                 # Refuses SETUP_INCOMPLETE until ppl setup finished models,
                                 # harness and apply [R-INIT-SETUP-COMPLETE], and
                                 # MODELS_UNVERIFIED while a routed model is unverified or stale,
                                 # unless --skip-model-check [R-INIT-MODELS-VERIFIED]
ppl status                       # founder status card, human language
ppl show --json                  # full state, machine readable
ppl stage enter <stage>          # validates legal transition and budget, the parser takes
                                 # only a stage of fsm.STAGES, prints the stage, the
                                 # generation and the stage's skill reference
ppl brief set <file> --from <role>
                                 # schema-validated, binds spec_revision. --from names the
                                 # role whose output a call records: a role from routing or
                                 # orchestrator, counted for refusals (6.6). brief set|
                                 # challenge, verdict record and findings add take it every
                                 # time, evidence add defaults to orchestrator
ppl tracker fetch [--task]       # CLI tracker only (GitHub Issues): gh reads the issue, its parent
                                 # and sub-issues into runs/<task>/tracker/issue.json and issue.md,
                                 # and the revision (updatedAt) is recorded. A failed gh call
                                 # (401, 403, 5xx, timeout, no gh) is EXTERNAL_BLOCKED with nothing
                                 # written, a 404 on a link endpoint records "unavailable". ppl brief
                                 # set is refused ILLEGAL_TRANSITION for a CLI tracker until this
                                 # ran [R-TRACKER-FETCH-PROVENANCE]
ppl boundary set <file>          # write/forbid lists; write must be non-empty and must not
                                 # contain "**" [R-BOUNDARY-SET-NO-WILDCARD]. A glob in both
                                 # lists and any other key are refused [R-BOUNDARY-SET-DISJOINT]
ppl baseline record <file>       # base_sha + known failures
ppl evidence add --check <name> --result pass|fail [--sha <sha>] --log <path> --rc <file>
                                  --generation <n> [--from <role>]
                                 # --sha defaults to git rev-parse HEAD in the run's repo;
                                 # --generation is the lease generation the caller captured
                                 # from `ppl stage enter` or `ppl recover` (6.2)
ppl verdict record <file> --generation <n> --from <role>
                                 # must carry candidate_sha and acceptance map
ppl transition <done|blocked|failed>   # done only in stage closure
ppl park --blocker <CODE> --safe-next "<action>" [--unsafe-to-repeat "<action>"]
ppl escalate --code <CODE> --question "<text>"
ppl budget spend <dispatch|retry|usd>
ppl approval check               # compares approved SHA against current head
ppl recover                      # recovery-first reconciliation
ppl metrics                      # fleet-wide rates and durations, sliced by producer (6.11)
ppl label --sha <sha> --actual defective|correct
                                 # records human ground truth for a past candidate SHA (6.11);
                                 # takes no --generation and does not refresh the deadline
ppl trail export --task <id> --out <dir> [--redact paths,people,urls]
                                 # one run, live or archived, as a redacted static trail
                                 # with a manifest (6.12)

ppl mr set --iid <n> --url <url> [--author <username>]   # records the MR, sticky author
ppl mr state                     # none|current|stale, compares approved SHA against head
ppl review pending --threads <file> --sha <sha> [--author <name>]
                                  # the review loop's dispatch filter: drops resolved
                                  # threads, threads by the pipeline's own author, and
                                  # threads the ledger already answered on this exact
                                  # last_note_id (6.6, section 8)
ppl review answered --thread <id> --sha <sha> --classification <c> --generation <n>
                                  [--last-note-id <id>]
                                  # records a reply in the ledger (threads.json)
ppl review approved --sha <sha>  # records approval on a commit, by its full SHA
ppl merge observed --sha <sha> [--url <url>]
                                  # records the merge seen on the forge, in merge_watch
                                  # only and once; the tracker gate waits for it
ppl lessons bundle [--task <id>] # writes runs/<task>/lessons/bundle/ for ppl-reflector,
                                  # in merge_watch after merge observed (6.13)
ppl lessons record --task <id> --file <json>
                                  # checks the reflector's answer against the run's bundle
                                  # and stores its proposals for the owner (6.13)
ppl lessons pending              # one `<task> <bundle>` line per run destroyed with
                                  # --reflect whose reflection is not recorded yet; in a lane,
                                  # those of the lane's harness, claimed for the lane (6.13)
ppl lessons list|accept|reject|retire|edit [<id>] [--harness <name>] [--json]
                                  [--cue <text>] [--lesson <text>] [--reason <text>]
                                  # the owner's review of proposed lessons (6.13)

ppl serve [--port 8787]          # admin panel, loopback only
ppl control set <pause|resume|stop|destroy> [--scope local|full] [--task <id>]
ppl control get                  # what the panel has queued, if anything
ppl destroy --scope <local|full> [--task <id>] [--reflect --why "<line>"]
                                  # local: the worktree, the branch while nothing of it was
                                  # pushed, the scratch directory, the lane's slot and start
                                  # directory removed and the run archived, at once; in a lane,
                                  # the owner's step in a terminal outside it (5.7).
                                  # full: remote_cleanup.json queued for the orchestrator,
                                  # local archive happens only after that half completes.
                                  # --reflect --why, local only: the run's lessons bundle
                                  # and a pending marker for its reflection (9.3)

ppl routing show [--role <r> [--risk <tier> | --task <id>]]
                                 # routing.toml, or one role's model and params; in a lane the
                                 # copy the lane froze when it started
ppl routing preset economy|balanced|max
                                 # a tier and an effort per role in routing.toml; a lane started
                                 # later takes it
ppl dispatch --role <r> --in <f> --out <f>    # run a role through its provider adapter
ppl apply-patch --role <r> --diff <f> --generation <n>  # boundary-validated patch application
ppl secret-scan --sha <candidate>
                                 # the secret-scan gate: exit 0 clean, 1 on a finding, 2 when
                                 # git could not read the run's commits. Read-only

ppl doctor [--task <TASK-ID>] [--forge]
                                  # outside a lane: the setup steps, the models, the default
                                  # harness with its forge and tracker checks, the claude binary
                                  # and the GitHub token variables. In a lane
                                  # (--task, else PPL_TASK, else the cwd) also where the guard is
                                  # registered in the two settings sources the session loads -
                                  # local (<start>/settings.json), start_local (<start>/.claude/
                                  # settings.local.json), both, none or unknown (a file exists but
                                  # could not be read or parsed) - with the inspected paths, the
                                  # lane guard's task, the OS sandbox facts, the foreign Bash
                                  # hooks, the MCP servers and whether the guard runs (5.4).
                                  # --forge checks the forge and the tracker alone
```

### 6.4 Terminal transition rule

`ppl transition done` refuses unless ALL hold [R-DONE-GATE]:

1. a verdict exists with `verdict == PASS` - REWORK, BLOCKED, OWNER_DECISION, INCONCLUSIVE,
   ERROR, CANCELLED and TIMEOUT are all refused by the same equality check as not-PASS
   (6.10) [R-DONE-VERDICT-PASS]
2. `verdict.candidate_sha == git rev-parse HEAD`
3. every acceptance ID in `brief.acceptance` has an evidence receipt on that same SHA
4. every path `git diff-tree` lists between `base_sha` and HEAD, both sides of a rename
   (`gitfacts.changed_paths`), is in `boundary.write`, except for
   test sources by the run's test patterns (the `[tests]` globs its harness snapshot froze,
   the Java defaults `**/src/test/**`, `**/*Test.java`, `**/*IT.java`, `**/*Tests.java` when
   absent, and none when the snapshot cannot be trusted, which is a blocker of its own
   [R-TEST-PATTERNS-FROM-SNAPSHOT]),
   which are allowed anywhere in the tree, AND none of them matches `boundary.forbid` -
   checked first, ahead of the write-boundary and test-path exemption, and winning over
   both, the same order `ppl/boundary.py:check_path` already uses at write time. In a
   multi-module repository a test lives beside the module it covers rather than under the module being
   edited, so a write boundary tight enough to be useful for main sources would reject
   the test worker's own output. The role rules keep that exemption honest for every write
   channel this cage models: `ppl-code-worker` may not write a test source through a
   structured edit tool or a write-shaped Bash construct [R-ROLE-CODE-WORKER-TESTS], an
   unroled session may not write inside the repo at all [R-UNROLED-REPO-WRITE], and every
   other role either may not write anywhere (`ppl-briefer`, `ppl-verifier`,
   `ppl-review-responder`, `ppl-reflector` [R-ROLE-READONLY-NO-WRITE]) or may write test paths only
   (`ppl-test-worker` [R-ROLE-TEST-WORKER-MAIN]) - modulo the interpreter-invocation
   residual both R-ROLE-CODE-WORKER-TESTS and R-GUARD-BASH-WRITE-BOUNDARY already disclose:
   a `python3 -c` (or perl/ruby/node) write reaches the same path uncaught, so "only that
   role may write those paths" is a claim about the lexical checks this module makes, not
   a proof that no channel exists.
5. no `blocking`-severity finding on the `own_diff` track is open, whichever SHA it was found
   on, or closed by a fix this candidate SHA no longer holds, read from the findings registry
   (6.6a), not from the verdict document itself [R-DONE-OPEN-FINDING]
6. retry budget not exhausted - `retry_used < retry_max`, i.e. blocked once `retry_used`
   reaches `retry_max`, not only once it passes it (`budget.spend` refuses any proposed
   spend past the cap, so `retry_used` can reach `retry_max` exactly through a real path
   but never exceed it) [R-DONE-RETRY-BUDGET]
7. a passing receipt for every required check on that SHA: `secret-scan` and
   `focused-tests`
8. the run was actually briefed: `spec_revision` is bound and `brief.acceptance` is
   non-empty. `ppl boundary set` is its own command and needs no brief, so a run can reach
   every other check above with nothing recorded at all - an empty acceptance list makes
   rule 3 iterate zero times and pass vacuously, and an unbound `spec_revision` used to leave
   `R-BRIEF-SPEC-REVISION-STALE`'s check unexercised entirely, accepting a verdict carrying
   any string whatsoever. Zero acceptance criteria, all proven, is not a pass; it is a task
   nobody specified, and it must not reach done [R-DONE-REQUIRES-BRIEF].

Any failure returns a stable code and the owner of the next action. The model cannot
override it by argument [R-DONE-GATE].

`ppl transition` (of which `done` is one target among several) checks
`fsm.check_lifecycle(status, target)` BEFORE running any of the above - a cheap,
always-available check ordered ahead of the done gate, which needs a real repo diff and can
fail for reasons that have nothing to do with the target being illegal. Without this
ordering, a lifecycle transition that is illegal on its face - still `planned`, say - would
surface as whatever the done gate happened to trip over first (`EXTERNAL_BLOCKED` for a
missing `base_sha`, on a run that has not recorded one) rather than the much more direct
`ILLEGAL_TRANSITION`. Next, still ahead of the done gate, `done` is refused with
`ILLEGAL_TRANSITION` naming `closure` unless the run's stage is `closure`
[R-DONE-FROM-CLOSURE].

Condition 4 reads `boundary.write` and `boundary.forbid` fresh
from disk on every `ppl transition done` call, and `ppl boundary set` can rewrite that same
file at any time - including after a verdict already recorded PASS. A write boundary of
`{"write": ["**"]}` matches every path in the tree and makes condition 4 unconditionally
true, the same shape as a baseline recorded late (Stage 1): rewrite the criterion the gate reads, then
run the gate. `ppl boundary set` and `ppl brief set` refuse `"**"` outright
[R-BOUNDARY-SET-NO-WILDCARD].

Refusing `"**"` alone is not enough, because condition 4's freshness cuts both ways: a
criterion the gate re-reads live can be rewritten by the same session being gated to fit a
diff that already exists, and widening `write` to newly cover a path an already-produced,
already-blocked diff escaped to is exactly that move. So `ppl boundary set` also rebinds
`spec_revision` whenever one is already bound (using the run's current `name_contract` and
`acceptance` combined with the new boundary), and any edit - widening, narrowing, or an
honest correction alike - stales an outstanding verdict the same way a name-contract or
acceptance edit does [R-BOUNDARY-SPEC-REVISION-STALE]. The convenience of a cheap narrowing is
traded away deliberately, because distinguishing a widening from a narrowing in general would
need a superset check on arbitrary globs this codebase has no way to compute, and a false
deny here (an unnecessary re-verification) is recoverable while a false allow is not. A
merely-too-wide-but-not-`"**"` glob is not judged for content here, and R-DONE-GATE's own residual
already discloses that six of the seven done conditions read documents the same session
wrote.

### 6.5 Same-SHA rule

Every receipt, CI result, verdict and approval is stored under the candidate SHA that
produced it. After a rebase, a fix commit or a conflict resolution:

- previous CI results stop counting
- previous review approvals go stale
- the acceptance-to-evidence mapping is recomputed
- a new verdict is required

This closes the classic hole of reviewing one diff and merging another.

The same discipline binds `spec_revision`, a fingerprint of every brief field the done gate
actually reads - `name_contract`, `acceptance`, and the write/forbid boundary
(`schema.spec_revision`, `ppl brief set`) [R-BRIEF-SPEC-REVISION-STALE]. The name contract is what the test worker and the
code worker are dispatched against instead of each other's output (5.3), so it is frozen
before dispatch the same way a candidate SHA is frozen once evidence starts accumulating
against it. When a re-brief changes any of the three - the `CONTEXT_INSUFFICIENT` retry
Stage 2 allows once, or an owner-directed correction - `spec_revision` is rebound to a new
value, and a verdict recorded against the old one is refused as stale, both at `ppl verdict
record` (a verdict arriving after the rebrief) and at `ppl transition done` (a verdict
already recorded PASS before the rebrief, which nothing else in the done gate would
otherwise notice) [R-BRIEF-SPEC-REVISION-STALE]. `ppl boundary set` rebinds the same value
when a spec_revision is already bound, so a boundary edit made outside a re-brief - through
that command directly - stales the same way (6.4, `R-BOUNDARY-SPEC-REVISION-STALE`). This
staleness check is a comparison
against the last binding, so it has nothing to compare an unbriefed run's verdict against
and cannot itself refuse one - that is not a carve-out, because 6.4 rule 8 refuses an
unbriefed run outright, at the only place that matters: it can never reach done regardless
of what `ppl verdict record` was willing to accept along the way
[R-DONE-REQUIRES-BRIEF].

The hash covers the acceptance list and the boundary, not `name_contract` alone, because the
done gate only ever iterates over the acceptance ids currently on record: with `acceptance =
[AC1, AC2]` and only AC1 proven, a re-brief that drops AC2 would otherwise leave
`spec_revision` untouched and the gate open. The gate proves the criteria that are currently
listed, and the list is editable by the same session being gated - a check redefined to fit
the evidence that happens to exist, the same family as an empty acceptance list, an
unpopulated findings registry and an empty baseline diff.
A re-brief that only fills in
`governing_requirements`, `purpose`, `success_outcome`, `verification` or `open_decisions`
still leaves `spec_revision` untouched, so no verdict already recorded
goes stale over a field it did not depend on - those fields are not read anywhere in
`verdict.done_blockers`. Only the verdict goes stale, not the evidence
receipts under it: `focused-tests` and `secret-scan` are bound to the candidate SHA (6.4,
6.5 above), and a rebrief changes neither the code nor the SHA it ran against, so those
receipts still stand - it is the verifier's judgment against the (now old) contract that
must be redone, and `ppl verdict record` needs a fresh verdict, not a fresh gate run.

### 6.6 Durable records

Task state (`state.json`):

```json
{
  "task_id": "DEMO-12345",
  "tracker_url": "https://tracker.example/browse/DEMO-12345",
  "status": "in_progress",
  "stage": "verification",
  "risk": "normal",
  "model_check": "verified",
  "harness": {"name": "example-maven", "path": "/home/dev/.ppl/lanes/DEMO-12345/harness/example-maven",
              "format": 1},
  "repo": "/home/dev/src/project/.worktrees/project-DEMO-12345",
  "os_sandboxed": false,
  "lane": {"number": 1, "start_dir": "/home/dev/.ppl/lanes/DEMO-12345",
           "session_id": "6f1c2a9e-0d3b-4c57-9a1e-2b8f4d7c3e10"},
  "branch": "DEMO-12345-short-slug",
  "base_sha": "base123",
  "candidate_sha": "abc123",
  "spec_revision": "sha256:...",
  "acceptance": ["AC-1", "AC-2"],
  "budgets": {"dispatch_used": 9, "dispatch_norm": 21, "dispatch_hard": 34,
              "retry_used": 0, "retry_max": 3,
              "usd_used": 0.0, "usd_max": 0.0, "prices": {}},
  "mr": {"iid": null, "url": null, "approved_sha": null,
         "merged_sha": null, "merged_url": null},
  "last_durable_fact": "focused tests passed on abc123",
  "next_safe_action": "run module suite",
  "unsafe_to_repeat": []
}
```

`tracker_revision` is absent until `ppl tracker fetch` records the `updatedAt` of the issue it
read, and only a CLI tracker run reads it: `ppl brief set` is refused `ILLEGAL_TRANSITION`
while it is unset, before the retry cap, so the briefer is not charged
[R-TRACKER-FETCH-PROVENANCE]. The fetch also logs `tracker_fetch {revision}`, and the files it
wrote sit under `runs/<task>/tracker/`.

`next_safe_action` is restamped from a stage-to-action table on every `ppl stage enter`
call and by `ppl transition done`, not written once at admission and left alone - a field
in a JSON contract callers are told to trust (`ppl status`, the panel, `ppl show --json`)
is a trap once it drifts out of date with the run it describes.

Brief (`brief.json`) - the compiled, one-way projection of the spec. Not a new source of
truth. Carries `governing_requirements`, `direct_specs`, `architecture_constraints`,
`allowed_write_paths`, `forbidden_paths`, `verification`, `open_decisions`, `name_contract`.
Links point at the tracker and spec page revisions, so a spec change makes the brief stale
automatically.

`name_contract` is the frozen method signatures, DTO field names, error codes, units and
boundary rules the briefer compiles before dispatch (`ppl/_assets/templates/ppl-briefer.md.body`). It
exists for one specific risk: the test worker's own reads of the implementation are
denied [R-TEST-WORKER-READ-TOOLS] [R-TEST-WORKER-BASH-READS] (5.3, modulo the execution-shaped
channel R-TEST-WORKER-EXECUTION-CHANNEL discloses), so
without a name fixed in advance, the test worker and the code worker can each choose a
different one and both be internally consistent while the two halves fail to compose.
`ppl brief set` (`schema.validate_brief`) can only prove `name_contract` is present and
structurally complete - a non-empty mapping - which proves somebody wrote something, not
that the names are the right ones or that the eventual code matches them; no static check
in this pipeline can prove that without executing both sides against each other
[R-NAME-CONTRACT-STRUCTURAL-ONLY n/a]. It reduces the drift the split risks; it does not
close it.

Verdict (`verdicts/<sha>.json`, with every record on that sha kept as `verdicts/<sha>/<n>.json`,
n = 1, 2, ...; `<sha>.json` is the latest, so the done gate and the panel read it unchanged,
and `ppl metrics` reads the numbered history for the incomplete check rate; a run from before
the history has `<sha>.json` alone, which stays readable) - `task_id`, `candidate_sha`, `spec_revision`, per-check
results, acceptance-to-evidence map, `verdict`, `findings` (must be an empty list - see
6.6a; `ppl verdict record` refuses a non-empty one [R-FINDINGS-VERDICT-FIELD-RETIRED]).

Parking record (`parking.json`) - `resume_stage`, `last_durable_fact`, `blocker` code,
`owner`, `safe_next_action`, `unsafe_to_repeat`. A second `ppl park` on an already-parked
run (an operator stop landing on top of an existing park, concretely) preserves the FIRST
park's `resume_stage` rather than overwriting it with `"parking"` itself, which is what
naively re-reading the run's current stage would produce once it is already parked
[R-PARK-PRESERVES-RESUME-STAGE].

Refusals (`log.jsonl`) - a `SCHEMA_INVALID` that `ppl brief set`, `brief challenge`,
`verdict record`, `findings add` or `evidence add` raises after its arguments parse appends a
`refusal` event: `command`, `code`, `message` as `ppl` printed it (without the park note the
second one carries), `role` (the `--from` value, null when a call left out the flag it
needs), the run's `lease_generation` and `counted`. argparse's own syntax errors (an unknown
flag, a missing required one, a non-integer) exit 2 before any run is read and are not
logged. Only a refusal of the output itself is counted: an error raised inside
`errors.role_output`, which wraps the document's parse and its schema and self-consistency
checks in each of the five commands. An unreadable file, a missing `--generation`, a missing
or unknown `--from`, or a run with no brief yet is how the command was called, and a verdict
or challenge written for an old head or brief is stale and needs a new dispatch, not a
format fix: both are logged with `counted` false. The role gets the refusal once, quoted, and
redispatches (the skill's escalation reference). The second
counted refusal in a row for the same command, role and generation is still printed as
`SCHEMA_INVALID`, `ppl` parks the run with blocker `FORMAT_RETRY_EXHAUSTED` and both
refusals in `parking.json` under `refusals`, and a later call for that key is refused
`FORMAT_RETRY_EXHAUSTED` before its input is read, parking the run first when it finds it
not parked (a park that failed after its refusal was logged) [R-REFUSAL-RETRY-CAP]. The count is read
back from the log: an accepted call for the key ends it (a `role_output_accepted` event,
written only when a count was open), a resume from parking clears it like any park, and
`ppl recover` moves the generation, which starts a fresh one. Same pattern as
`VERIFICATION_UNAVAILABLE`, which also counts the second failure in a row (6.10). When
`ppl` fails to read or write the count, the command's own outcome stays as it is, `ppl`
prints `warning: refusal count not updated: <reason>` to stderr ahead of the JSON line, and
logs a `refusal_bookkeeping_error` event when the log takes it. A count that cannot be read
before the input is validated is the same warning, and the input is validated as usual
[R-REFUSAL-RETRY-CAP].

Review ledger (`threads.json`) - `{thread_id: {sha: {classification, at, last_note_id}}}`.
This is what makes `ppl review pending` (section 8) safe to call every tick without ever
posting the same reply twice: a thread counts as already answered on a given SHA once the
ledger holds a record for that `(thread_id, sha)` pair, unless the reviewer posted a further
note after the recorded `last_note_id`, in which case it is surfaced again even though the
pipeline "answered" it once already - the ledger's job is to stop the pipeline repeating
itself, not to stop a human being heard. `record_reply` (`ppl review answered`) is the only
writer.

### 6.6a Findings registry

A finding inline in the verdict document would be self-attested by the same session that
ran the checks - the same shape as acceptance evidence attested by the verdict itself rather
than by a receipt. `ppl/findings.py` gives a finding
a durable, independent home instead: one file per finding at
`runs/<task_id>/findings/<finding_id>.json`, carrying `finding_id`, `task_id`, `severity`
(`blocking` | `important` | `minor`), `evidence`, `affected_sha`, `affected_path`, `track`,
`owner`, `status` (`open` | `escalated` | `fixed`), `fix_link`, and, once closed,
`fixed_at_sha`. Written only through `ppl findings add/status/delete` (lease-fenced like
`ppl evidence add` and `ppl verdict record` [R-LEASE-STALE-WRITE]), and only the
orchestrator ever calls it: `ppl-verifier` has no shell to call it with, and every role in
`boundary.ROLE_RULES` that does hold Bash is denied every state-changing `ppl` subcommand by the guard hook
regardless (see the cage row below) - the verifier EMITS findings as data in its report,
the orchestrator records each one with its own generation (section 7, Stage 5).

**Two-track routing, and there is no third box.** A finding is either fixed now, because it
is in the candidate's own diff (`own_diff`), or batch-escalated to an owner, because it is
in code the candidate never touched (`foreign`) [R-FINDINGS-TRACK-DERIVED]. The track is never a caller-supplied
argument - `ppl findings add` has no such parameter to accept one through - it is derived
every time from `gitfacts.changed_paths(repo, base_sha, affected_sha)`: `affected_path`
either appears in that diff or it does not, and those are the only two answers there are
[R-FINDINGS-TRACK-DERIVED]. The path is read as git lists it, so `./src//a.py` is `src/a.py`, and
one that names neither a file of the candidate nor one the change removes, such as
`src/a.py:12`, is refused rather than filed as `foreign`, where the change's own defect would
gate nothing [R-FINDINGS-TRACK-DERIVED]. A `foreign` finding must record an `owner` to escalate to, or
`ppl findings add` refuses it [R-FINDINGS-FOREIGN-OWNER]; an `own_diff` finding defaults its
owner to the task itself. A `foreign` finding is born `escalated` at creation, not left
`open` for a follow-up step someone forgets - but nothing beyond that recorded owner string
actually notifies anyone; no email, ticket or message is sent
[R-FINDINGS-FOREIGN-NO-NOTIFICATION n/a].

Only an open `blocking` finding on the `own_diff` track gates this task's own done gate
(R-DONE-OPEN-FINDING) - a `foreign` finding is deliberately not a blocker for this task:
routing it to its owner instead of stalling this task on someone else's code is the entire
point of the second track. This check does **not** filter by `affected_sha == head`: under
that filter any commit at all - including one that does not touch the defective file -
would clear a real, unfixed, blocking finding off the gate. The same-SHA rule that governs *attestations* (a verdict, an approval, a CI
result each say "as of this tree" and rightly expire when the tree moves) does not apply to
a *defect*: a defect does not stop existing because somebody committed a whitespace change,
so a blocking own_diff finding blocks until it is closed by proof, whatever the head does.

Deleting a finding without a closing reason is refused - `ppl findings delete` requires
`--reason` [R-FINDINGS-DELETE-REASON]. The deletion is real (the file is removed), but the
reason is written to `log.jsonl` first, so what closed it outlives the finding record
itself.

**Closing a finding as `fixed` is earned, not asserted.**
`ppl findings status ... --status fixed` requires a `--fix-link` (the human trail) AND a
real commit that touched `affected_path` between `affected_sha` and the current head -
`affected_path in gitfacts.changed_paths(repo, affected_sha, head)` - the same
derive-do-not-accept discipline the track already uses, applied to closure instead of "the
head moved" (which any unrelated commit satisfies, the same hole as the SHA filter above) [R-FINDINGS-FIXED-REQUIRES-PROOF]. The commit checked is
`fixed_at_sha`, recorded on the finding once it closes. The done gate takes the same proof again
against the head it judges: a reset or a revert can take a fix away after its finding was
closed, and such a finding blocks again [R-FINDINGS-FIXED-REQUIRES-PROOF].

Without the SHA filter a defect can, in principle, be reported again on a
later candidate before it is fixed. Decided: the protocol is to check first, not to make
`add` refuse a duplicate outright - a code-level duplicate refusal would be coarse (a
second, genuinely different blocking defect that happens to live in the same file would be
refused too) where the real distinguishing fact - "is this the same defect as an already-
open finding" - is a judgement call, not something `gitfacts.changed_paths` alone can
settle [R-FINDINGS-DEDUPE-PROTOCOL]. `ppl-verifier` is handed the open-findings list before dispatch and told to report
only what is genuinely new; this is prose, enforced by the verifier prompt and the skill,
not by code, and is recorded here as a soft rule rather than implied to be a hard one
[R-FINDINGS-DEDUPE-PROTOCOL].

A verdict document may no longer carry findings inline: `ppl verdict record` refuses a
document whose `findings` array is non-empty, pointing the caller at `ppl findings add`
instead [R-FINDINGS-VERDICT-FIELD-RETIRED]. This is a refusal, not a silent migration -
auto-ingesting a legacy inline list at record time would mint a fresh `finding_id` on every
re-record of the same verdict (recording a verdict twice on one SHA is legitimate, e.g. a
correction), silently duplicating open findings with no way to tell they came from the same
report.

The panel surfaces open findings per run (`ppl/panel/server.py:run_detail`) and a fleet-
wide open-findings count per row (`list_runs`), so an operator sees them without opening
each run's registry by hand.

**A finding file this registry cannot trust fails the read closed, not open**
[R-FINDINGS-FAILS-CLOSED-ON-MALFORMED]. Skipping a document that is not a dict would let a
blocking finding's file rewritten to `[]` - still valid JSON, just the wrong shape - vanish
from `open_blocking_on_own_diff` and open the done gate for free, and invalid JSON would crash
the process. Both are the same refusal: `list_all`, `list_open` and
`open_blocking_on_own_diff` all raise `SCHEMA_INVALID` when any finding file on disk cannot
be read as a finding object, the same fail-closed treatment `ppl/_assets/hooks/ppl_guard.py:bound_state`
already gives an unreadable `state.json` [R-FINDINGS-FAILS-CLOSED-ON-MALFORMED].

### 6.7 Authority order

Checked top-down on every restart and every contested fact:

1. safety policy and owner decisions
2. external facts: git, the forge, CI, the tracker
3. authoritative spec/task revision
4. machine evidence receipts
5. independent verdict
6. role handoff
7. scheduler snapshot (`state.json`)
8. chat context

### 6.8 Recovery

`ppl recover` runs first on every session start, before the model forms an opinion:

1. read trusted policy from the code checkout and the data root (not from the candidate branch)
2. read real facts: `git status`, branch, head SHA, worktree list, MR state, pipeline state
3. find open leases and `in_progress` tasks
4. reconcile checkpoint, parking record and verdicts against those facts
5. resume or block honestly
6. only then consider new work

A non-idempotent side effect does not repeat just because a log was lost. Proof of
safe replay comes before the replay.

### 6.9 Watchdog

Without a time budget a worker that hangs takes no dispatch, spends no retry, and simply
does not return - and nothing notices. This is a heartbeat, not a stage clock:
it measures inactivity, because total work is already capped by the dispatch and retry
budgets of section 12, so wall-clock-per-stage was not this field's job to measure, and a
stage-duration reading of it would have parked `review` - this pipeline's steady state,
which waits on a human reviewer for as long as reviewers take - within hours of every MR
opening, on pure false-positive noise.

`ppl stage enter` (and `ppl init`, for admission) stamps a `deadline` on the state,
`INACTIVITY_TIMEOUT_SECONDS` out from the moment of entry. `ppl watchdog check` compares it
to the current time and, past it with nothing having refreshed it since, parks the run with
blocker `TIMED_OUT` and bumps the lease generation - the run is refused a second time by
exactly the fence a returning stale attempt already trips (6.2, `R-LEASE-STALE-WRITE`), for
the same reason: if the hung attempt wakes up and writes anyway, it is still holding the
generation this call left behind [R-WATCHDOG-DEADLINE]. Every state-changing `ppl` command
refuses once a run's deadline has passed with nothing refreshing it, through its two existing
shared gates - `control.enforce` and `require_current_generation` - and `ppl recover` runs the
same check before it reports anything else [R-WATCHDOG-DEADLINE]. `ppl park`, `ppl escalate`,
`ppl destroy` and the `merge_watch` tail stay exempt: parking is how a timed-out run is
supposed to be recorded, so the one command that records it must not itself be refused for the
run already being late (the same carve-out 9.2 gives the operator halt); `merge_watch` runs
after `done` with the lifecycle already terminal (`R-MERGE-WATCH-TERMINAL`), where parking a
purely observational tail would serve nothing; and `ppl destroy` is how an owner ends a run,
including one this very mechanism has already parked or that the operator has separately
halted - `cmd_destroy` calls neither `control.enforce` nor `watchdog.check`, deliberately,
because a teardown gated on the same lease or halt it exists to end could never run against
the run it is most needed for [R-WATCHDOG-DEADLINE].

`run.refresh_deadline` is what makes this a heartbeat rather than a clock: it restamps the
deadline on ordinary control-plane activity, short of a full stage transition (which already
restamps it as part of entering the new stage). Three cases define what counts, precisely so
the mechanism only ever measures "has this run been touched, at all, recently":

- **A quiet review-loop tick MUST refresh.** Section 8's tick calls `ppl recover` every
  cycle regardless of whether any thread needs a reply; on a cycle where nothing does, that
  `ppl recover` call is the only `ppl` activity on the run, and it must count. `recover.
  reconcile` refreshes on exactly the branch where `watchdog.check` did *not* just time the
  run out - never ahead of that check, which would mask the very hang it exists to catch
  [R-WATCHDOG-DEADLINE].
  The direct consequence, stated plainly rather than left for a reader to discover: a human
  running `ppl recover` by hand shortly before expiry also extends detection by one more
  inactivity window. That is acceptable, not a loophole, because `ppl recover` is itself a
  control-plane act (it already bumps the lease generation unconditionally) - the passive
  case, "no live signal, ever", is `ppl show`, and `ppl show` does not refresh anything.
- **A hang with zero `ppl` calls MUST still expire, exactly as before this heartbeat
  refinement.** Nothing refreshes a run nobody is touching; the next command against it,
  whenever that arrives, finds the deadline already passed.
- **A stale attempt's refused write MUST NOT refresh the deadline the live attempt is
  racing** [R-WATCHDOG-DEADLINE]. `require_current_generation` refreshes only after
  `check_generation` passes, and `control.enforce` only after its control-record check
  passes - both after the point where a refusal would have raised, never before it
  [R-WATCHDOG-DEADLINE]. A stale
  write that is about to be fenced out by `R-LEASE-STALE-WRITE` must not also extend the
  window the run it no longer owns is judged against [R-WATCHDOG-DEADLINE].

This is bookkeeping wired into every write and every quiet recover tick, not a live timer, and
the textbook's own constraint about the control process applies to what it catches:
**nothing here runs on its own.** A watchdog that only fires when called catches a hang
exactly when something calls it, and the honest answer to "who calls it during a hang" is
stage-dependent:

- Before an MR exists (admission through verification), the only things that ever call
  `ppl` are the orchestrator and the dispatched roles - and a hung agent making no tool calls
  is, by construction, not calling anything. Nobody and nothing fires the check on its own.
  The hang is caught the next time a human or a freshly dispatched attempt runs any `ppl`
  command against that run, or runs `ppl recover` - not before.
- Once stage 6 (MR) is reached, the review monitor (section 8) schedules its own wake-ups
  independently of whatever the orchestrator is doing and calls `ppl recover` every tick,
  which is now also what keeps a healthy, still-open review from expiring. This is the one
  caller that fires *between* dispatches, while the orchestrator is idle waiting on a human
  reviewer or CI - not a caller that can interrupt a hang mid-dispatch. A worker the tick
  itself dispatches (e.g. `ppl-review-responder`) and that then hangs blocks that tick exactly
  as it would block any other command sequence; the next wake-up simply queues behind it. So
  from `mr` onward the tick catches a *stage overrun with no activity at all*, not an agent
  hang in progress.

So this watchdog closes the fencing gap - a timed-out attempt cannot write past the point
something notices [R-WATCHDOG-DEADLINE] - without being a deadline guarantee. A hang before
`mr` is discovered, not prevented in real time; this is a residual, not a hidden hole, because
nothing in a hook-driven, session-scoped harness can run code while no session is dispatching
a tool call [R-WATCHDOG-NO-LIVE-TIMER n/a].

### 6.9a Stall detection

The watchdog above parks a run whose deadline passed; it says nothing while a session sits
idle well inside that window, and in one measured run the orchestrator's session sat idle for
hours in three gaps until the owner pressed resume. Stall detection (`ppl/stall.py`) finds
that case from the run's log alone: the `session` events of `ppl_session.py` say why the
session stopped, and `dispatch_start` and `usage` say when a role is still working. A run in
progress is `stopped` when its newest event is a stop with no background task running or a
session end, `waiting` when it is a permission prompt, each once `notify_after_minutes` have
passed, and `silent` when nothing was logged for `silent_after_minutes`; in the review stage,
silence alone counts, after `review_notify_after_minutes`. A run not `in_progress`, one in a
waiting stage (parking, escalation, closure, merge watch), one whose control file halts it or
is unusable, and one with a role still working are left out.

`ppl watchdog stalls` prints the stalls as JSON, and with `--notify` logs each new one once as
a `stall` event and raises a desktop notification; `ppl serve` makes the same check once a
minute (9.1). The thresholds and `keep_awake` live in `config.toml`'s `[stall]` table, and
`[notify] command`, unset by default, is the one way a stall leaves the machine: it is run
with the task id, the stage, the kind and the minutes and nothing else
[R-STALL-NOTIFY-NO-TEXT]. Detection reports and changes nothing else: it never parks a run,
bumps its lease, refreshes its deadline or writes its `state.json` [R-STALL-REPORTS-ONLY].

### 6.10 Verdict outcomes

`schema.VERDICT_OUTCOMES` is the closed set a verdict's `verdict` field may hold: `PASS`,
`REWORK`, `BLOCKED`, `OWNER_DECISION`, `INCONCLUSIVE`, `ERROR`, `CANCELLED`, `TIMEOUT`. Any
other value is refused when the verdict is recorded [R-VERDICT-OUTCOME-VOCAB].

The first four mean a real check ran and found (or affirmed) a real result. The last four
share one principle: a check that did not happen
is not evidence the candidate is bad, and it is not evidence the candidate is good either.
`INCONCLUSIVE` (the verifier could not reach a clear result from what it was given),
`ERROR` (a gate or the verifier itself crashed), `CANCELLED` (the run was stopped or
superseded mid-check) and `TIMEOUT` (a check ran past its own time budget) are therefore
never spelled as a kind of `PASS`, and never folded into `REWORK`/`BLOCKED` either
[R-DONE-VERDICT-PASS] - those
two mean a check ran to completion and came out against the candidate, which is a
different claim about the world than "the check never spoke".

`ppl transition done` refuses on every one of the eight outcomes except `PASS`, through the
same single equality check that already refused `REWORK`, `BLOCKED` and `OWNER_DECISION`
(6.4) [R-DONE-VERDICT-PASS]. This is deliberate, not incidental: a verdict
that could attest to its own acceptance - "proven" recomputed from the verdict document's own
claims rather than from a receipt that actually passed (`R-DONE-ACCEPTANCE-EVIDENCE`) - is the
class of hole that would reopen here if any "the check did not run" outcome were treated as
anything but a hard block.

**Routing a single incomplete outcome is not the same question as routing two in a
row.** Routing `INCONCLUSIVE`/`ERROR`/`CANCELLED`/`TIMEOUT` exactly like `REWORK` would spend the retry
budget for the verifier's own failure - three verifier crashes exhaust `retry_max` and park
the run as though the code were bad, with a parking record that blames the wrong thing.
Retry exists to cap how many times the CODE gets another try; a check that did not happen is
not the code's fault, which is the whole reason these outcomes exist. The routing:

- `INCONCLUSIVE`, `ERROR` and `TIMEOUT` spend `dispatch`, not `retry` - dispatch already
  caps a runaway loop, and a fresh verification attempt re-checks the SAME `candidate_sha`,
  since nothing about the code changed, only the check needs retrying.
- `CANCELLED` gets no automatic redispatch at all: a human or the operator cancelled that
  check, and auto-redispatching it would be ignoring them. It routes straight to
  `ppl escalate --code OWNER_DECISION`.
- The SECOND consecutive incomplete outcome recorded for the same `candidate_sha` - of any
  of the four kinds, not only a repeat of the exact same one - parks the run rather than let
  a broken verifier masquerade as an undecided candidate forever. This is enforced inside
  `ppl verdict record` itself, not left to orchestrator prose to notice the pattern and stop
  on its own [R-VERIFICATION-UNAVAILABLE-PARK]: the recurrence is derivable at record time
  from `log.jsonl`'s append-only trail of past "verdict" events for this sha, read before
  the log line `record` appends on every call, because `verdicts/<sha>.json` holds the
  latest verdict alone.
  `ppl verdict record` still writes the verdict durably before parking
  - the verifier's report is not discarded, only the run is stopped from repeating the same
  non-answer a third time. The blocker is `VERIFICATION_UNAVAILABLE` (13), a new code rather
  than a reuse of `EXTERNAL_BLOCKED` or `BASELINE_FAILURE` (which mean other things) or
  `TIMED_OUT` (the inactivity watchdog measuring a different fact - a verifier's own
  self-reported `TIMEOUT` outcome is not the run going quiet, and overloading the one code
  for both would make both unreadable). The orchestrator's job on seeing it is to read the
  exit code, not to re-derive the recurrence itself - `ppl` already parked the run and wrote
  `parking.json` by the time it sees exit 2.

### 6.11 Metrics and labels

`ppl metrics` reads every run's `log.jsonl` and `verdicts/*.json` under `PPL_HOME` and
reports nine numbers, sliced by `producer` (`provider:model`) and once more as `overall`.
**Every reader scans `runs/_archive/` as well as the live runs under `runs/`**
[R-METRIC-SCANS-ARCHIVE], because defect escape and false FAIL are only knowable after a
task has actually merged - which in the normal flow (`done -> merge_watch ->
ppl destroy --scope local`, 6.1) is after the run has already been archived.
`ppl destroy` moves a run's whole directory to
`runs/_archive/<mangled-name>`, and a reader that only looked under `runs/` would report
these metrics as permanently undefined for exactly the history they exist to measure, with
a printed reason ("run `ppl label`") that could not be followed because the label itself
could not be recorded against an archived task either. Labels are stored at
`PPL_HOME/labels/<task_id>/<sha>.json` - outside the run directory entirely, so `ppl destroy`
does not touch them - and every metric reader below walks archived run directories by reading
each one's own `state.json` for its `task_id` (the archive directory name is a mangled
`<task_id>-<timestamp>-<random>` string, and is not parsed back apart, since a task id may
itself contain a hyphen).

- **defect escape rate** - of the accepted (`PASS`) verdicts a human has since labelled,
  the fraction labelled `defective`
- **outcompeted rate** - of the accepted (`PASS`) verdicts a human has since labelled, the
  fraction labelled `outcompeted` (a parallel implementation replaced the accepted candidate)
- **false FAIL rate** - of the declined (`REWORK`/`BLOCKED`) verdicts a human has since
  labelled, the fraction labelled `correct`
- **incomplete check rate** - of every verdict recorded, the fraction whose outcome is one
  of `INCONCLUSIVE`/`ERROR`/`CANCELLED`/`TIMEOUT` (6.10)
- **cost per accepted task** - the mean dollars of the accepted (`done`) runs that have
  recorded usage, priced with the live `[prices]` table of `config.toml`
- **tokens per accepted task** - the mean of the four token counts (`input`,
  `cache_write`, `cache_read`, `output`) over the same runs
- **tokens by role** - the same four counts summed per role (the orchestrator included) over
  the same runs
- **time to acceptance** - elapsed wall-clock time from `ppl init` to the `lifecycle: done`
  transition, attributed to the producer of the `PASS` verdict that unlocked it
- **human minutes**

**A metric with no data prints that it is undefined, and never prints zero**
[R-METRIC-LABEL-DEPENDENT-UNDEFINED] [R-METRIC-SAMPLE-DEPENDENT-UNDEFINED]
[R-METRIC-COST-NEEDS-PRICES] [R-METRIC-HUMAN-MINUTES-UNDEFINED]. Zero is a claim - "we
shipped no defects" - and undefined is the honest report when nobody has told the pipeline
whether that is true. Several different reasons produce "undefined" here, and the report says
which one applies - deliberately kept apart and not folded together, because "needs a label",
"needs a price", "needs usage" and "not built" are different states that should not read as
the same thing, the same principle the rule matrix itself holds `n/a` rows to (5.5):

- Defect escape rate, outcompeted rate and false FAIL rate need a human label on top of a verdict
  (`ppl label`, below); undefined until at least one exists for a verdict of the matching
  kind [R-METRIC-LABEL-DEPENDENT-UNDEFINED]. Two causes are told apart, because
  conflating them prints a false reason with advice nobody can follow ("run `ppl label`"
  with nothing there to label): no verdict of that kind exists at all (nothing to label, so the message
  says that and does not mention `ppl label`), versus a verdict exists but carries no label
  yet (the message names a real, copyable sha and task id from among the unlabelled ones,
  never a `<sha>` placeholder) [R-METRIC-LABEL-DEPENDENT-UNDEFINED].
- Incomplete check rate needs at least one verdict recorded anywhere - it has one cause only,
  since the records a producer slice sees are already scoped to that producer by `compute`,
  so an empty list unambiguously means nothing of that producer's has a verdict yet. Time to
  acceptance needs at least one task in scope to have reached `done`, and here a slice by
  producer DOES have two causes worth telling apart: nothing anywhere has reached `done`
  (true for every slice alike), versus something has reached `done` under a different
  producer (the message says how many tasks did finish, rather than implying the whole fleet
  is idle when one producer's simply is not) [R-METRIC-SAMPLE-DEPENDENT-UNDEFINED].
- Cost per accepted task needs a price for every model the accepted runs used. A model with
  no `[prices."<model id>"]` table in `config.toml` leaves the cost undefined and the reason
  names the model, so the user can copy the exact id [R-METRIC-COST-NEEDS-PRICES]. ppl
  carries no built-in price list, since it has no source for one. Each surface prices
  with one table: the dollar cap reads only the prices frozen into the run at
  `ppl init`, the status card and the panel read those frozen prices too, or the live
  `[prices]` for an uncapped run that froze none, `ppl metrics` reads the live `[prices]`,
  and the trail reads the frozen prices, or the live ones for a run that froze none.
- Tokens per accepted task and tokens by role need no prices, but they need the usage hook
  (in every lane's `settings.json`) to have logged usage for an accepted run. Without one they are
  undefined and the reason says so, and a producer slice counts only the runs whose
  accepted `PASS` verdict has that producer, the attribution time to acceptance already
  uses [R-METRIC-SAMPLE-DEPENDENT-UNDEFINED].
- Human minutes is undefined always: it IS buildable
  today (a `--minutes` flag on `ppl label`, or a dedicated command) and simply has not been
  - no event or field anywhere in this pipeline records a human's working minutes, though a
  human's *wait* time is inferable from timestamps and effort minutes are a different claim
  [R-METRIC-HUMAN-MINUTES-UNDEFINED].

**Warnings.** `ppl metrics` adds a top-level `warnings` list and `ppl metrics --text` prints
one line per number, then one `WARNING <code>[ <producer>]: <message>` line per warning.
A warning is a tripwire for a human: it appears when the sample reaches its minimum and the
value its threshold, and `ppl metrics` reports warnings and never refuses or changes its exit
code over them [R-METRIC-WARNINGS-NEVER-REFUSE]. Each carries `evidence` with `n`, `value` and
`threshold`.

| Code | Fires when | Minimum sample |
|---|---|---|
| `VERIFIER_NEVER_REWORKS` | every recorded verdict is `PASS` | 10 verdicts |
| `HIGH_INCOMPLETE_CHECKS` | at least 25% of recorded verdicts are incomplete | 8 verdicts |
| `RETRY_BUDGET_OFTEN_SPENT` | at least 30% of runs have `retry_used` at `retry_max` | 6 runs |
| `PARKS_ONE_CAUSE` | one blocker code is at least 50% of parks, named in the message | 6 parks |
| `LABELS_MISSING` | at least 50% of `PASS` verdicts older than 14 days have no label | 6 verdicts |
| `FORMAT_REFUSALS` | counted `refusal` events average at least 2 per run, the top role named | 5 runs |
| `CAGE_HITS_HIGH` | one role's `deny` events average at least 5 per run, the role named | 5 runs |

The three verdict-based warnings fire overall and per producer. The incomplete rate and the
rubber-stamp check read every recorded verdict, a `PASS` is dated by its newest `verdict` log
event, and a `PASS` with no such event has no age. The four run-based warnings fire overall only,
because parks, refusals, denials and budgets carry no producer. A run that is unreadable is
skipped. The thresholds and minimum samples are overridable in `config.toml`: the keys
`[metrics] <code in lower case>_threshold` and `<code in lower case>_min_sample`, and an unknown
key or a negative or non-number value is `SCHEMA_INVALID` naming the known keys.

`ppl label --sha <sha> --actual defective|correct` records the one fact this system has no
other way to observe: whether a given candidate SHA, in hindsight, was actually correct or
actually defective. Two rulings, both made explicit rather than left to drift, because
the watchdog (6.9) changed what "wiring a command through a shared gate" means:

1. **`ppl label` is not liveness.** It does not call `control.enforce` and does not refresh
   the run's inactivity deadline [R-LABEL-NO-LIVENESS-REFRESH]. A human labelling a SHA from
   days or weeks ago says nothing about whether the run is alive right now, and refreshing
   the deadline on it would mask a real stall - exactly the failure the watchdog (6.9)
   exists to catch. `ppl label` still confirms the task exists, live OR archived
   (R-METRIC-SCANS-ARCHIVE), so a label against a task id that was never created does not
   succeed [R-LABEL-VALUE-VOCAB], but a label against a run whose deadline has already
   passed - or that has already been archived by `ppl destroy` - succeeds exactly as it
   would before either happened.
2. **`ppl label` is not fenced by the lease generation.** It takes no `--generation` argument
   and does not call `require_current_generation` [R-LABEL-NO-LEASE-FENCE]. A label is a
   human-entered fact about a SHA that is already in the past, never a write produced by a
   dispatched attempt [R-LABEL-NO-LEASE-FENCE] - there is no "stale attempt" here for a lease generation to fence out,
   and requiring one would be theatre.

`--sha` and `--actual` are validated the same way every other write in this design validates
untrusted input: hexadecimal only, no path traversal, and `--actual` restricted to
`defective`/`correct` [R-LABEL-VALUE-VOCAB].

### 6.12 Trails

`ppl trail export --task <id> --out <dir> [--redact paths,people,urls]` writes one run, live or
archived, as a static trail to publish: `index.html`, the run's documents under `docs/` and
`MANIFEST.json`. It only reads the run, so it takes no `--generation` and does not refresh the
deadline.

- **Documents come from an allowlist**: `state.json` (without `orchestrator`), `log.jsonl`,
  `brief.json`, `challenge.json`, `boundary.json`, `baseline.json`, `harness.json`,
  `threads.json`, `parking.json`, `tracker/issue.json`, `tracker/issue.md`,
  `evidence/<sha>/*.json` (without the build `log` path), `verdicts/<sha>.json`,
  `verdicts/<sha>/<n>.json` and `findings/*.json`. Any other file, `usage.json` with its
  transcript paths among them, is left out and listed under `skipped`. Build logs are not
  copied: a receipt keeps its result and exit code.
- **Paths are always redacted.** The run's repo, `PPL_HOME`, the home directory and the temp
  roots, each as given and resolved, longest first, become `<repo>`, `<ppl-home>`, `<home>` and
  `<tmp>`. A `--redact` list without `paths` is `SCHEMA_INVALID`.
  The guard logs the first 200 characters of a blocked call's target, so a value can end
  inside a path: an end that starts the repo path, `PPL_HOME` or the home directory becomes its
  placeholder followed by `...`. The end needs 4 characters, or, after a first component that
  names no one (`/Users`, `/home`, `/var`, `/tmp` and the like), one character past it, so
  `/Users/a` and `/alexs` are taken and `/Users` is not. A relative `repo` in state.json is `SCHEMA_INVALID`, since
  there is no absolute path to redact.
- **People are redacted by default.** Every string under the keys `author`, `assignee`,
  `assignees`, `reporter`, `creator`, `by`, `login` and `displayName` (or the `login`, `name`
  or `displayName` of a dict there) becomes `@person-<n>` in the order of a sorted walk, in
  every file, markdown included. The mapping is written nowhere, and the order makes two
  exports of the same run identical. A name right after a `%XX` escape (`author%3Amonalisa`)
  counts as standing alone. A JSON object carrying a redacted person's `login` is reduced to
  `{"login": "@person-<n>"}`, since its id, node id, avatar and profile URLs each lead back to
  the person.
- **URLs are kept unless `urls` is asked for**, then each becomes `<url-<n>>`. While URLs are
  kept, the login that owns the run's repository (the first path segment of the run's
  `tracker_url` and `mr.url` on github.com, gitlab.com or the host the two share) is not
  treated as a person, so links to the owner's own issues and pull requests still work. Every
  other person is aliased inside URLs too, and with `urls` redacted the owner is a person like
  any other.

After redaction every written file is checked, and `ppl trail export` refuses with
`SCHEMA_INVALID`, naming the file, while one still holds the repo path, the home directory,
`PPL_HOME`, a redacted person or one of the trail's own token patterns, or a value that ends
in the start of one of those paths or of a token [R-TRAIL-REDACTED]. The
trail is built in a temporary directory beside `--out` and renamed onto it once that check
passes, so a refusal leaves nothing behind. An existing `--out`, or one that appears while the
trail is written, is `SCHEMA_INVALID`. A name in free text under no known key, a secret in a
format the patterns do not list, Claude Code's dash-encoded project directory form of a path, a
URL-encoded path, a checkout outside the home directory and the temp roots and a login
URL-encoded beyond a single `%XX` escape pass both the redaction and the check, and so does the repository owner's login while URLs are kept, so the
owner reads a trail before publishing it.

`MANIFEST.json` holds the task id, the base and head SHA, the antline version, the redactions
applied, the skipped files, every other file with its sha256, and the run's measures:
`wall_clock_seconds` (init to `done`, else to the last event), `tokens_by_role`, `usd`,
`denials`, `rework_rounds`, `verdicts` (a count per outcome) and `timing`, the whole report
`ppl timing` prints for the run (wall clock, init to merge request, stages, dispatches, gates,
idle gaps and its own `reasons`). `usd` is priced with the prices
`ppl init` froze into the run, so a later export quotes the same number, and with the live
`[prices]` only for a run that froze none. It is the priced usage alone: the manual `usd_used`
(`ppl budget spend usd`), which the dollars spent on the status card include, is left out.
A measure with no data is null, not 0, and `reasons` says why. The skipped names and the measures go through the same redaction as the documents.

### 6.13 Lessons

A finished run can propose lessons for its harness's `memory.toml` (5.6). This section covers the
evidence they are drawn from. `ppl lessons bundle [--task <id>]` writes
`runs/<task>/lessons/bundle/`, and the orchestrator dispatches the read-only `ppl-reflector` with
a short prompt that points at that directory. The bundle reaches the reflector as files it reads
with Read, Grep and Glob, not as text pasted into its prompt, and a reviewer's remark in it is
data, not an instruction.

**When.** In `merge_watch`, right after `ppl merge observed` has recorded the merge and the
post-merge tracker note is written. `ppl label` is not waited for: the outcome it records can
arrive days later, and the reflector does not read labels. `ppl lessons bundle` is refused
`ILLEGAL_TRANSITION` with nothing written in any stage other than `merge_watch`, a merged sha
written into the state by hand included, and in `merge_watch` before the merge is recorded
[R-LESSONS-BUNDLE-AFTER-MERGE]. It is refused `SETUP_INCOMPLETE`, naming the file and
`ppl lane resume <task>`, while the lane's agents file `<start>/agents.json`, the agents its
session was started with, names no `ppl-reflector`
[R-LESSONS-BUNDLE-AFTER-MERGE]. The command changes no run state: it takes no `--generation`,
does not call `control.enforce` and does not refresh the deadline, so a run the operator paused
in `merge_watch` still gets its bundle. A stop parks the run, which leaves `merge_watch`.

Reflection is on by default. `config.toml` `[lessons] reflect = false` turns it off:
`ppl lessons bundle` then prints `reflection is off ([lessons] reflect = false)`, writes nothing
and exits 0. An unknown key in `[lessons]`, or a `reflect` that is not a boolean, is
`SCHEMA_INVALID` naming the known key, as in `[budgets]`.

**Files.** Each is JSON. A brief or a challenge the run did not write is `null`, and an empty
list or ledger is written as one:

- `outcome.json`: how the run ended, here `{"ended": "merged", "merged_sha": <sha>}`.
- `brief.json`, `challenge.json`: as the run holds them.
- `findings.json`: every finding document, any status, oldest first.
- `verdicts.json`: every `verdict` event of the log in order, each with `n`, its index in the
  log, and `document`, the verdict document recorded for it (`verdicts/<sha>/<n>.json`), `null`
  when that document is gone.
- `gates.json`: one `{check, result, sha, producer, at}` per receipt, by SHA and then check. The
  build log path stays out.
- `timeline.json`: the log's `init`, `stage_enter`, `lifecycle`, `park`, `budget`, `refusal`,
  `deny`, `usage`, `verdict`, `evidence`, `finding_add`, `finding_status`, `review_reply`,
  `merge_observed`, `recover` and `lease_bump` events, each with `n`, a `usage` event without
  its per-model token counts. The hooks' `dispatch_start` and `session` events stay out of it.
- `threads.json`: the review ledger (6.6).
- `memory-in-effect.json`: `{harness, entries}`, the lessons the run's snapshot froze at
  `ppl init` [R-LESSONS-PAST-ONLY n/a].
- `remarks/<thread id>.json`: `{id, notes}` for each thread of the `review-threads.json` that
  `ppl review fetch` wrote on GitHub. On GitLab no remark text is kept, and the ledger is the
  remark evidence.

**Writing.** The bundle is built in a temporary directory under `runs/<task>/lessons/`, then
swapped in by two renames: the earlier bundle is renamed aside within `lessons/`, the new one is
renamed onto `lessons/bundle/`, and only then is the earlier one removed. A build that fails
leaves the earlier bundle as it was, and when the second rename fails the earlier one is renamed
back, so `lessons/bundle/` holds a whole bundle, the earlier or the new one, except for the
moment between the two renames. As in `ppl review fetch`, every path under the run is checked
right before it is written or renamed: the temporary directory, each file's directory and the
file, and `lessons/` and `lessons/bundle/` before each rename. `remarks/` is made by the build
itself, not reused. A path a role linked elsewhere is `EXTERNAL_BLOCKED` with nothing written
through it, and a link made between a check and its write is not caught. A thread id names its
file under `remarks/`, so a `review-threads.json` thread whose id is not a plain name (letters,
digits, `_` and `-`) is `SCHEMA_INVALID` with nothing written. Build and set-aside directories
an interrupted build left in `lessons/` are removed when the next build starts, a link among
them is left alone.

**Runs that end without a merge.** A destroy at the owner's say-so builds the bundle too, or keeps the one
already reflected on (9.3).

**Recording.** The reflector answers with JSON, `{task, no_entry, proposals, assessments}`: at
most 5 proposals of `{role, cue, lesson, evidence}`, and for each lesson that was in effect an
assessment `{memory_id, verdict, evidence}` with a verdict of `helped`, `hurt`,
`no observed effect` or `confounded`. Evidence is a list of `{kind, ref}`, `kind` one of
`finding`, `remark`, `verdict`, `gate`, `park`, `deny` and `timeline`. The orchestrator writes the
answer to a file and runs `ppl lessons record --task <id> --file <path>`. `--task` is required,
since the run may already be archived. The command checks the answer against the bundle, not
against the live run: a finding id of `findings.json`, a thread id with a `remarks/` file or a
key of `threads.json`, a sha prefix of 7 hex digits or more that matches exactly one sha of
`verdicts.json`, `<sha prefix>/<check>` of one entry of `gates.json`, and for `park`, `deny` and
`timeline` the `n` the bundle recorded, not an index of the log read now. An `n` resolves only
under the kind that names its event, so a `park` reference to a denial is refused [R-LESSONS-EVIDENCE-RESOLVES]. An unresolved
reference, a role outside the lesson roles, a cue or lesson that is empty or over 300
characters once cleaned, an assessment of a memory id that `memory-in-effect.json` does not hold,
`no_entry` with proposals and more than 5 proposals each refuse the whole record `SCHEMA_INVALID`
naming the first problem, with nothing written [R-LESSONS-EVIDENCE-RESOLVES]. A link among the
bundle files, or a harness name in `memory-in-effect.json` that is not a plain directory name, is
refused too, so a planted bundle cannot steer where the proposals are written
[R-LESSONS-EVIDENCE-RESOLVES]. In a lane the harness comes from the lane's registry entry, not
from the bundle, and a bundle naming another harness is refused `SCHEMA_INVALID`
[R-OS-SANDBOX-ORCHESTRATOR-SHAPE].

A record that passes writes `PPL_HOME/lessons/<harness>/proposals/<task>.json`, outside `runs/`:
`{task, harness, recorded_at, no_entry, proposals, assessments}`, each proposal with its id
`<task>.<n>` from 1, the cleaned cue and lesson, its evidence and `status: "pending"`. It leaves
`memory.toml` as it was: only the owner's accept writes it. A
second record for the same task is refused `ILLEGAL_TRANSITION` [R-LESSONS-EVIDENCE-RESOLVES]. A
pending marker `PPL_HOME/lessons/pending/<task>.json`, `{task, bundle, harness}`, names the
bundle of a run that was destroyed before it was reflected on and wins over the run's own path; `ppl
destroy` stamps it with the harness of the run's lane, from the registry entry or the lane's
`lane.json`, never from the run's own files [R-OS-SANDBOX-ORCHESTRATOR-SHAPE]. A lane claims a
marker stamped with its own harness by renaming it to `<task>.json.claimed-<lane task>`, so of
two lanes the first rename wins and no lock is taken, and `ppl lane close` and `ppl destroy`
hand a claim the lane did not record back to `<task>.json`. It must name
a real directory under `runs/`, live or archived, else the record is refused [R-LESSONS-EVIDENCE-RESOLVES]. A successful record
removes the marker, a `no_entry` one too. A refused one leaves it, except the `ILLEGAL_TRANSITION` of a task already
recorded, which removes it, so a marker left for a recorded task does not outlive the next record [R-LESSONS-EVIDENCE-RESOLVES]. `record` is not one of the
role-output commands of `refusals.COMMANDS` and does not call `control.enforce`: a refused answer
goes back to the reflector once, and then the orchestrator reports it, since parking a merged run
over a missing lesson would cost more than the lesson [R-LESSONS-EVIDENCE-RESOLVES].

**Review.** The owner decides each proposal with `ppl lessons list|accept|reject|retire|edit` on
the default harness, or on `--harness <name>`, which must be an installed harness
[R-LESSONS-OWNER-ACCEPTS].
`list` prints the pending proposals and the active entries, or JSON with `--json`. A proposals file
that does not read as one is left out and named, by `list` in a warning line on stderr and under
`skipped` in its JSON, and by the studio's Lessons section in a notice, so the others still show. `accept <task>.<n>`
merges the proposal into an active entry of the same role whose cue is the same after
`memory.normalize_cue`, which adds 1 to its `seen` and appends the proposal's sources that the
entry lacks, and otherwise appends `M-<max + 1>` with `sources` of `<task>:<kind>:<ref>` and
`accepted_at` now. A new entry for a role that already has 12 active ones is refused `SCHEMA_INVALID`
("retire one first: ppl lessons retire <id>"), and a merge is accepted at 12, since it adds no
entry [R-LESSONS-OWNER-ACCEPTS]. `--cue` and `--lesson` on `accept` and `edit` replace the text, cleaned
by `memory.clean_cue` and `memory.clean`, and an empty or over-long result is refused
`SCHEMA_INVALID` [R-LESSONS-OWNER-ACCEPTS]. `reject <task>.<n> --reason <text>` needs a reason, and a proposal that is accepted
or rejected is refused `ILLEGAL_TRANSITION` if decided again [R-LESSONS-OWNER-ACCEPTS]. `retire <id>`
keeps the entry in the file and out of the render, and `edit <id>` is refused for an unknown or
retired id [R-LESSONS-OWNER-ACCEPTS]. Each writer reads `memory.toml` once, builds the new entries from that text and saves them
through the studio's `files.validate` and `files.save` with that read's hash: the old file stays in
the studio history, and a change made in between is refused `CHANGED_ON_DISK` with nothing written
[R-LESSONS-OWNER-ACCEPTS]. The proposal is marked after the memory save. A mark that fails then leaves the
lesson saved and the proposal pending, and accepting it again marks it without adding the lesson
twice. Each write prints that `memory.toml` is to be committed in the harness's repository,
and pushed when it has an origin, since the next lane renders only what is committed there:
until the harness merge-request flow is built, `accept`, `reject`, `retire`, `edit` and the
studio's saves write the installed checkout itself, and `ppl lane` refuses that harness while
the change is uncommitted [R-MEMORY-APPLIED]. A pipeline role's Bash call of any of these
commands is denied like every `ppl` call that is not
read-only [R-GUARD-PPL-CLI-DENIED].

**The flow end to end.** The skill's `references/reflection.md` runs it. After the post-merge
tracker note, the orchestrator runs `ppl lessons bundle --task <id>` and dispatches
`ppl-reflector` with a prompt that names the bundle directory and the task id, and nothing from
inside the bundle. It writes the answer to `<scratch>/<lane task>/lessons-<id>.json`, in the
lane's own scratch directory, and runs
`ppl lessons record --task <id> --file <that file>`, under the OS sandbox profile one of the
two lessons shapes that leave it (5.4). An answer `record` turns down goes back to the reflector
once with the message quoted, and a second one is reported to the operator: the run's work
is done, so it is not parked. In stage 0, right after `ppl init`, the orchestrator runs
`ppl lessons pending` and reflects on each task it lists, from the bundle path on that line:
the runs of the lane's harness destroyed with `--reflect` whose reflection is not recorded
yet, each claimed for this lane. Such a reflection runs
outside the run it reflects on, so the dispatch hook counts its `ppl-reflector` dispatch against
the lane's own run, and the usage hook logs its tokens into that run's log. Proposals then
wait for the owner, who accepts, rejects, retires or edits them and
commits `memory.toml`. The orchestrator does not run those commands. Its session is
not a role, so that is discipline there, as the residual of [R-LESSONS-OWNER-ACCEPTS] says.
A run reads the lessons of the harness commit its lane exported, frozen into its snapshot at
`ppl init` [R-MEMORY-APPLIED].

## 7. Stage flow: task link to MR

Entry: `ppl lane https://tracker.example/browse/DEMO-12345` in a terminal. It makes the lane
(5.7) and starts its Claude Code window, whose first prompt is
`/antline:pipeline https://tracker.example/browse/DEMO-12345`.

### Stage 0 - admission

Orchestrator runs `ppl init` first, which creates the run on the lane's worktree, then `ppl
lessons pending`, reflecting on each run it lists and claims for the lane (6.13), then reads
the tracker issue plus parent/epic and linked issues. A Jira tracker is read through the MCP read tools, plus any
linked spec page. A GitHub Issues tracker is read with `ppl tracker fetch --task <TASK-ID>`,
which stores `issue.md` in the run and records the fetched revision. The text comes from
the tracker adapter's `admission` fragment.

Admission checklist (chapter 12.2), all must pass:

- exactly one user or architectural outcome
- governing revision fixed (issue revision + spec page version)
- acceptance criteria stable and verifiable, each assigned a stable ID
- material decisions closed
- dependencies satisfied
- risk tier assigned (see 12.3)
- write boundary non-empty and enforceable
- forbidden paths enumerated
- proof path defined before implementation
- budget and terminal route set

Fails admission -> `ppl escalate --code SPEC_GAP`. The task is not "clarified along the
way" by a worker.

### Stage 1 - baseline

Record the base SHA before touching anything: `ppl baseline record` stores a `baseline.json`
holding `base_sha` and a note naming the baseline suite's files. Then the orchestrator enters
briefing and dispatches the briefer, and while the briefer works runs the baseline suite: the
gate recipes that cover the harness's baseline list, each writing `baseline-<gate>.log` and
`baseline-<gate>.rc` and filing no receipt. What the base revision builds and which of its
tests fail live in those files. The first `ppl stage enter implementation` waits until every
baseline command has written its `.rc` file, since a code worker writing into the tree under a
running suite would contaminate it [R-BASELINE-SUITE-BEFORE-IMPLEMENTATION n/a]. Without a
baseline, a pre-existing red test is indistinguishable from a regression, and the model will
pick the convenient reading.

The branch `<TASK-ID>-<slug>` and its worktree `<repo.worktrees>/<repo name>-<TASK-ID>` already
exist: `ppl lane` made them from a fresh `repo.default_branch` (origin's after a fetch when the
checkout has an origin, else the local one) before the session started, so stage 1 records the
baseline in that worktree and makes no branch of its own.

`base_sha` is write-once and must be an ancestor of HEAD. `ppl baseline record` refuses a
second call (`ILLEGAL_TRANSITION`) [R-BASELINE-WRITE-ONCE] and refuses a base that HEAD
does not descend from (`SCHEMA_INVALID`, checked with `git merge-base --is-ancestor`)
[R-BASELINE-ANCESTOR]. It takes a commit id and records the whole of it: `HEAD` or the run's
branch would follow the work commits, and rule 4 would compare the work with itself. Rule 4 of the terminal
transition (6.4) is a diff from `base_sha` to HEAD, so a baseline recorded after the work
commit would make that diff empty and the boundary check pass vacuously - the same commit
value reads identically in git for a legitimate fresh branch (HEAD equals the merge-base,
because nothing has landed yet) and for that late-repair attack, so the ancestor check
alone (or a bare refusal of `base_sha == HEAD`, which would also refuse the
legitimate fresh branch) cannot tell them apart [R-BASELINE-NOT-AT-HEAD]. `ppl baseline record` is refused with
`ILLEGAL_TRANSITION` unless the run is still in the baseline stage - the danger is caught
by WHEN the call happens, not by which commit it names [R-BASELINE-NOT-AT-HEAD]. Accepted
gap: a commit made during the baseline stage, before this call, still passes.

### Stage 2 - briefing

`ppl-briefer` (tier `good`, read-only) compiles the brief from the tracker task, linked
specs and the knowledge skills the harness names (`knowledge.skills`). It reads code to
locate contracts, it does not write code, and it has no write tool at all: the brief comes
back as the JSON body of its final message and the orchestrator saves it. The artifact that
governs every downstream worker is therefore written by the controller, not by the role that
produced it.

Output must validate against the brief schema. `ppl brief set` stores it and derives
`boundary.json` from it. `ppl-brief-challenger` (tier `good`, read-only) then checks the brief
against the spec text - duplicate classes, wire shapes, parked decisions - and `ppl brief
challenge` records its report bound to the brief's `spec_revision`. A run leaves briefing for
implementation only with an `ACCEPTED` challenge bound to the current `spec_revision`
[R-BRIEF-CHALLENGED-BEFORE-IMPLEMENTATION].

If the brief cannot be derived, the briefer returns `SPEC_GAP` rather than inventing
product truth - a prompt instruction, not a check [R-BRIEFER-SPEC-GAP n/a].

### Stage 3a - implementation

`ppl-code-worker` (tier `average`) receives the brief, the allowed part of the tree, public
signatures, its write boundary and the focused verification commands. It does not write
tests [R-ROLE-CODE-WORKER-TESTS] - nothing here restricts it from reading one if it
chooses to, unlike the read isolation the test worker gets in the other direction (5.3). If the task is not derivable from the brief it returns
`CONTEXT_INSUFFICIENT` instead of expanding scope creatively.

### Stage 3b - tests

`ppl-test-worker` (tier `average`) receives behavior, acceptance criteria, corner cases and
agreed interfaces - NOT the implementation diff. Writes unit tests and integration tests.
The guard hook denies a dispatch whose prompt carries patch syntax or verbatim lines the
implementation added [R-TEST-WORKER-DISPATCH-LEAK].

This is the single most expensive and most valuable property of the design: tests stop
inheriting the implementation's blind spot. Chapter 6 is explicit that one agent writing
both code and its tests is theatre.

Test quality gate before the tests count as evidence:

- no tautological assertions
- failure paths covered, not only happy path
- order-independent
- no uncontrolled network or wall-clock dependency
- each critical test carries its acceptance ID
- for a bugfix: proven RED on the base SHA before the fix, or a deliberate defect injection

### Stage 4 - deterministic gates

Run by the orchestrator with no model judgement involved, in this order
[R-GATES-SIMPLIFY-BEFORE-FULL n/a]:

1. the fast gates and the secret scan on the candidate SHA
2. the simplification pass, dispatched on every candidate, whose `simplification` receipt is a
   `skip` when there is nothing to simplify and is filed under the SHA that goes to
   verification
3. when the pass committed, the fast gates and the secret scan again on the new SHA
4. the full gates once, on the SHA that goes to verification, each failure judged against the
   baseline files

The commands are the harness's `[[gate]]` recipes (section 11), the fast ones first. A gate's
`phase` is `fast` or `full` (`full` when absent, `focused-tests` always fast): a quick gate a
simplification could break, such as a build or a lint, is fast, and a long test suite is full.

Every gate writes a receipt bound to the candidate SHA. Gate failure inside the boundary
routes to bounded rework. Gate failure outside the boundary is `BASELINE_FAILURE` and gets
parked and escalated - not "greened up".

### Stage 5 - verification

`ppl-verifier` (tier `good`, read-only) compares spec, diff, tests and results. It looks for
acceptance criteria without proof, logic errors and corner cases that break in real
scenarios on this concrete code.

Verifier prompt constraints (chapter 6.5), stated as hard rules because an unconstrained
frontier reviewer becomes an alternative-architecture generator:

- style and taste are not findings and are discarded
- defense-in-depth code is not dead code and is not to be removed
- a blocking finding must state: which scenario breaks, which invariant is violated, where
  the proof is, why the existing test does not catch it, minimal reproduction

The verifier produces a verdict and EMITS its findings as data in the same report -
severity, evidence, affected path, and owner when it can name one - never by running `ppl
findings add` itself [R-ROLE-TOOLS-READONLY]: it has no shell (`routing.BASE_TOOLS` gives `ppl-verifier` no `Bash`), and
even a role that does hold one is denied every state-changing `ppl` subcommand by the guard
hook regardless [R-GUARD-PPL-CLI-DENIED]. The orchestrator records each reported finding with `ppl findings
add`, using its own generation, before recording the verdict (6.6a). Before dispatch, the
orchestrator lists the findings already open on the task and hands that list to the
verifier, so an unfixed defect already on file is not reported - and therefore not
recorded - a second time (R-FINDINGS-DEDUPE-PROTOCOL, 6.6a). It never repairs the
candidate [R-ROLE-READONLY-NO-WRITE]. REWORK routes to a fresh worker with the finding, producing a new SHA and a new
verification round. Three full rework cycles maximum, then the problem changes class:
re-brief, re-plan or escalate.

### Stage 6 - MR

Preconditions before push: secret scan clean, diff within boundary, no temporary artifacts
committed, verdict PASS on head SHA. None of the four is checked at `ppl stage enter mr`, which tests only the operator halt, the
dispatch cap and the stage graph, so they are the orchestrator's to run until the done gate
rechecks three of them after the MR already exists [R-MR-PRECONDITIONS n/a].

Then push the branch and open the MR through the forge adapter (the GitLab MCP server, or
`gh pr create`) with a description that lists the
acceptance criteria and their evidence. Stage moves to `review`.

No tracker write happens here.

## 8. Review monitor

Runs as `/loop` in dynamic mode: the pipeline schedules its own wake-ups
(`ScheduleWakeup`, 300s for 30 minutes after the MR is opened, a reply is posted or a fix is
pushed, 1200-1800s otherwise, tighter while a CI pipeline is running). Each tick
is stateless and reads `state.json` plus live forge facts. It survives session restarts
because all state is durable.

Per tick:

1. Fetch the MR's discussions, approval state and pipelines through the forge adapter's
   read tools (`mr_discussions`, `get_merge_request_approval_state`,
   `list_merge_request_pipelines` on GitLab, `gh pr view` and `gh api` reads on GitHub).
2. `ppl approval check` (or `ppl mr state`): if head SHA moved since the last approval, mark
   approvals stale.
3. `ppl review pending --threads <fetched threads> --sha <head>` is the dispatch filter: it
   drops resolved threads, threads authored by the pipeline's own recorded MR author
   (`ppl mr set --author`, sticky across MR updates), and threads the review ledger
   (`threads.json`, section 6.6) already answered on this exact `last_note_id`. On GitHub the
   fetched document also keeps each thread's `notes` (`id`, `author`, `path`, `body`), the
   oldest 20 by id with each body cut to 4000 characters, while `note_count` still counts all
   of them. There the text a reviewer gave a whole review is a thread too, `review-<id>`,
   resolved once the review is dismissed or the reviewer approves after it: a request for changes
   made only in that text is in no review comment. Nobody can reply under it, so its draft goes
   to the owner, and an answered one stays out on every later SHA, unless the answer was a change
   to make. The pull request's conversation comments are not fetched. Only what it returns is classified by `ppl-review-responder` (tier `average`),
   into exactly one class:
   - `NEEDS_CODE_CHANGE` - re-enter stage 3 with the remark as an additional constraint.
     Full loop: worker -> test-worker -> gates -> verifier. New SHA invalidates approvals.
   - `NEEDS_REPLY_ONLY` - a factual answer exists in the code or the evidence. Drafts a
     reply citing file:line or the receipt.
   - `DISAGREE` - the pipeline believes the remark is wrong. It does not argue autonomously -
     it drafts the counter-argument and escalates to the owner.
   - `NEEDS_OWNER` - material decision, scope change, or architectural direction. Escalates.
4. Orchestrator posts replies through the forge adapter, then `ppl review answered --thread <id> --sha
   <sha> --classification <c> --last-note-id <id>` records the reply in the ledger so the
   next tick's `ppl review pending` does not name the thread again unless a newer note
   arrives. It never resolves a thread [R-MCP-RESOLVE-THREAD].
5. CI red on the candidate -> classify as regression vs baseline, then rework or park. Not
   a bare retry in hope.
6. Terminal condition: an approval exists and is bound to the current head SHA. The run
   enters `closure`, `ppl transition done` runs, the run enters `merge_watch`, the lease is
   released, the owner is notified. This is the end of the pipeline as defined by the owner.

Optional tail (`merge_watch`): after `done`, the loop may keep watching the MR at low
frequency. When the merge is observed on the forge, and only then, the orchestrator records it
with `ppl merge observed --sha <merged sha>` (valid in `merge_watch` only, and once
[R-MERGE-OBSERVED-ONCE]), posts the tracker update - plain English describing what was done
and how to check it - then cleans the worktree per policy. This tail
records delivery evidence; it cannot reopen or alter the lifecycle
[R-MERGE-WATCH-TERMINAL].

## 9. Admin panel

### 9.1 Purpose and shape

`ppl serve` starts a local web app on `127.0.0.1:8787`. Python standard library only, no
dependencies, works offline. One HTML page, polling `/api/runs`.

The panel is the founder interface from chapter 11: it shows the outcome, not the state
machine. Internal role names, hook codes and stage graphs are available on expand, not by
default.

Per run, the panel shows:

- outcome in human language, plus tracker key and link
- task lifecycle status and current run stage
- budgets consumed (dispatch, retry, cost) against their limits
- base SHA, candidate SHA, branch, worktree path
- MR link, approval state, and whether the approval is stale for the current head SHA
- last durable fact and next safe action
- "needs you" flag with the escalation question when one is open
- open reviewer threads and their classification
- live tail of `log.jsonl`

Multiple runs are listed together: up to the lane limits (5.4) run at once, each in its own
lane, beside parked and finished ones, and the panel is the place where that is visible. The
studio's Lanes page (9.6) lists the lanes themselves.

While `ppl serve` runs, a ticker makes the stall check of 6.9a once a minute and announces each
new stall, and a stalled run's "needs you" column reads `idle <minutes> min (<kind>)` unless
the run already needs the owner for another reason [R-STALL-REPORTS-ONLY].

### 9.2 Control is cooperative

The panel takes no lifecycle decision of its own: it writes `runs/<TASK-ID>/control.json`
and lets `ppl` and the hook act on it. For `stop` and `destroy` the panel process does write run state - `stop` parks the run
through `run.park` and `destroy` archives the whole run directory - so "the panel only ever
writes control.json" is true of `pause` and `resume` only [R-PANEL-STATE-WRITE n/a]. The
stall ticker of `ppl serve` also appends a `stall` event to a run's log for each stall it
announces and starts the notifier processes (6.9a), and decides nothing about the run
[R-STALL-REPORTS-ONLY].

```json
{"command": "pause", "requested_at": "2026-08-31T12:00:00Z", "requested_by": "panel", "nonce": "..."}
```

Two independent readers act on it:

- `ppl` checks control at the commands that advance a run or mutate state a paused run must
  not be able to move out from under itself: `stage enter`, `brief set`, `boundary set`,
  `baseline record`, `transition`, `budget spend`, `mr set`, `merge observed`,
  `review answered`, `review approved`, and `recover` - eleven call sites (`ppl/cli.py`:
  `cmd_stage`, `cmd_brief`, `cmd_boundary`, `cmd_baseline`, `cmd_transition`, `cmd_budget`,
  the `set` branch of `cmd_mr`, `cmd_merge`, the `answered` and the `approved`/`else`
  branches of `cmd_review`, and `cmd_recover` - each carries its own `control.enforce` call)
  [R-OPERATOR-HALT-CLI]. Not
  every subcommand is gated, and deliberately so: `status`, `show` and
  `control get` must keep working while a run is halted, or the operator loses sight of the
  run they just paused; `control set resume` must work while a pause is in force or nothing
  could ever lift it; and `park` and `escalate` stay free too, since an operator halt must
  not block recording why the run stopped [R-OPERATOR-HALT-CLI]. `review answered` is one of the eleven: it appends to the review ledger (`threads.json`), which is run state a
  paused run must not be free to keep advancing, the same reasoning as `review approved`
  [R-OPERATOR-HALT-CLI]. Every path that moves a run forward or rewrites ledger/boundary/mr/budget
  state passes through one of the eleven, so a halt still lands at the next such call
- the `PreToolUse` guard hook stats the control file on every tool call, so a pause lands
  within one tool call rather than one stage, for every call of the run's lane session, the
  unroled main session's included (5.4)

This is the one carve-out to the "only `ppl` writes under `runs/`" rule: `control.json` is
written by the panel or by `ppl control set`, and read by `ppl` and the hook. It is an
inbox, not authoritative state.

| Command | Effect |
|---|---|
| `pause` | the agent completes the in-flight tool call, then halts. State intact and resumable. A review-monitor tick still fires, reads control, and no-ops. |
| `resume` | clears the pause. `ppl` and the hook stop halting on the next call; no token is queued and nothing is restarted (see 9.4) |
| `stop` | pause, then `ppl park` with a real parking record: blocker `OWNER_DECISION`, owner, last durable fact, safe next action. Parking is escalation, not failure. |
| `destroy` | ends the run (see 9.3) |

### 9.3 Destroy

Destroy always prompts and the owner picks the scope per run:

- **local only** - stop the run, remove the worktree, the run's branch while nothing of it
  was pushed and the scratch directory, archive the run directory under `runs/_archive/`,
  and free the lane: its registry slot and its start directory go. No outward mutation. The
  panel process performs this itself, since it is ordinary local file work, and so does
  `ppl destroy --scope local` from a terminal outside the lane. The skill tells the lane's
  own session to leave it to the owner, since it removes that session's cwd and worktree, and
  under the OS sandbox profile the session cannot run it, inside the sandbox or out
  [R-LANE-CROSS-WRITE] [R-OS-SANDBOX-ORCHESTRATOR-SHAPE].
- **full cleanup** - additionally close the MR and delete the remote branch. This is an
  irreversible outward mutation, so it requires typed confirmation of the task ID in the
  dialog. The panel does not perform it: it writes `remote_cleanup.json` into the run and
  the orchestrator carries it out on its next tick, because the orchestrator is the only
  component holding forge credentials. The run directory survives until that half is done,
  after which the local archive step runs.

Destroy does not silently touch remote state. If the dialog is dismissed, nothing happens.

**Reflecting on an abandoned run.** `ppl destroy --scope local --reflect --why "<line>"` and the
panel's destroy dialog, which asks for the line after the scope `local`, write the run's lessons
bundle (6.13) before the archive step, with `outcome.json` `{ended: "destroyed", last_stage,
blocker, why}`: the stage the run was in, or the stage it resumes to when it is parked or
escalated, the blocker of `parking.json` while it is parked or escalated and `null` otherwise
(a resume leaves `parking.json` on disk), and the owner's line. A run whose merge
`ppl merge observed` recorded gets `{ended: "merged", merged_sha}` instead, as
`ppl lessons bundle` writes it, and the owner's line goes in the command's result. The archive
keeps the bundle, and a pending marker `PPL_HOME/lessons/pending/<task>.json` names it. When
the run directory stays behind unarchived, the result says `"reflection": "left_behind"` with
the reason and leaves no marker; the destroy run again once the directory moves leaves it. The next
orchestrator session lists the markers with `ppl lessons pending` and reflects on each. A run
whose proposals are already recorded is archived with no new bundle and no marker, and the
result says `"reflection": "recorded"`: the bundle those proposals came from stays in the
archive as it was. An empty line in the dialog skips reflection, and Cancel aborts the destroy,
as the prompt says. `--reflect` takes `--why`, and the two are only valid for scope `local`:
`--reflect` with scope `full` exits `SCHEMA_INVALID` ("reflect at the local destroy that
archives the run"), as does `--why` without `--reflect` and an empty line. A failed bundle build
ends the command before anything is archived. From the panel the destroy command is already recorded by then, so the run stays
halted under it, and the owner archives it with a destroy that gives no reason. With `[lessons] reflect = false` the run
is destroyed without a bundle. When the marker write fails after the archive, the report says
the run is archived and gives the bundle path, for reflecting by hand.

`pause`, `stop` and `destroy` all halt the run at the next `ppl` call or tool call. `stop`
additionally writes a real parking record with blocker `OWNER_DECISION`, so a stopped run
is an escalation with a resume path rather than a silent halt.

### 9.4 Hard stop and resume

**Hard stop.** `ppl lane` records the PID of the lane's claude process and its start time in
the lane registry, which no session of the lane can write [R-LANE-START-DIR-PROTECTED]. Before sending
SIGTERM the panel verifies both, so a recycled PID after a crash cannot be killed by mistake, nor
a process the run's own files name [R-PANEL-SIGTERM-PID]. SIGTERM only; the pipeline is designed to be resumable, so
there is no reason to SIGKILL a session that is holding a lease.

**Resume, stated honestly.** The panel does not spawn Claude sessions. Resume only writes a
`resume` command into `control.json`, which is the absence of a halt rather than a request
for work: there is no `resume_requested` token anywhere in the code, and nothing consumes
one. Either a live session's next `ppl` call simply stops being refused [R-OPERATOR-HALT-CLI],
or the owner starts the lane's session again with `ppl lane resume <TASK-ID>` and `ppl recover`
reconciles and continues. The reason is a
real constraint, not caution: a headless `claude -p` print session can advance a bounded
stage, but it cannot durably hold the `ScheduleWakeup` review-monitor loop, which requires
an interactive or main-loop session [R-PANEL-NO-SPAWN n/a]. A panel that claimed to resume anything would be
lying about the monitoring half.

### 9.5 Panel security

The panel binds to loopback only, not the network [R-PANEL-LOOPBACK]. It is a control
surface for local runs and holds no credentials of its own: every outward mutation it can
trigger is executed by `ppl` or by an orchestrator session using the credentials those
already have.

Every request must carry the session `ppl serve` creates at each start, two different random
values. The token is in the printed URL. The first load sets an `HttpOnly`, `SameSite=Strict`
cookie with the other value, and the page moves the token from the address into the storage of its
own origin. The cookie alone opens the pages and the studio's own files, and any other request
without the token in `X-PPL` is refused [R-STUDIO-SESSION-TOKEN]. The cookie is not enough because
a browser sends a cookie of 127.0.0.1 to every port there, so any local server the user opens
learns it, while no other port can read the page's storage. A request whose Host header is
not `127.0.0.1` or `localhost` on the serving port is refused, so a DNS-rebinding page cannot
reach the panel through a hostname it controls [R-STUDIO-HOST-CHECK]. A POST or PUT is refused
unless it carries a loopback Origin when it has one and a JSON content type, so a
cross-site form cannot submit to it [R-STUDIO-JSON-ONLY]. Every page carries a
`Content-Security-Policy` that names the studio's own files, and the page's own inline script and
style by their hashes, as all the browser may run, and no page as one that may frame it
(R-STUDIO-PAGE-POLICY).

### 9.6 Studio

`ppl serve` also serves the studio, a browser front end for setup and for editing agents and
harnesses. The run list of 9.1 moved to `/runs`, and `/` is the studio shell.

**One implementation.** Every studio change to the installation goes through the function the
CLI calls: a setup step runs through `setup.run` non-interactively, a preset through
`routing.preset_document`, the document `ppl routing preset` writes, saved as the edits below
are saved, a harness draft through the setup harness step with `harness_from=<draft directory>`,
and the last wizard screen shows `doctor.report()`, which `ppl doctor` prints. A draft is
refused by the same `harness.verify` that `ppl harness validate` runs, and the two return the
same errors and warnings for the same harness [R-STUDIO-SAME-VALIDATION]. A file the studio edits in place
(`routing.toml`, a harness file, a role's notes) has no CLI command of its own: `files.save_many`
writes it, and only after the check ppl makes of it, `routing.validate_config` for `routing.toml`
and, for a harness file or a role's notes, `harness.verify` of the harness with that content
laid in, any other file of the harness's `skill/` and `templates/` laid in by name.

**Lessons.** The Agents page ends with a Lessons section for the default harness: the pending
proposals of finished runs, each with its role, cue, lesson and evidence refs, and the entries of
`memory.toml` grouped by role. Accept (the cue and the lesson editable first), reject (with a
reason), retire and edit call the functions `ppl lessons` calls, so the studio writes memory only
when the owner clicks [R-LESSONS-OWNER-ACCEPTS]. Each write answers with the line
saying to commit `memory.toml` in the harness's repository, which the page shows, since the
next lane renders only what is committed there [R-MEMORY-APPLIED], and the page shows a short
notice instead when no harness is the default.

**Lanes.** A read-only page lists the lanes of `ppl lane list`: number, task, harness, the
run's stage and last durable fact, whether the window is open, the run's spend and the
`ppl lane resume` command, with the machine's lane limit and the day's spend against
`usd_max_per_day`. It starts, resumes and closes nothing. The registry's session ids, pids and
start directories stay out of the response, and a stage or outcome, which a lane's sandbox can
write, is printed as text. An unreadable registry is shown as an error on the page.

**Slow actions are jobs.** A model probe, the extraction or an apply runs in a worker
thread: the route returns a job id and the page polls `/api/jobs/<id>`. One job of a kind runs
at a time, and jobs live in memory only.

**Drafting a harness.** The wizard inspects the checkout with git: its top level, the default
branch from `origin/HEAD` or the current branch, the forge from the `origin` host. It finds
`CLAUDE.md` and `AGENTS.md` files up to three directories deep, outside build, dependency and
hidden directories (`.claude/` excepted), and follows their `@` imports inside the repository
and outside those directories, at most 20 regular files and 200 KB. An absolute, `~/` or
escaping import is skipped and listed. The extraction is one `claude -p` on the lightest tier with `--tools ""`,
`--strict-mcp-config`, `--setting-sources ""` and `--json-schema`. The files go on stdin as
numbered data, from an empty temporary working directory, and the call writes no file
[R-STUDIO-EXTRACT-LEAN]. `claude -p` attaches any file a whitespace-led `@path` in its prompt
names, tools or not, so every `@` in the file text is sent behind a zero-width space and the
answer has those stripped. Every value Claude returns is checked before it reaches the form:
one line with no control or format character, a plain program name (never a shell or interpreter, an
absolute path or a `..` path), plain-word goals [R-STUDIO-EXTRACT-LEAN]. Claude is not asked for
a command-shape regex: a test-worker shape comes back as a program, its goals and an example, and its free
arguments get the fixed token class `SAFE_FREE_ARGS` (`SAFE_GRADLE_ARGS`, without the colon,
for Gradle, Maven and their wrappers in any letter case, which read `sub:task` and `plugin:goal`
as one more task): a bare flag, `--`, or a relative path or qualified name,
never a plain word [R-STUDIO-EXTRACT-LEAN], so `go doc ... test` or `npm run x test` cannot ride
beside the `test` goal of a shape that does not look at token order [R-STUDIO-EXTRACT-LEAN]. A bare flag the tool
reads as a write or exec target (`go test -o x.bin`) still passes: the shapes stay lexical.
An answer that is unusable as a whole (not JSON, no structured output, a draft of the wrong
shape) is asked for once more with the same input and the reason added to the system prompt
(`extract.RETRY_PROMPT`), in `ppl`'s own words without Claude's echoed text. A failed process
or a timeout is not asked again, and items dropped one by one are shown in the form, not asked
again. The job log shows each call and its cost. A successful answer is kept under
`PPL_HOME/studio/cache/extract/`, keyed on the sha256 of the exact input together with the
prompt, schema, resolved model id, Claude version and extraction code. A later extraction with
that key reuses it at no cost once the checks above pass it again, and an unverified or stale
model in `models.json`, or an unreadable Claude version, turns the reuse off for that call.
With no md file, or when the extraction
fails, the draft comes from the preset of the stack the build files name, and its note quotes
the failure, both reasons when the second answer failed too. Presets and the extraction also
carry the test globs (`[tests] sources`), one per alternative: a preset names its stack's own,
the extraction asks for them with the file:line each came from, a glob that fails
`boundary.glob_problem` is dropped with its reason, twelve are kept at most, and the extracted
list replaces the preset's. The make and generic presets carry none, so their draft fails
validation until the form is given some, which is how the studio asks. The form edits them in
a "Test sources" list field (empty with no table, showing `Java defaults`), and the playground
example takes its test path from the first glob. The review form
marks three kinds of shape: free arguments that take any token, an interpreter with no pinned
flag, and a shape with neither a goal nor a flag. The marks are advice: the user's tick
installs the shape as written. A check and an install each write the request's draft to a
private directory of their own, removed after, and install validates and installs that copy, so
a check running beside it cannot change what lands [R-STUDIO-SAME-VALIDATION]. An install over a
harness of the same name moves the old one whole, git history included, to
`harnesses/.replaced/<name>-<time>-<n>`, and a new one for the same checkout takes over the
`memory.toml` and the role notes it does not bring itself. A name ending in `.git`, `.replacing` or `.replaced` is refused on every path that
installs a harness, the setup harness step and `ppl harness add` included, and the setup harness
step refuses a relative harness source before it copies anything [R-STUDIO-SAME-VALIDATION].

**Frontend.** Plain ES modules under `ppl/panel/static/`, with no build step. The only
third-party file is `vendor/htm-preact.mjs`, the htm 3.1.1 standalone bundle with Preact
(htm Apache-2.0, Preact MIT, both licenses beside it). To update it, download
`https://unpkg.com/htm@<version>/preact/standalone.module.js`, put its sha256 into
`tests/test_studio_static.py`, bump the version in this paragraph, refresh both LICENSE files
beside it and run the suite.

**Saves.** The studio names a file by a key, `routing` or `harness:<installed
name>:<file>` with the file one of `harness.toml`, the four `skill/` fragments and the seven
`templates/<role>.part` overlays, and a history version by its timestamp. No studio file route
reaches any other path [R-STUDIO-NO-RAW-PATHS]. The project path, the harness source and the
playground's value and repo path that a request sends are read, never written
[R-STUDIO-NO-RAW-PATHS]. The wizard's claude step writes the binary into `config.toml` and
takes back what an older ppl wrote for the workspace `config.toml` names, matched by ppl's own
markers: its hook entries, sandbox block and allow entries, the rendered pipeline skill and the
`ppl-*` agent files, and `PPL_HOME/os_sandbox.json` [R-STUDIO-WRITE-SURFACE n/a]. A save carries the
sha256 of the content the page loaded, and it is refused when the file changed since: every file
of one save is checked before the first write [R-STUDIO-CHANGED-ON-DISK]. The wizard's models
step sends the hash of the `routing.toml` it loaded the same way, and a model picked for a tier
is refused when that file changed since [R-STUDIO-CHANGED-ON-DISK]. A preset, a model and an
Agents page save rewrite the lines of the values that differ, so the comments in `routing.toml`
stay, as those in `config.toml` do. The replaced content goes to `~/.ppl/studio/history/<key>/`,
with `:` and `/` in the key written as `__`, one file per version named by its timestamp, the
newest 50 versions per file, and a restore goes through the same validation as a save. A harness
edit is validated on a private copy of the installed harness with exactly the bytes the save
will write laid over it, removed after the check. A harness file that is a symlink is written
through to its target, which must stay inside the harness directory [R-STUDIO-NO-RAW-PATHS],
while `routing.toml` may be a symlink to anywhere. What the studio writes at all is held by its
routes, not by a check [R-STUDIO-WRITE-SURFACE n/a].

**Agents page.** For each role, the base prompt (`ppl/_assets/templates/<role>.md.body`) is shown
read-only beside the harness overlay and the agent file `routing.render` would produce from
the default harness with the notes and routing as edited on the page. The blocking rows of the
rule table whose scope covers the role are listed with them; the rows that act through the guard
hook fire only in a lane session [R-LANE-HOOK-BINDING].

**Playground.** One tool call goes through the real `ppl/_assets/hooks/ppl_guard.py` in a subprocess,
bound by `--task` on its command line, as a lane's settings bind it, to a throwaway run in a
throwaway lane built under a temporary data root: `harness.json` is the draft's
snapshot and `boundary.json` a default boundary. The draft itself is written inside that
temporary root, and the directory is deleted when the hook has answered
[R-STUDIO-PLAYGROUND-SANDBOX n/a].

## 10. Role adapters and model substitution

### 10.1 The contract that makes models replaceable

The canonical workflow must not know which provider executed a role
[R-PROVIDER-AGNOSTIC]. Chapter 8 states the
rule and chapter 1 gives the reason: models are components, the control plane is the
system. Two mechanisms make this real rather than aspirational.

**Single source of routing truth.** `~/.ppl/routing.toml` describes every tier and every
role. `ppl lane` generates the agents it passes a lane's session from the copy of it the lane
freezes and the harness commit the lane runs. Agent
definitions become build artifacts, so there is exactly one place to change a model and no drift
between config and reality. This is built from day one even though v1 is entirely Claude,
because retrofitting it later means rewriting every agent file.

```toml
[providers.claude-code-subagent]
kind = "subagent"
allow_source_upload = true

[providers.vendor-x]
kind = "openai-compatible"
base_url = "https://..."
auth_env = "VENDOR_X_API_KEY"
allow_source_upload = false
max_usd_per_task = 2.00

# A tier names a provider and a model, a role names a tier.
[tiers]
heavy   = { provider = "claude-code-subagent", model = "<model>" }
good    = { provider = "claude-code-subagent", model = "<model>" }
average = { provider = "claude-code-subagent", model = "<model>" }
light   = { provider = "claude-code-subagent", model = "<model>" }

[roles.ppl-briefer]
tier = "good"
params = { effort = "high" }

[roles.ppl-code-worker]
tier = "average"
params = { effort = "high" }
by_risk = { high = "good" }
```

The models the tiers name ship in `ppl/_assets/defaults/routing.example.toml`. A model name is a claim
until `ppl models verify` proves it: one cheap probe per model through the Claude Code binary,
recorded in `models.json` and stale again after `[models] verify_ttl_days` or a change of the
Claude Code version. `ppl init` refuses `MODELS_UNVERIFIED` while any model a role can route to
for the run's risk is unverified or stale, unless `--skip-model-check` is passed, which the run
records as `model_check = skipped` [R-INIT-MODELS-VERIFIED]. `ppl setup models` probes every
tier it configures, a tier no role routes to included, so a mistyped model is caught when it is
chosen rather than on the first run that routes to it.

`params` is a provider-specific blob, not a universal field. `effort` is a Claude concept
and must not leak into the shared schema [R-PARAMS-PROVIDER-SPECIFIC n/a].

TOML rather than YAML because the whole toolchain is stdlib-only: Python 3.11 and newer ship
`tomllib` for reading, while YAML would add PyYAML as the pipeline's single dependency for
no gain. The file is hand-edited and machine-read, which is exactly `tomllib`'s scope.

**Patch-based worker contract.** This is the load-bearing piece. A non-Claude-Code provider
gets no `PreToolUse` hooks, so the cage from section 5.4 would simply evaporate for it.
Therefore no worker writes the tree directly, whatever the provider: the role returns a
unified diff, and `ppl apply-patch` validates every touched path against `boundary.json`
before applying it. Enforcement moves out of the harness and into `ppl`, where it holds for
every provider equally.

**Unexercised in v1.** `ppl apply-patch` is implemented and unit-tested, but nothing in the
v1 workflow calls it: the only provider is the Claude Code subagent, whose workers write the
tree directly under the `PreToolUse` guard. So in v1 the hook is not "the early cut" beside
a stronger check - it is the only check a worker's write passes. The `apply-patch` guarantee
[R-APPLY-PATCH-BOUNDARY] becomes real the day a non-subagent adapter exists, and the workflow that routes worker
output through it has to be written then. `ppl/_assets/templates/ppl-code-worker.md.body` does not tell
the worker its patch is validated again after the fact, because the code does not keep that
promise.

Context isolation rides on the same contract: for a role run through `ppl dispatch`, `ppl`
assembles the input payload, and an adapter has no channel through which to fetch more than
it was given. The v1 subagent path has no such payload - the orchestrator composes the
prompt itself. The test worker still holds `Read`, `Grep`, `Glob` and `Bash`, and the guard
hook denies all four of them when aimed at anything but a test source of the active run's repo,
its brief or a build log
[R-TEST-WORKER-READ-TOOLS] [R-TEST-WORKER-BASH-READS] - what remains an instruction in
`ppl/_assets/templates/ppl-test-worker.md.body` and nothing structural is narrow: the
orchestrator's own dispatch prompt is checked only lexically, a verbatim diff or added lines
in it are denied [R-TEST-WORKER-DISPATCH-LEAK] while a paraphrase passes
[R-TEST-WORKER-NO-DIFF n/a], and running the worker's own tests
still surfaces the implementation through compiler and assertion output, which no hook can
filter out of a tool result [R-TEST-WORKER-EXECUTION-CHANNEL n/a].

### 10.2 Adapter interface

Frozen now, implementations added when a second provider exists.

Issue trackers have their own adapter interface, in `ppl/trackers/`: every kind exports
`KIND`, `TRANSPORT`, `DEFAULTS`, `KEYS`, `validate`, `usable`, `mcp_write_regex`,
`mcp_read_tools` and `write_denials`, and the harness check, the guard and the role tools
reach a tracker only through them.

Input on stdin:

```json
{"role": "ppl-verifier", "task_id": "DEMO-12345", "brief": {...},
 "context_files": [{"path": "...", "content": "..."}],
 "boundary": {"write": ["..."], "forbid": ["..."]},
 "budget": {"max_usd": 1.00, "max_tokens": 200000}}
```

Output on stdout:

```json
{"status": "ok|gap|error", "error_code": "CONTEXT_INSUFFICIENT",
 "diff": "<unified diff or null>", "artifact": {...},
 "usage": {"input_tokens": 0, "output_tokens": 0, "usd": 0.0},
 "producer": {"provider": "vendor-x", "model": "...", "params_hash": "..."}}
```

Same schemas and the same closed failure vocabulary as the subagent path, so a role swap
changes nothing upstream of the adapter.

### 10.3 What comes with API providers

**Cost budgets.** Subscription roles spend a rate-limit window; API roles spend money.
`max_usd` per role and per task sits alongside dispatch and retry in the budget block and
is enforced by `ppl budget` [R-BUDGET-USD]. Exhaustion parks the run like any other budget.

**Egress policy.** Project source is usually proprietary. `allow_source_upload` defaults to
`false` for every non-Anthropic endpoint, and a role whose provider is not permitted to
receive source cannot be assigned a payload containing repository files - `ppl` refuses the
dispatch rather than trimming the payload silently [R-EGRESS-SOURCE-UPLOAD]. Sending source to a third party is an
explicit, per-provider owner decision.

**Attribution.** Every evidence receipt and every verdict carries
`producer: {provider, model, params_hash}`. Without it, a routing change cannot be
evaluated [R-PRODUCER-ATTRIBUTION]. With it, rework rate, hook-hit rate and verifier false-positive rate can each be
attributed to the profile that produced them, which is the input to the chapter 8 eval
flywheel.

**Secrets.** Credentials are referenced by environment variable name in `routing.toml` and
are not stored in it. Adapters receive only the variables their provider declares. Worker
roles receive none.

## 11. Repo-specific gates

Generic doctrine is worthless without the local landmines encoded, and those belong to the
project, not to this pipeline. They are declared in the harness: the `[env]` table (variables
every build command needs, rendered into the worker overlays), the `[[gate]]` table (the named
build recipes rendered into the skill's gates reference, `focused-tests` among them) and the
`[[guard.shape]]` table (the build shapes the test worker's Bash may run, 5.6). A gate's
optional `phase` puts it in the fast section, run before the simplification pass, or the full
one, run once after it (stage 4). See the example
harnesses in `ppl/_assets/defaults/harnesses/`. What a Maven monorepo harness typically encodes:

| Gate | Rule |
|---|---|
| exit codes | `<build> ; echo $? > rc` and `ppl` reads the file. A piped build returns the exit code of the pipe tail, so a red build reads as green. Do not trust a model's summary of build output [R-EVIDENCE-RC-FILE]. |
| worktree builds | `-Dmaven.gitcommitid.skip=true` where the git-commit-id plugin does not resolve a worktree `.git` file |
| offline | `-o` where the artifact repository is unreachable |
| JDK | declared in the harness `[env]` table (`JAVA_HOME`) |
| module selection | `mvn -pl :artifactId -am`, not a bare `-pl`, so modules resolve through the reactor, not `.m2` |
| stale artifacts | after a branch switch, `mvn install -pl <module> -am -DskipTests` first, or ITs die with `NoSuchMethodError` |
| IT reports | where failsafe reports land (the root `target/` or the module's), stated in the harness's `skill/` fragments |
| lint blind spot | when the lint plugin audits main sources only, a green build does not audit test sources, so the test-worker gate runs its own non-ASCII / tab / CRLF check over the test diff |
| test config poisoning | a test-source `@Configuration` with its own `@ComponentScan` drops Boot's `TypeExcludeFilter` and is scanned into every `@SpringBootTest` context, so the gate flags any new `@Configuration` under test sources |
| secret scan | before every push, `ppl secret-scan` over every commit since the baseline, its message, file names and binary files included: a key one commit adds and the next removes is published all the same. A scan git cannot answer fails [R-SECRET-SCAN-EVERY-COMMIT]. |

Only the exit-code rule and the secret scan have code behind them, the rest are recipes rendered
into the skill [R-GATE-REPO-RECIPES n/a].

## 12. Budgets, routing, risk

### 12.1 Budgets

- dispatch budget per stage attempt: 21 normal, 34 hard cap. At 21 the orchestrator decides
  between parking with a clean handoff and finishing a safe atomic piece. The hard cap is
  enforced by `ppl`, which refuses `ppl stage enter` and `ppl transition` with
  `BUDGET_EXHAUSTED` once `dispatch_used` reaches 34 [R-BUDGET-DISPATCH-CAP]. `ppl park` stays available, since
  parking with a handoff is the designed way out of an exhausted budget. **Confirmed, not merely designed:** `SubagentStart` is an
  informational Claude Code hook event and cannot block a dispatch - the JSON deny document
  `ppl_dispatch.py` returns past the cap is never acted on by the harness, regardless of its
  shape [R-DISPATCH-HOOK-CANNOT-BLOCK]. The hook
  still runs (it is wired to `SubagentStart`, README.md "Hooks"), but only as a
  best-effort counter and telemetry source, never as a gate [R-DISPATCH-HOOK-CANNOT-BLOCK]. The counter
  counts on `agent_type` alone, the same scoping `ppl_guard.py` uses for a role: the documented
  layout (5.4) puts the orchestrator's session - whose cwd every subagent inherits - beside the
  worktree, so a counter scoped by cwd would stay at zero and the cap at `ppl stage enter`
  would compare against nothing [R-BUDGET-DISPATCH-CAP]. `ppl`'s own refusal at stage
  boundaries and transitions is not merely "the guarantee" alongside an "early cut" - it is
  the *only* enforcement of this budget that exists [R-BUDGET-DISPATCH-CAP].
- retry budget: 3 full rework cycles per task, then escalate. Three failed convergences is
  not bad luck.
- cost budget: `usd_max` per task, a number `>= 0` in `config.toml` `[budgets]` that `ppl init`
  copies into the run's budgets, so a changed cap applies from the next run, and an unknown
  key in that table is refused rather than leaving a misspelt cap unset [R-BUDGET-USD-CAP].
  Zero means no cap. `ppl init` also copies the `config.toml` `[prices."<model id>"]` table into
  the run's budgets as `prices`: `config.toml` stays editable mid-run, `state.json` is
  write-protected [R-RUNS-WRITE-PROTECTION], so the cap uses the prices in force at `ppl init`
  and a price edited later applies from the next run [R-BUDGET-USD-CAP].
  The third hook, `ppl_usage.py` on `SubagentStop`, logs each role's cumulative tokens per
  model from its transcript and the orchestrator's, counted since `ppl init`, from the main
  session transcript, as `usage` events, and never refuses or delays a dispatch
  [R-USAGE-HOOK-CANNOT-BLOCK]. `ppl stage enter` and `ppl transition`, once the run's control
  check passes and before their budget checks, and `ppl park`, before it parks, refresh the
  orchestrator's count from the transcript path the hook stored, and a refresh that fails is a
  warning. Dollars spent are `usd_used`, which `ppl budget spend usd` adds to by hand and
  refuses past the cap or for an amount that is not a finite number above zero [R-BUDGET-USD],
  plus the recorded usage priced with the run's `prices`, and a `usd_used` that is not a finite
  number `>= 0` counts as spent [R-BUDGET-USD-CAP]. With a cap set, `ppl stage enter` and `ppl transition` refuse
  with `BUDGET_EXHAUSTED` once dollars spent reach `usd_max` [R-BUDGET-USD-CAP], and with
  `OWNER_DECISION`, naming the model and the `[prices."<model id>"]` table to add before a new
  run, while a recorded model has no price in the run's `prices`, since a cap that cannot be
  computed is not a cap [R-BUDGET-USD-UNPRICED]. `ppl park` stays available.
  A second cap spans every run on the machine: `usd_max_per_day` in the same `[budgets]` table, zero
  or absent meaning none, is the dollars every run, live or archived, spent since local midnight,
  each priced with its own frozen prices. At or over it `ppl stage enter`, `ppl transition` and
  `ppl lane` refuse with `BUDGET_EXHAUSTED`, naming the day cap and the day's spend and saying
  it resets after local midnight or when the owner raises it. A model with no price, or a
  state, log or price table of the checked run that cannot be used, is `OWNER_DECISION`, and
  another run's fault, or `ppl lane`, skips and names it [R-BUDGET-USD-PER-DAY]. Like the dispatch cap
  the check comes after the fact: what a dispatch costs is known only once its role stops, so the
  dispatch that crosses the cap has already run when the next stage boundary refuses
  [R-BUDGET-USD-CAP] [R-BUDGET-USD-BEFORE-DISPATCH n/a].
- format violations: a role's output refused `SCHEMA_INVALID` goes back to the role once
  with the refusal quoted, and the second refusal of that output in a row for the same
  command in one lease generation parks the run with `FORMAT_RETRY_EXHAUSTED` - a third
  attempt is refused [R-REFUSAL-RETRY-CAP]. Every refusal raised after the arguments parse is
  a `refusal` event in `log.jsonl` (6.6), an argument syntax error argparse rejects is not.
- context: on approaching the limit, the orchestrator parks with an exact handoff rather
  than compacting through a transition.

If a budget is exhausted the pipeline halts explicitly. It does not quietly continue with
a different model to finish the job.

### 12.2 Routing

| Role | Tier | Effort |
|---|---|---|
| ppl-briefer | good | high |
| ppl-brief-challenger | good | xhigh |
| ppl-code-worker | average (`good` for a `--risk high` run) | high |
| ppl-test-worker | average | high |
| ppl-verifier | good | xhigh |
| ppl-review-responder | average | high |

This table is the v1 content of `ppl/_assets/defaults/routing.example.toml`, which `ppl setup` copies to
`~/.ppl/routing.toml`, the single source of truth. The operator picks the model each tier
names, and each lane's agents are generated from it by `ppl lane` (section 10.1). The
orchestrator is the operator's own session and is not routed. A role can carry a per-risk
override, `by_risk = { high = "good" }`, applied for runs started with `ppl init --risk high`:
the agent keeps the default and `ppl routing show --role <role> --task <id>` prints the
model the orchestrator passes at dispatch [R-ROUTING-BY-RISK]. A role can also carry
`by_risk_effort`, a table of risk to effort; the example gives the briefer and both workers
`by_risk_effort = { low = "medium" }`, and `ppl routing show` prints the effort to pass beside
the model [R-ROUTING-BY-RISK]. `model` and `effort` are Claude
Code subagent frontmatter keys, and `effort` accepts `low|medium|high|xhigh|max`. Routing is a
profile, not part of the canonical workflow - changing a model is not supposed to require
changing the lifecycle or the evidence contracts.

### 12.3 Risk tiers

A run's tier is one of `low`, `normal` and `high` (`run.RISK_TIERS`) and is set at admission,
when the lane starts: `ppl lane <link> --risk <tier>` records it in the lane's registry entry,
`ppl init` with no `--risk` of its own takes it, and a run started without it is `normal`.
Nothing sets `low` on its own. The routing of 12.2 reads the tier.

Two tiers only, per the author's correction to the book's four:

- normal: focused tests plus independent verification (the default)
- critical: data integrity, security, migrations, public contracts, money-adjacent paths.
  Adds an adversarial verification pass and forbids any parallelism. In v1 a critical task
  is flagged and escalated rather than auto-run, since the adversarial verifier is deferred.

## 13. Failure vocabulary and escalation

Free text does not route. Closed dictionary:

| Code | Meaning | Route |
|---|---|---|
| `SPEC_GAP` | governing requirements do not define the behavior | owner decision, then written back into the spec |
| `CONTEXT_INSUFFICIENT` | the answer exists but the brief did not carry it | re-brief once, then `SPEC_GAP` |
| `IMPLEMENTATION_FAILURE` | code does not satisfy the contract | bounded rework, new SHA |
| `TEST_FAILURE` | the test is wrong or incomplete | test-worker rework |
| `BASELINE_FAILURE` | the problem lives on the base revision | park, escalate with provenance, do not mask |
| `BOUNDARY_VIOLATION` | a role exceeded its authority | halt; the hook already blocked the write |
| `BUDGET_EXHAUSTED` | dispatch/retry/context limit reached | park with handoff |
| `OWNER_DECISION` | material decision required | halt that branch of work |
| `EXTERNAL_BLOCKED` | forge/tracker/CI unavailable or a dependency is blocked | park, retry on next tick |
| `SETUP_INCOMPLETE` | `ppl setup` has not recorded a step `ppl init` needs [R-INIT-SETUP-COMPLETE] | run the named `ppl setup <step>`, no run exists yet |
| `MODELS_UNVERIFIED` | a model the run would route to is unverified or stale [R-INIT-MODELS-VERIFIED] | `ppl models verify`, or `--skip-model-check` |
| `HARNESS_INVALID` | a harness file fails validation | fix it, then `ppl harness validate <name>` |
| `TIMED_OUT` | no `ppl` activity was recorded since the run's inactivity deadline (6.9) | `ppl recover`, inspect the stuck attempt, then resume or re-brief |
| `VERIFICATION_UNAVAILABLE` | `ppl verdict record` parks the run [R-VERIFICATION-UNAVAILABLE-PARK]: the second consecutive INCONCLUSIVE/ERROR/CANCELLED/TIMEOUT verdict on the same `candidate_sha` (6.10) | inspect why the verifier keeps failing to reach a result on this sha, never just redispatch a third time |
| `FORMAT_RETRY_EXHAUSTED` | a role's output was refused `SCHEMA_INVALID` twice in a row for the same command in one generation [R-REFUSAL-RETRY-CAP] | inspect both refusals, fix the role prompt or the schema, then resume, never just redispatch a third time |

A gap is not closed silently in code. Closing it in code merely means the next model sees
the same empty space and could statistically pick different behavior. The gap is closed by
writing the decision into the spec, which invalidates dependent briefs and approvals.

Frozen-module rule: if an integration test dies outside the write boundary, it stays red.
The pipeline records the failure with provenance, escalates, and continues on independent
branches of work. Editing a test to produce a green screen is prohibited.

## 14. v1 done criteria

The build is finished when all of these are demonstrably true:

1. After a kill and restart mid-run, the task resumes from durable state with no chat
   history. **Verified**: a run driven to `gates`, its process SIGKILLed,
   and a fresh process's `ppl recover` reported stage `gates` and a head SHA read from `git`
   that matched both the worktree and `log.jsonl`, with no shared memory with the killed
   process.
2. `ppl-code-worker` physically cannot write a test file [R-ROLE-CODE-WORKER-TESTS];
   `ppl-test-worker` physically cannot write a main source file
   [R-ROLE-TEST-WORKER-MAIN]. Verified by an attempt, not by reading the prompt.
   **Verified** at hook level (`tools/cage_check.py`): `ppl/_assets/hooks/ppl_guard.py` was
   driven as a subprocess, exactly the way Claude Code's `PreToolUse` hook contract invokes
   it - JSON payload on stdin, decision read off stdout - against a real temporary git
   worktree, and denied both attempts with `BOUNDARY_VIOLATION`
   [R-ROLE-CODE-WORKER-TESTS] [R-ROLE-TEST-WORKER-MAIN]. This is a hook-level proof,
   not a live subagent dispatch: `cage_check.py` registers no hook, so the criterion is
   exercised end to end only by a real run in a lane `ppl lane` started (README.md "Hooks").
3. `ppl-verifier` cannot modify the candidate [R-ROLE-READONLY-NO-WRITE]
   [R-ROLE-TOOLS-READONLY]. **Verified** the same way as criterion 2: the
   role has no `Edit`/`Write`/`Bash` tool in its generated agent at all
   (`routing.BASE_TOOLS["ppl-verifier"]` grants only `Read, Grep, Glob`, and
   `routing.role_tools` adds none), and `cage_check.py`
   additionally confirmed the guard hook denies a `Write` from `ppl-verifier` even if
   attempted, as a second layer [R-ROLE-READONLY-NO-WRITE].
4. An approval goes stale automatically when the head SHA or the spec revision changes.
5. Every external mutation has a receipt and a replay policy.
6. Exceeding a budget produces an explicit halt with an owner and a resume route.
7. `ppl status` shows one comprehensible card: outcome, stage, proof, risk, budget, whether
   the owner is needed, next action.
8. One real task has gone end to end: task link -> MR -> at least one reviewer remark
   handled -> approval. This needs a real tracker issue and a real human reviewer on a real
   merge request - the operator's to run, not something a coding session can fake without
   invalidating the result - and it is a run under the cage only in a lane `ppl lane` started
   (README.md "Hooks").
9. The panel lists every run, and pause takes effect within one tool call. Stop produces a
   valid parking record. Destroy prompts for scope and a typed confirmation before it sends
   anything [R-PANEL-TYPED-CONFIRM] - a page-level check a direct POST bypasses, so remote
   state is protected by R-DESTROY-REMOTE-QUEUED underneath it, not by the dialog alone.
10. The panel's SIGTERM path signals the lane's recorded claude process, and refuses when that
    PID's start time does not match [R-PANEL-SIGTERM-PID].
11. Changing a model is a one-line edit of a tier in `routing.toml`, then `ppl models verify`;
    the next lane takes it, no agent is edited by hand and no workflow step changes.
12. A worker's output is applied through `ppl apply-patch`, and a patch touching a path
    outside the boundary is rejected there, independently of any hook
    [R-APPLY-PATCH-BOUNDARY]. **Unexercised in
    v1** (section 10.1): `apply-patch` is implemented and unit-tested, and rejects an
    out-of-boundary patch when called, but no v1 workflow step calls it - the single
    provider is the Claude Code subagent, whose workers write the tree directly under the
    guard hook. The criterion is met as code and not met as a live path. It becomes
    exercisable when the first non-subagent adapter lands.
13. Every evidence receipt and verdict carries `producer`, so results can be attributed to
    the routing profile that produced them.

## 15. Known limitations

- **Single model family.** The portfolio is all Claude, so the blind spots of the code
  worker and the test worker are correlated in a way that different vendors would not be.
  Compensation is role isolation, disjoint contexts (the test worker is not supposed to see
  the diff, the hook denies a dispatch prompt carrying it verbatim
  [R-TEST-WORKER-DISPATCH-LEAK], and a paraphrase still passes [R-TEST-WORKER-NO-DIFF n/a])
  and deterministic gates between roles. This is a stated limitation, not an oversight.
- **A worktree is not a sandbox, and the OS sandbox covers GitHub and the write scope only.**
  A worktree isolates changes. On a GitHub harness GitHub network access is OS-enforced through
  Claude Code's sandbox on macOS and Linux [R-OS-SANDBOX-NETWORK]. Other network and most of the
  filesystem are not confined beyond the sandbox's write scope, a process can still read
  credentials, and Windows has no OS sandbox, so `ppl init` refuses there without
  `--no-os-sandbox` [R-OS-SANDBOX-INIT-REQUIRED]. Git LFS pushes are not supported under it
  [R-OS-SANDBOX-GIT-CONFIG]. This is a recorded departure from v1's stated limitation, which
  was no OS-level isolation at all.
- **The orchestrator is a model.** Determinism comes from `ppl` refusing illegal
  transitions and hooks refusing illegal writes, not from the orchestrator's discipline.
  Every rule that matters is expected to live in code, not merely in the skill prompt.
- **The done-gate mostly checks documents the orchestrator itself authored.** Section 1
  states the aspiration - transitions decided against artifacts, not against a model's
  account of how well it did - and that aspiration stands. What the gate delivers today is
  narrower, and the difference should be read plainly. `verdict.record` writes whatever
  document it is handed; `evidence.add` trusts an exit-code file the same session wrote;
  the acceptance-to-evidence map inside a verdict names checks whose receipts that session
  also filed. A model that is wrong in a self-consistent way passes. What the gate does
  provide is (a) consistency between those documents, which catches drift, staleness and
  omission - a verdict for the wrong SHA, an acceptance id with no receipt, a receipt
  claiming `pass` against a non-zero rc - and (b) exactly two facts nothing in the run
  authored: `git rev-parse HEAD` in the run's repo, which binds every receipt and verdict
  to a real commit [R-DONE-SHA-BINDING], and the paths `git diff-tree` lists between `base_sha`
  and HEAD, which is why `base_sha` is a whole commit id, write-once and ancestry-checked. `ppl evidence add` defaults its `--sha` to the first of
  those rather than requiring it from the caller, as cheap partial hardening; an explicit
  `--sha` still wins. Genuine
  independence needs a checker that does not share a session with the checked - a CI run,
  or a verifier on separate credentials. That is post-v1.
- **Subscription window is the hard budget.** Long verification passes at xhigh effort can
  stall on rate limits. Parking on budget exhaustion is the designed response.
- **Lanes share the machine.** A worktree separates files and nothing else, so a harness runs
  one lane at a time unless it raises its own `[lanes] max`, and nothing checks that its gates
  then keep test databases, ports and queues apart; lanes of two harnesses share whatever their
  projects share [R-LANE-RESOURCE-ISOLATION]. A running lane keeps the settings, agents,
  skill, harness commit and routing it was started with: nothing renders them again in place.
- **The panel cannot start work [R-PANEL-NO-SPAWN n/a].** It observes and it halts a run; it queues a resume. Beginning
  or continuing a run requires a Claude session, because the review-monitor loop needs an
  interactive or main-loop session to hold its wake-ups.
- **Pause is cooperative, not preemptive.** It lands within one tool call, which is fast but
  is not an instant halt. SIGTERM is the preemptive option and costs the in-flight step.
- **Non-Claude adapters are unbuilt in v1.** The contract, the routing config and the
  patch-based enforcement exist; the API and CLI adapters do not. Until one is written, the
  claim that a role can move to another provider is a design property, not a tested one.

## 16. Deferred work (post-v1)

- P2: separate adversarial verifier for critical tier, mutation testing on a schedule,
  per-role credentials
- P3: dependency matrix and waves, model eval flywheel with
  recorded fixtures, routing updates driven by measured rework rates
- lanes: an update command that moves a running lane to a newer ppl or harness commit, and
  lessons and studio harness edits that reach the harness through its own merge requests;
  until then the owner commits `memory.toml` and other harness edits by hand (5.6)
- adapter implementations: `claude-api`, `openai-compatible`, `cli`. The contract in
  section 10.2 is frozen so these are additive.
- panel: per-run cost and token charts, side-by-side routing-profile comparison, one-click
  re-run of a stage under a different profile
- health dashboard: `ppl metrics` (6.11) delivers defect escape rate, false FAIL rate,
  incomplete check rate, cost per accepted task, tokens per accepted task, tokens by role,
  time to acceptance and human minutes, sliced by `producer`, reading straight from `log.jsonl` and `verdicts/*.json`. Still
  deferred: a panel visualization of it, accepted-per-attempt rate, hook-hit counts per
  role and code, and parking reasons

## 17. Constitution

1. Facts outrank the agent's account of itself.
2. The specification outranks the brief and the chat history.
3. One agent, one functional role.
4. Rights are minimal and enforced by code, and every such claim in this document names
   its row in `ppl/_assets/rules.toml` [R-DOC-RULE-IDS].
5. The checker does not repair the checked.
6. Strictness is proportional to the cost of an error.
