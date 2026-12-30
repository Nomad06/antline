"""GitLab through the GitLab MCP server the harness names in forge.mcp_server. Merge, approve
and thread resolution are denied as that server's tools, as GitLab's own server's, and as the
glab CLI and git push options as Bash patterns."""
import json
import re
from pathlib import Path

from . import flags_before, raw_write, read_fragment, spelled

KIND = "gitlab"
VOCABULARY = {"noun": "merge request", "short": "MR", "id_word": "iid"}
_REVIEW_READ_TOOLS = ("mr_discussions", "get_merge_request_diffs")
_NO_MERGE = "the pipeline ends at approval, a human performs the merge"
_NO_APPROVE = "the pipeline never approves its own merge request"
_NO_RESOLVE = "only the remark author may resolve a thread"
_DENIED = {
    "resolve_merge_request_thread": _NO_RESOLVE,
    "merge_merge_request": _NO_MERGE,
    "accept_merge_request": _NO_MERGE,
    "approve_merge_request": _NO_APPROVE,
}
# The operations that reach any route or mutation, read by what they spell (_ROUTES).
_RAW_OPERATIONS = frozenset({"gitlab_api_request", "execute_graphql"})
# The operations that write a note, a thread, a review or a request. GitLab reads quick actions
# from their text, and one of the two flags resolves the thread a note belongs to, a draft
# note's when it is published.
_WRITES_TEXT = re.compile(r"^(?!get_|list_|mr_).*"
                          r"(?:note|discussion|thread|comment|review|merge_request)")
_RESOLVE_FLAGS = ("resolved", "resolve_discussion")
_QUICK = tuple((r"(?:/|%%2[Ff])%s(?![\w/.-])" % words, why)
               for words, why in (("merge", _NO_MERGE),
                                  (r"(?:approve|submit_review[ \t]+approve)", _NO_APPROVE)))
_QUICK_ACTIONS = tuple((re.compile(r"(?m)(?:^|=)[ \t]*" + action), why)
                       for action, why in _QUICK)
# A raw call spells the same text inside JSON, a GraphQL string or a URL's query, where a quote
# may open its first line and an escape stands for a line break.
_RAW_QUICK_ACTIONS = tuple(
    (re.compile(r"(?m)(?:^|[=\"']|\\[nr]|%0[AaDd])[ \t]*" + action), why)
    for action, why in _QUICK)
# A REST route, a GraphQL mutation or a field that merges, approves or resolves. merge_ref and
# approvals are reads.
_ROUTES = (
    (r"\b(?:merge_requests/[^/\s\"';&|]+/merge|mergeRequestAccept)\b", _NO_MERGE),
    (r"\bmerge_requests/[^/\s\"';&|]+/approve\b", _NO_APPROVE),
    (r"\b(?:discussionToggleResolve|(?:resolved|resolve_discussion)[\"']?\s*[:=]\s*[\"']?"
     r"(?i:true|t|1|on|yes|y))\b", _NO_RESOLVE),
)
_RAW_ROUTES = tuple((re.compile(route), why) for route, why in _ROUTES)
# The Bash patterns read one command, up to the next separator (a semicolon, | or &), but for
# the & of a URL's query or of an fd redirect. Each is anchored at the command's start and
# committed to the first glab or git there, so a long command is read once: a hook that runs
# past its timeout denies nothing.
_SPAN = r"(?:[^;&|]|&(?=[\w>]))*?"
_START = r"(?:^|[;|]|&(?![\w>]))"
_GLAB = _START + r"(?>" + _SPAN + r"\bglab\b)" + _SPAN
_MR = (r"\bglab\s+" + flags_before("mr") + r"[\"']?mr[\"']?\s+"
       + flags_before("merge|accept|approve|note|comment|create|new|update"))
_DENIED_BASH = (
    (re.compile(_MR + r"[\"']?(?:merge|accept)\b"), _NO_MERGE),
    (re.compile(_MR + r"[\"']?approve\b"), _NO_APPROVE),
    (re.compile(_MR + r"[\"']?(?:note|comment)[\"']?\s+" + flags_before("resolve")
                + r"(?:[\"']?resolve\b|-)"), _NO_RESOLVE),
    (re.compile(_MR + r"(?:[\"']?[$`]|-)"),
     "a glab mr verb the guard cannot read may be merge: " + _NO_MERGE),
    (re.compile(_GLAB + r"(?<=[\s\"'])--auto-merge\b(?!=false\b)"), _NO_MERGE),
) + tuple(
    (re.compile(_GLAB + route), why) for route, why in _ROUTES
) + tuple(
    (re.compile(_GLAB + r"(?:(?<=[\s\"'=])|(?<=\\[nr])|(?<=%0[AaDd]))" + action), why)
    for action, why in _QUICK
) + (
    (re.compile(_START + r"(?>" + _SPAN + r"\bgit\b)(?>" + _SPAN + r"\bpush)" + _SPAN
                + r"\bmerge_request\.(?:auto_merge|merge_when_pipeline_succeeds)\b"), _NO_MERGE),
)


def _prefix(settings):
    return "mcp__%s__" % settings.get("mcp_server", "GitLab-MCP")


def role_tools(role, settings):
    if role == "ppl-review-responder":
        return [_prefix(settings) + name for name in _REVIEW_READ_TOOLS]
    return []


def denied_tools(settings):
    return {_prefix(settings) + name: reason for name, reason in _DENIED.items()}


def denied_call(operation, arguments):
    """Why the MCP `operation` with `arguments` merges, approves or resolves, or None. GitLab's
    own server takes the verb as `method`, and a note or a description may hold a quick
    action."""
    if operation in _DENIED:
        return _DENIED[operation]
    if operation == "save_merge_request_review" and arguments.get("method") == "approve":
        return _NO_APPROVE
    if operation in _RAW_OPERATIONS:
        patterns = _RAW_ROUTES
        if raw_write(operation, arguments):
            patterns += _RAW_QUICK_ACTIONS
    elif _WRITES_TEXT.search(operation):
        if any(str(arguments.get(flag)).lower() == "true" for flag in _RESOLVE_FLAGS):
            return _NO_RESOLVE
        patterns = _QUICK_ACTIONS
    else:
        return None
    text = spelled(arguments)
    return next((why for pattern, why in patterns if pattern.search(text)), None)


def denied_bash():
    return list(_DENIED_BASH)


def bash_shapes(role):
    return []


def fragment(name):
    return read_fragment(KIND, name)


def _names(servers):
    return set(servers) if isinstance(servers, dict) else set()


def _servers(path):
    """The MCP server names a config file registers, or None when the file is
    not a readable JSON object. Valid JSON of another shape counts as
    unreadable, and a non-object mcpServers or project entry registers nothing."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(doc, dict):
        return None
    found = _names(doc.get("mcpServers"))
    projects = doc.get("projects")
    if isinstance(projects, dict):
        for project in projects.values():
            if isinstance(project, dict):
                found.update(_names(project.get("mcpServers")))
    return found


def doctor_check(settings, claude_json_path, workspace):
    name = settings.get("mcp_server", "GitLab-MCP")
    seen = set()
    unreadable = []
    for path in (Path(claude_json_path), Path(workspace) / ".mcp.json"):
        if not path.exists():
            continue
        servers = _servers(path)
        if servers is None:
            unreadable.append(str(path))
        else:
            seen.update(servers)
    if name in seen:
        return {"ok": True, "detail": "MCP server %s is registered" % name}
    detail = "MCP server %s is not registered in %s or %s/.mcp.json" % (
        name, claude_json_path, workspace)
    if unreadable:
        detail += " (unreadable: %s)" % ", ".join(unreadable)
    return {"ok": False, "detail": detail}
