"""Unit tests for the agent API against a tiny in-process mock API."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pilldrops import Agent, APIError, Sandbox  # noqa: E402

# Frames split mid-line, a keepalive comment, and another turn's events mixed in.
_SSE_CHUNKS = [
    b": keepalive\n\n",
    b'id: 4\ndata: {"seq":4,"type":"turn.output","turn_id":"t_other","payload":{"text":"no"}}\n\n',
    b'id: 5\ndata: {"seq":5,"type":"turn.out',
    b'put","turn_id":"t_1","payload":{"text":"hel"}}\n\nid: 6\r\ndata: {"seq":6,"type":"turn.output",',
    b'"turn_id":"t_1","payload":{"text":"lo"}}\r\n\r\n',
    b'id: 7\ndata: {"seq":7,"type":"turn.finished","turn_id":"t_1"}\n\n',
]


class _Handler(BaseHTTPRequestHandler):
    calls = []
    unreachable = 0

    def log_message(self, *_):
        pass

    def _json(self, code, obj):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def _handle(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        body = json.loads(raw) if raw else None
        _Handler.calls.append((self.command, self.path, body, self.headers.get("Authorization")))
        path = self.path.split("?")[0]
        if path == "/v1/sandboxes":
            return self._json(201, {"id": "sb_1", "template": "claude", "status": "running"})
        if path.endswith("/events"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for chunk in _SSE_CHUNKS:
                self.wfile.write(chunk)
                self.wfile.flush()
            return
        if path.endswith("/turns") and self.command == "POST":
            if _Handler.unreachable:
                _Handler.unreachable -= 1
                return self._json(503, {"error": "agent_unreachable"})
            if body["message"] == "broke":
                return self._json(402, {"error": "out of credits"})
            return self._json(202, {"turn_id": "t_1", "state": "queued", "seq": 3})
        if path.endswith("/turns"):
            return self._json(200, {"turns": [{"id": "t_1"}]})
        if path.endswith("/chats"):
            return self._json(200, {"chats": [{"id": "t_1", "title": "hi"}]})
        if path.endswith("/tokens"):
            return self._json(201, {"token": {"id": "aat_1", "secret": "sfa_x"}})
        if "/turns/" in path and self.command == "GET":
            return self._json(200, {"id": "t_1", "state": "done", "response": "hello"})
        self._json(200, {})

    do_GET = do_POST = do_PATCH = _handle


@pytest.fixture
def base(monkeypatch):
    _Handler.calls = []
    _Handler.unreachable = 0
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    monkeypatch.setenv("PILLDROPS_API_URL", url)
    monkeypatch.setenv("PILLDROPS_API_KEY", "sfc_test")
    yield url
    httpd.shutdown()


def test_requests_go_to_the_sandbox_agent_api(base):
    agent = Agent("sb_1")
    agent.ask("hi", thread="new", mode="autonomous", priority=True, wake=False)
    agent.turns()
    agent.chats()
    agent.update_chat("t_1", title="")
    agent.interrupt("t_1", grace_seconds=5)
    agent.decide("ap_1", "allow", remember="session")
    agent.create_token(["agent:read"], label="ci", ttl_seconds=3600)
    p = "/v1/sandboxes/sb_1/agent"
    assert [c[:3] for c in _Handler.calls] == [
        ("POST", f"{p}/turns", {"message": "hi", "thread": "new", "mode": "autonomous",
                                "priority": True, "wake": False}),
        ("GET", f"{p}/turns", None),
        ("GET", f"{p}/chats", None),
        ("PATCH", f"{p}/chats/t_1", {"title": ""}),
        ("POST", f"{p}/turns/t_1/interrupt", {"grace_seconds": 5}),
        ("POST", f"{p}/approvals/ap_1", {"decision": "allow", "remember": "session"}),
        ("POST", f"{p}/tokens", {"scopes": ["agent:read"], "label": "ci", "ttl_seconds": 3600}),
    ]
    assert all(c[3] == "Bearer sfc_test" for c in _Handler.calls)


def test_run_streams_only_its_own_turn(base):
    texts = []
    turn = Agent("sb_1").run("hi", on_text=texts.append)
    assert texts == ["hel", "lo"]
    assert turn["response"] == "hello"
    assert ("GET", "/v1/sandboxes/sb_1/agent/events?since_seq=3", None, "Bearer sfc_test") in _Handler.calls


def test_ask_waits_for_a_starting_agent(base):
    _Handler.unreachable = 2
    assert Agent("sb_1").ask("hi")["turn_id"] == "t_1"
    assert sum(1 for c in _Handler.calls if c[1].endswith("/turns")) == 3


def test_ask_does_not_retry_other_errors(base):
    with pytest.raises(APIError) as err:
        Agent("sb_1").ask("broke")
    assert err.value.status == 402 and len(_Handler.calls) == 1


def test_create_sends_agent_options_and_shares_the_key(base):
    sb = Sandbox.create(template="claude", secret_refs=["ANTHROPIC_API_KEY"], agent_mode="autonomous")
    assert _Handler.calls[0][2]["secret_refs"] == ["ANTHROPIC_API_KEY"]
    assert _Handler.calls[0][2]["agent_mode"] == "autonomous"
    sb.agent.chats()
    assert _Handler.calls[-1][1:] == ("/v1/sandboxes/sb_1/agent/chats", None, "Bearer sfc_test")


# The shared API host refuses agent tokens; the sandbox's own origin takes them on /v1/agent.
def test_agent_token_uses_the_origin_path(base):
    Agent("sb_1", api_url=base, api_key="sfa_x").chats()
    assert _Handler.calls[-1][1:] == ("/v1/agent/chats", None, "Bearer sfa_x")


def test_a_chat_can_start_on_a_repo_and_become_a_pull_request(base):
    agent = Agent("sb_1")
    agent.ask("fix the build", thread="new", repo="https://github.com/acme/app", ref="main")
    agent.pull_request("t_1", draft=True)
    p = "/v1/sandboxes/sb_1/agent"
    assert [c[:3] for c in _Handler.calls] == [
        ("POST", f"{p}/turns", {"message": "fix the build", "thread": "new",
                                "repo": "https://github.com/acme/app", "ref": "main"}),
        ("POST", f"{p}/chats/t_1/pull-request", {"draft": True}),
    ]
