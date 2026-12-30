import base64
import hashlib
import json
import os
import re
import signal
import stat
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config, control, findings, lanes, lessons, paths, run, stall, status, store
from ..errors import PplError
from . import api_static, routes, session
from .router import Raw

PAGE = Path(__file__).with_name("index.html")
ROUTES = routes.build()
# A route's PplError code that is not a plain bad request.
STATUS_BY_CODE = {"SESSION_REQUIRED": 403, "NOT_FOUND": 404, "BUSY": 409, "CHANGED_ON_DISK": 409}
# The largest request body the panel reads, in bytes.
MAX_BODY = 4 * 1024 * 1024
# The most of a run's log one answer carries, in bytes. The page keeps less than that.
LOG_CHUNK = 1024 * 1024
# The last line stall_tick wrote to stderr, so a broken [stall] or [notify] table is said once
# and not every minute. A clean tick clears it.
_last_tick_error = None


def _needs_you(state, command):
    # control.read can hand back the invalid marker (unparsable JSON, an
    # unknown command, a destroy with no scope) instead of a real record or
    # None. That marker's "command" key is None, so a naive `in HALTING`
    # check quietly reads it as nothing to report, in the one place an
    # operator looks to find out something is wrong. Surface it instead.
    if command and command.get("invalid"):
        return "control file is invalid: %s" % command["reason"]
    if command and command["command"] in control.HALTING:
        return "operator %s" % command["command"]
    if state["status"] == "blocked":
        return "task is blocked"
    if state["stage"] in ("escalation", "parking"):
        return "escalated"
    return ""


def _stall_text(stall_found):
    """The needs_you text of a stall stall.scan found: its minutes and its kind."""
    return "idle %d min (%s)" % (stall_found["minutes"], stall_found["kind"])


def _stalls_by_task():
    """One stall.scan() for the whole run list, by task id. The capped, non-blocking read of
    each sandbox-writable log lives in stall.py and is not repeated here. A broken [stall]
    table leaves every row without a stall rather than blanking the panel: the ticker says
    what is wrong on stderr."""
    try:
        return {item["task_id"]: item for item in stall.scan()}
    except Exception:
        return {}


def _error_row(task_id, exc):
    return {
        "task_id": task_id,
        "tracker_url": None,
        "outcome": None,
        "stage": "unknown",
        "status": "error",
        "risk": None,
        "os_sandboxed": None,
        "budgets": {},
        "mr": None,
        "candidate_sha": None,
        "next_safe_action": None,
        "control": None,
        "open_findings": None,
        "tokens": "",
        "usd": "",
        "needs_you": "run state is unreadable: %s" % (getattr(exc, "message", None) or exc),
    }


def _row(task_id, stalls):
    """One run of the list, under the id of its directory, which run.load holds its state.json
    to. Its state, control file, findings and log are all the lane's sandbox's to write, so none
    is waited for or read without a cap, and a finding or a log that cannot be used costs the
    row those numbers only."""
    state = run.load(task_id, limit=store.HOOK_READ_LIMIT)
    command = control.read(task_id, limit=store.HOOK_READ_LIMIT)
    needs_you = _needs_you(state, command)
    if not needs_you and task_id in stalls:
        needs_you = _stall_text(stalls[task_id])
    row = {
        "task_id": task_id,
        "tracker_url": state.get("tracker_url"),
        "outcome": state.get("last_durable_fact"),
        "stage": state["stage"],
        "status": state["status"],
        "risk": state.get("risk"),
        "os_sandboxed": state.get("os_sandboxed"),
        "budgets": state["budgets"],
        "mr": state.get("mr"),
        "candidate_sha": state.get("candidate_sha"),
        "next_safe_action": state.get("next_safe_action"),
        "control": (command or {}).get("command"),
        "needs_you": needs_you,
        # A count only, not the finding bodies themselves - a triage
        # signal for the fleet-wide row. run_detail below carries the
        # full list for the one run an operator opens.
        "open_findings": None,
        "tokens": "",
        "usd": "",
    }
    # a number JSON does not have would reach the page as text it cannot parse
    json.dumps(row, allow_nan=False)
    try:
        row.update(open_findings=len(findings.list_open(task_id)),
                   tokens=status.tokens_line(task_id), usd=status.usd_text(task_id))
    except Exception as exc:
        row["needs_you"] = needs_you or ("the run's findings or log are unreadable: %s"
                                         % (getattr(exc, "message", None) or exc))
    return row


def list_runs():
    rows = []
    root = paths.runs_dir()
    if not root.is_dir():
        return rows
    stalls = _stalls_by_task()
    for folder in sorted(root.iterdir()):
        # runs/_archive holds destroyed runs one directory deeper: skip it
        # explicitly instead of relying only on the state.json probe below.
        if not folder.is_dir() or folder.name == "_archive":
            continue
        # a lane before its ppl init has no state.json. One that is there and is no
        # regular file is a broken run, and shows as one
        if not os.path.lexists(str(folder / "state.json")):
            continue
        try:
            rows.append(_row(folder.name, stalls))
        except Exception as exc:
            # One run's files must not blank the whole panel, whatever is in them:
            # every healthy run still needs to show up, with this one
            # flagged rather than silently dropped.
            rows.append(_error_row(folder.name, exc))
    return rows


def run_detail(task_id):
    state = run.load(task_id)
    parking = store.read_json(paths.run_dir(task_id) / "parking.json")
    return {"state": state, "card": status.card(task_id), "parking": parking,
            "control": control.read(task_id), "findings": findings.list_open(task_id)}


def read_log(task_id, offset=0):
    # log.jsonl grows without bound over a multi-day run and the panel
    # polls this repeatedly, so a poll for only the newest lines must not
    # pay for reading the whole file every time. offset/next_offset are
    # therefore byte positions into the file (opaque to the caller, which
    # just round-trips the next_offset it was handed back), not a line
    # count: a seek-then-read costs only the new bytes, where
    # re-reading the whole file and slicing by line index would still pay
    # the full cost on every call as the file grows. One answer carries at
    # most LOG_CHUNK: with more than that to send, it starts at a whole line
    # near the end, and the page drops its oldest text long before that anyway.
    path = paths.run_dir(task_id) / "log.jsonl"
    try:
        # without O_NONBLOCK a pipe left in its place would hold the request for good
        descriptor = os.open(str(path), os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return {"lines": [], "next_offset": 0}
    with os.fdopen(descriptor, "rb") as handle:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            return {"lines": [], "next_offset": 0}
        start = max(0, offset, info.st_size - LOG_CHUNK)
        handle.seek(start)
        chunk = handle.read(LOG_CHUNK)
    lines = chunk.decode("utf-8", errors="replace").splitlines()
    return {"lines": lines if start <= max(0, offset) else lines[1:],
            "next_offset": start + len(chunk)}


def handle_control(task_id, body):
    # control.set_command writes control.json unconditionally, which would
    # create an orphan runs/<task_id>/ for a task that was never initialised.
    # Only its absence refuses: a run whose state.json cannot be used is one
    # the operator must still be able to pause and destroy.
    if not os.path.lexists(str(run.state_path(task_id))):
        raise PplError("SCHEMA_INVALID", "no run for %s. Run ppl init first." % task_id)
    command = body.get("command")
    scope = body.get("scope")
    why = body.get("why")
    if why is not None and not isinstance(why, str):
        raise PplError("SCHEMA_INVALID", "why must be text")
    record = control.set_command(task_id, command, scope, by="panel")
    if command == "destroy":
        if scope == "local" and why and why.strip():
            try:
                record["result"] = lessons.destroy_with_reflection(task_id, why)
            except PplError as err:
                if not paths.run_dir(task_id).is_dir():
                    raise  # already archived: the error says where the bundle is
                raise PplError(err.code, "%s. Nothing was archived: the run stays halted under "
                               "the recorded destroy, and a destroy without a reason archives "
                               "it" % err.message.rstrip("."))
        else:
            record["result"] = run.destroy(task_id, scope)
    return record


def handle_signal(task_id):
    """SIGTERM to the claude process of the task's lane. Its pid and start time come from the
    lane registry, never from the run's own files, which the lane's sandbox can write
    [R-PANEL-SIGTERM-PID]."""
    entry = lanes.entry(task_id)
    if entry is None:
        raise PplError("SCHEMA_INVALID",
                       "no lane runs %s, so there is no session to signal" % task_id)
    pid, started = entry.get("pid"), entry.get("pid_started")
    if not pid or not started:
        raise PplError("SCHEMA_INVALID",
                       "the lane of %s has no session process and start time on record, so "
                       "close its window by hand. ppl lane resume %s records both."
                       % (task_id, task_id))
    current = run.process_started_at(pid)
    if not current:
        raise PplError("EXTERNAL_BLOCKED",
                       "process %s is not running, nothing to signal" % pid)
    if current != started:
        raise PplError("EXTERNAL_BLOCKED",
                       "process %s start time does not match the recorded one, the pid was "
                       "recycled. Refusing to signal an unrelated process." % pid)
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        # The process can exit in the window between the start-time check
        # above and this call (ProcessLookupError), or be owned by another
        # user (PermissionError). Either is an external fact, not a bug in
        # this request, and must reach the operator as a clean error rather
        # than a dropped connection and a bare traceback.
        raise PplError("EXTERNAL_BLOCKED",
                       "could not signal process %s: %s" % (pid, exc))
    try:
        store.append_log(task_id, {"event": "sigterm", "pid": pid})
    except (OSError, PplError) as exc:
        # the session is stopped, whatever state the run's own log is in
        sys.stderr.write("sigterm of %s is not in its log: %s\n" % (task_id, exc))
    return {"signalled": pid}


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def origin_ok(headers):
    origin = headers.get("Origin")
    if not origin:
        return True
    # A prefix match (origin.startswith("http://127.0.0.1")) also accepts
    # http://127.0.0.1.evil.com and http://localhost.evil.com, domains
    # anyone can register - the very thing this check exists to stop.
    # Parse the Origin and compare the hostname for exact equality instead.
    try:
        hostname = urlparse(origin).hostname
    except ValueError:
        return False
    return hostname in _LOOPBACK_HOSTS


# The answer to the link ppl serve prints: enter.js moves the token from the address into the
# page's own storage and goes on to the studio.
ENTRY = (b'<!doctype html>\n<html lang="en">\n<meta charset="utf-8">\n<title>antline studio</title>\n'
         b'<link rel="icon" href="data:,">\n<body><script src="/static/enter.js"></script></body>\n'
         b'</html>\n')
# What the cookie alone opens: the pages, which hold no data, and the studio's files.
_PAGES = ("runs", "static")
_INLINE_RE = re.compile(rb"<(script|style)>(.*?)</\1>", re.S)


def _page_policy(page):
    """The Content-Security-Policy of one page: the studio's own files, its own inline script and
    style, each named by its hash, and no other page around it [R-STUDIO-PAGE-POLICY]."""
    own = {b"script": "'self'", b"style": "'self'"}
    for tag, text in _INLINE_RE.findall(page):
        own[tag] += " 'sha256-%s'" % base64.b64encode(hashlib.sha256(text).digest()).decode("ascii")
    return ("default-src 'none'; script-src %s; style-src %s; img-src 'self' data:; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            % (own[b"script"], own[b"style"]))


class Handler(BaseHTTPRequestHandler):
    server_version = "ppl-panel"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, payload, content_type="application/json", headers=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if content_type.startswith("text/html"):
            self.send_header("Content-Security-Policy", _page_policy(body))
            self.send_header("X-Frame-Options", "DENY")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _refuse_host(self):
        self._send(403, {"error_code": "BOUNDARY_VIOLATION",
                         "message": "the Host header names neither 127.0.0.1 nor localhost "
                                    "on this port"})

    def _refuse_session(self):
        self._send(403, {"error_code": "SESSION_REQUIRED",
                         "message": "this studio session is not open in this browser: use the "
                                    "URL `ppl serve` printed, or start it again"})

    def _session_ok(self, parts):
        """Whether the request may go on: a read of a page or a studio file on the cookie, any
        other request on the cookie and the token [R-STUDIO-SESSION-TOKEN]."""
        if not session.host_ok(self.headers):
            self._refuse_host()
            return False
        page = self.command == "GET" and (not parts or parts[0] in _PAGES)
        if not (session.has_cookie(self.headers) and (page or session.has_token(self.headers))):
            self._refuse_session()
            return False
        return True

    def _write_headers_ok(self):
        return origin_ok(self.headers) and session.json_body(self.headers)

    def _exchange_token(self, query):
        """GET /?t=<token>: the browser gets the cookie, and the entry page keeps the
        token and goes to the clean URL, so the token leaves the address bar."""
        if not session.host_ok(self.headers):
            return self._refuse_host()
        if not session.matches(parse_qs(query).get("t", [""])[0]):
            return self._refuse_session()
        self._send(200, ENTRY, "text/html; charset=utf-8",
                   {"Set-Cookie": session.cookie_header(), "Cache-Control": "no-store"})

    def _parse_path(self):
        """The parsed request path, or None after a 400 for one urlparse refuses."""
        try:
            return urlparse(self.path)
        except ValueError:
            self._send(400, {"error_code": "SCHEMA_INVALID", "message": "malformed request path"})
            return None

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length < 0:
            raise PplError("SCHEMA_INVALID", "Content-Length must not be negative")
        if length > MAX_BODY:
            raise PplError("SCHEMA_INVALID", "request body is over the %d byte cap" % MAX_BODY)
        body = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(body, dict):
            raise PplError("SCHEMA_INVALID", "request body must be a JSON object")
        return body

    def _dispatch(self, method, parsed, body):
        fn, params = ROUTES.match(method, parsed.path)
        if fn is None:
            return self._send(404, {"error_code": "NOT_FOUND", "message": "no such route"})
        if fn is False:
            return self._send(405, {"error_code": "SCHEMA_INVALID",
                                    "message": "this route does not take %s" % method})
        try:
            result = fn(params, body, parse_qs(parsed.query))
            if isinstance(result, Raw):
                answer, content_type, headers = result.body, result.content_type, result.headers
            else:
                answer, content_type = json.dumps(result).encode("utf-8"), "application/json"
                headers = None
        except PplError as err:
            return self._send(STATUS_BY_CODE.get(err.code, 400), err.as_dict())
        except Exception as exc:
            traceback.print_exc()
            return self._send(500, {"error_code": "INTERNAL_ERROR",
                                    "message": "%s: %s" % (type(exc).__name__, exc)})
        return self._send(200, answer, content_type, headers)

    def do_GET(self):
        parsed = self._parse_path()
        if parsed is None:
            return
        parts = [p for p in parsed.path.split("/") if p]
        if not parts and "t" in parse_qs(parsed.query):
            return self._exchange_token(parsed.query)
        if not self._session_ok(parts):
            return
        try:
            if not parts:
                shell = api_static.file("index.html")
                return self._send(200, shell.body, shell.content_type, shell.headers)
            if parts == ["runs"]:
                return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8",
                                  api_static.NO_CACHE)
            if parts == ["api", "runs"]:
                return self._send(200, list_runs())
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "runs":
                return self._send(200, run_detail(parts[2]))
            if (len(parts) == 4 and parts[0] == "api" and parts[1] == "runs"
                    and parts[3] == "log"):
                offset = int(parse_qs(parsed.query).get("offset", ["0"])[0])
                return self._send(200, read_log(parts[2], offset))
            return self._dispatch("GET", parsed, None)
        except PplError as err:
            self._send(400, err.as_dict())
        except ValueError:
            # e.g. ?offset=notanumber. Brief-verbatim code left this outside
            # any handler, so a malformed query string dropped the
            # connection with a bare traceback instead of a 400.
            self._send(400, {"error_code": "SCHEMA_INVALID",
                             "message": "offset must be an integer"})

    def do_POST(self):
        parsed = self._parse_path()
        if parsed is None:
            return
        parts = [p for p in parsed.path.split("/") if p]
        if not self._session_ok(parts):
            return
        if not self._write_headers_ok():
            return self._send(403, {"error_code": "BOUNDARY_VIOLATION",
                                    "message": "panel requests must come from the panel"})
        try:
            body = self._read_body()
            if (len(parts) == 4 and parts[0] == "api" and parts[1] == "runs"
                    and parts[3] == "control"):
                return self._send(200, handle_control(parts[2], body))
            if (len(parts) == 4 and parts[0] == "api" and parts[1] == "runs"
                    and parts[3] == "signal"):
                return self._send(200, handle_signal(parts[2]))
        except PplError as err:
            return self._send(400, err.as_dict())
        except ValueError as exc:
            # Malformed JSON body or a non-numeric Content-Length.
            return self._send(400, {"error_code": "SCHEMA_INVALID",
                                    "message": "malformed request: %s" % exc})
        return self._dispatch("POST", parsed, body)

    def do_PUT(self):
        parsed = self._parse_path()
        if parsed is None:
            return
        if not self._session_ok([p for p in parsed.path.split("/") if p]):
            return
        if not self._write_headers_ok():
            return self._send(403, {"error_code": "BOUNDARY_VIOLATION",
                                    "message": "panel requests must come from the panel"})
        try:
            body = self._read_body()
        except PplError as err:
            return self._send(400, err.as_dict())
        except ValueError as exc:
            return self._send(400, {"error_code": "SCHEMA_INVALID",
                                    "message": "malformed request: %s" % exc})
        return self._dispatch("PUT", parsed, body)


def stall_tick():
    """One stall check of every run, as `ppl watchdog stalls --notify` makes it: the stalls
    newly announced, each logged once and raised on this machine [R-STALL-REPORTS-ONLY]. It
    never raises, since it runs on the panel's ticker thread: whatever goes wrong is one line on
    stderr and the result is []. [stall] and [notify] are read first, as the CLI does, so a
    broken table is said rather than leaving the panel to announce through no channel, and is
    said once until a clean tick, not every minute."""
    global _last_tick_error
    try:
        config.stall_settings()
        config.notify_command()
        found = stall.announce(stall.scan())
    except Exception as exc:
        line = "stall check: %s" % (getattr(exc, "message", None) or exc)
        line = " ".join(line.split())
        if line != _last_tick_error:
            _last_tick_error = line
            sys.stderr.write(line + "\n")
            sys.stderr.flush()
        return []
    _last_tick_error = None
    return found


def _tick_until(stop, interval):
    """Call stall_tick every `interval` seconds until `stop` is set. The first tick waits one
    interval, and each tick reads every log afresh: nothing is kept between ticks."""
    while not stop.wait(interval):
        stall_tick()


def serve(port=8787, open_browser=False, fragment="", stall_interval=60):
    """Serve the studio on loopback until ctrl-c. While it runs a daemon thread checks every run
    for a stall each `stall_interval` seconds, and 0 or None starts no thread. The thread stops
    when serve returns."""
    if isinstance(port, bool) or not isinstance(port, int) or not (0 < port < 65536):
        raise PplError("SCHEMA_INVALID",
                       "port must be an integer between 1 and 65535, got: %r" % (port,))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    session.start(port)
    link = session.url() + fragment
    print("antline studio on %s  (loopback only, ctrl-c to stop)" % link)
    if open_browser:
        webbrowser.open(link)
    stop = threading.Event()
    if stall_interval:
        threading.Thread(target=_tick_until, args=(stop, stall_interval),
                         name="ppl-stall-ticker", daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("studio stopped")
    finally:
        stop.set()
        httpd.server_close()
