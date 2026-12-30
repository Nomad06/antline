"""Drive the panel's Handler in-process, the way tests/test_panel_api.py
always has, with the session cookie, Host, token and JSON headers a browser on
the studio sends. No socket is bound and no server is left running."""
import http.client
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome

from ppl import models
from ppl.panel import jobs, server, session

PORT = 8787
HOST = "127.0.0.1:%d" % PORT


def make_repo(files=None, branch="main", remote=None):
    """A committed git repository in a temporary directory. A str value is
    written as text, a bytes value as raw bytes. Git runs without the host's
    global and system config, so a signing key or a hooks path set there
    cannot break the commit."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    repo = Path(tmphome.mkdtemp(prefix="pplrepo-"))
    subprocess.run(["git", "init", "-q", "-b", branch, str(repo)], check=True, env=env)
    for rel, content in (files or {"README.md": "demo\n"}).items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "-m", "base"], check=True, env=env)
    if remote:
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", remote],
                       check=True, env=env)
    return repo


def ensure_session():
    if session.token() is None or session.port() != PORT:
        session.start(PORT)
    return session.token()


def page_headers():
    """What a browser sends for a page or a file of the studio: the cookie, no token."""
    ensure_session()
    return {"Cookie": session.cookie_header().split(";")[0], "Host": HOST}


def session_headers():
    """What the studio's pages send with a request for data: the token too."""
    return dict(page_headers(), **{"X-PPL": session.token()})


def write_headers():
    return dict(session_headers(), **{"Content-Type": "application/json"})


def _message(*layers):
    """The headers as the http.client.HTTPMessage serve() hands the Handler,
    so a lookup ignores case the way it does in production. A later layer
    replaces a header an earlier one set, whatever its case."""
    message = http.client.HTTPMessage()
    for layer in layers:
        for name, value in layer.items():
            del message[name]
            message[name] = value
    return message


def make_handler(method, path, headers=None, body=b"", base=None):
    merged = _message(session_headers() if base is None else base, headers or {})
    if body and "Content-Length" not in merged:
        merged["Content-Length"] = str(len(body))
    handler = server.Handler.__new__(server.Handler)
    handler.headers = merged
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.path = path
    handler.command = method
    handler.request_version = "HTTP/1.1"
    handler.client_address = ("127.0.0.1", 12345)
    handler.requestline = "%s %s HTTP/1.1" % (method, path)
    handler.close_connection = True
    return handler


def parse(handler):
    raw = handler.wfile.getvalue()
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split(" ", 2)[1])
    headers = {}
    for line in lines[1:]:
        key, _, value = line.partition(":")
        headers[key.strip()] = value.strip()
    if headers.get("Content-Type", "").startswith("application/json") and body:
        return status, json.loads(body), headers
    return status, body, headers


def call(method, path, body=None, headers=None, base=None):
    data = b"" if body is None else json.dumps(body).encode("utf-8")
    if base is None:
        base = session_headers() if method == "GET" else write_headers()
    handler = make_handler(method, path, headers, data, base)
    getattr(handler, "do_" + method)()
    return parse(handler)


class StudioTestCase(unittest.TestCase):
    """A fresh HOME, data root and Claude home per test, the session started and
    the Claude version pinned."""

    _ENV = ("HOME", "PPL_HOME", "PPL_CLAUDE_HOME")

    def setUp(self):
        self._saved_env = {name: os.environ.get(name) for name in self._ENV}
        os.environ["HOME"] = tmphome.mkdtemp(prefix="pplfakehome-")
        os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")
        os.environ["PPL_CLAUDE_HOME"] = tmphome.mkdtemp(prefix="pplclaudehome-")
        ensure_session()
        patcher = mock.patch.object(models, "claude_version", lambda binary="claude": "9.9.9")
        patcher.start()
        self.addCleanup(patcher.stop)

    def rendered_files(self):
        """Every agent file or pipeline skill under the HOME and the Claude home: none, since
        only a lane renders them, into its own start directory."""
        found = []
        for root in (os.environ["HOME"], os.environ["PPL_CLAUDE_HOME"]):
            found += [str(path) for path in Path(root).rglob("ppl-*.md")]
            found += [str(path) for path in Path(root).rglob("pipeline/SKILL.md")]
        return found

    def wait(self, payload):
        """The finished state of the job a {"job": id} response started."""
        self.assertTrue(jobs.JOBS.wait(payload["job"], timeout=60))
        status, state, _ = call("GET", "/api/jobs/%s" % payload["job"])
        self.assertEqual(status, 200)
        return state

    def tearDown(self):
        for name, value in self._saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
