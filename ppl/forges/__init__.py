"""Git forge adapters: what the review responder may call, what the cage
denies, what the skill says in Stages 6 and 7. Selected by harness forge.kind."""
import re
from importlib import import_module
from pathlib import Path

KINDS = ("gitlab", "github")
DEFAULT_SETTINGS = {"gitlab": {"kind": "gitlab", "mcp_server": "GitLab-MCP"},
                    "github": {"kind": "github"}}
# The operations of GitHub's and GitLab's MCP servers, and of the community GitLab server, that
# commit files to a branch, apply a reviewer's suggestion, rebase or update a request's branch,
# delete a branch, name another default one or change who may push to one, each through the
# forge's API with no commit of the run [R-LANE-FORGE-BRANCH-WRITE].
_BRANCH_WRITES = frozenset({
    "create_or_update_file", "push_files", "update_file_patch", "delete_file", "add_commit",
    "apply_suggestion", "rebase_merge_request", "update_pull_request_branch", "delete_branch",
    "update_default_branch", "protect_branch", "update_protected_branch", "unprotect_branch"})
_MUTATION_RE = re.compile(r"\bmutation\b")


def get(kind):
    if kind not in KINDS:
        raise ValueError("unknown forge kind %r" % kind)
    return import_module("ppl.forges.%s" % kind)


def all_denied_tools():
    """Every tool either adapter denies under its default settings. The guard
    uses this when no run is active, so a resolve or merge tool is never
    allowed because a run was not recorded."""
    union = {}
    for kind in KINDS:
        union.update(get(kind).denied_tools(DEFAULT_SETTINGS[kind]))
    return union


def _operation(tool):
    """The operation an mcp__<server>__<operation> name ends in, else None."""
    if not (isinstance(tool, str) and tool.startswith("mcp__")):
        return None
    return tool.rpartition("__")[2]


def denied_call(tool, arguments):
    """Why the MCP call `tool` with `arguments` merges or approves a request or resolves a
    thread on either forge, or None. Read off the operation and its arguments, so the name the
    server is registered under changes nothing."""
    operation = _operation(tool)
    if operation is None:
        return None
    arguments = arguments if isinstance(arguments, dict) else {}
    for kind in KINDS:
        why = get(kind).denied_call(operation, arguments)
        if why:
            return why
    return None


def raw_write(operation, arguments):
    """True for a raw REST or GraphQL `operation` that is not a plain read."""
    if operation == "gitlab_api_request":
        return str(arguments.get("method")).upper() not in ("GET", "HEAD")
    return (operation == "execute_graphql"
            and _MUTATION_RE.search(spelled(arguments)) is not None)


def changes_branch(tool, arguments):
    """True for an MCP call that can change a branch on a forge with no commit of the run: one
    of _BRANCH_WRITES, or a raw API call that is not a plain read."""
    operation = _operation(tool)
    arguments = arguments if isinstance(arguments, dict) else {}
    return operation in _BRANCH_WRITES or raw_write(operation, arguments)


def spelled(arguments):
    """The scalars of a call's arguments as text, key=value a line. Walked with no recursion,
    so no depth of nesting ends the check."""
    lines, left = [], [("", arguments)]
    while left:
        key, value = left.pop()
        if isinstance(value, dict):
            left.extend(value.items())
        elif isinstance(value, list):
            left.extend((key, item) for item in value)
        else:
            lines.append("%s=%s" % (key, str(value).lower() if value in (True, False) else value))
    return "\n".join(lines)


# The flags a forge CLI takes between two of its words, for the adapters' Bash patterns.
# The grammar is unambiguous and atomic: a value is one shell word (quoted
# pieces, backslash escapes and bare runs glued together, each piece told apart
# by its first character and matched possessively), and a parsed flag is never
# re-split. An ambiguous grammar backtracks exponentially, a 128-character decoy
# took 11 s, and a hook that runs past its timeout denies nothing. A short flag
# may carry its value glued on (`-Ro/r`), as gh accepts. After `=` any word, or
# none, is a value. A spaced value sits after any whitespace, may not be a flag
# itself (`-` and `-1` are values, so `--draft -R o/r` is two flags) and may not
# be the verb itself (so `--x merge` is a value-less flag before the verb). A run
# is read 64 flags deep, so a command of many calls stays linear, and a pattern
# that takes a `-` where its verb belongs refuses a longer one.
_WORD_PIECE = r"(?:'[^']*'|\"(?:[^\"\\]|\\[\s\S])*+\"|\\[\s\S]|[^\s'\"\\]+)"
_WORD = _WORD_PIECE + "++"


def flags_before(verbs):
    """A pattern for the flags before one of `verbs`, an alternation of the CLI's words."""
    flag = (r"(?>(?:-[A-Za-z]" + _WORD_PIECE + r"*+|--[A-Za-z-]+)"
            r"(?:=" + _WORD_PIECE + r"*+|\s+(?![\"']?(?:" + verbs + r")\b)(?!-[A-Za-z-])"
            + _WORD + r")?)")
    return r"(?>(?:" + flag + r"\s+){0,64})"


def read_fragment(kind, name):
    path = Path(__file__).resolve().parent / "fragments" / kind / ("%s.md" % name)
    return path.read_text(encoding="utf-8")
