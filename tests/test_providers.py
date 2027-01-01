"""Hosted models, against a stand-in server on this machine: no keys, no internet."""

from __future__ import annotations

import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from openfield.command import providers
from openfield.command.backends import KeywordBackend, ModelUnavailable
from openfield.command.officer import ROSTER, Trigger
from openfield.command.providers import SetupError, connect
from openfield.game import GameSession

ANSWER = '{"action": "move", "place": "hill", "report": "On our way."}'
KEY = "test-key"


@pytest.fixture(autouse=True)
def key_file(tmp_path, monkeypatch):
    """Never the developer's real keys."""
    monkeypatch.setattr(providers, "KEY_FILE", tmp_path / ".env.local")
    return providers.KEY_FILE


@pytest.mark.parametrize("line", ["K=abc", "export K = 'abc' ", '\ufeffK="abc"\r', "#K=no\nK=abc"])
def test_key_is_read_from_the_file(key_file, line):
    assert providers._saved_key("K") == ""
    key_file.write_text(line, encoding="utf-8")
    assert providers._saved_key("K") == "abc"
    assert providers._saved_key("OTHER") == ""


class FakeService:
    def __init__(self) -> None:
        self.bodies: list[dict] = []
        self.failures: list[tuple[int, dict[str, str]]] = []  # sent before any answers
        self.content: str | None = ANSWER
        service = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self, status: int, body: dict, headers: dict[str, str]) -> None:
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self) -> None:
                ok = self.headers.get("Authorization") == f"Bearer {KEY}"
                self._reply(200 if ok else 401, {}, {})

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                service.bodies.append(body)
                if service.failures:
                    status, headers = service.failures.pop(0)
                    self._reply(status, {"error": "no"}, headers)
                    return
                self._reply(200, {"choices": [{"message": {"content": service.content}}]}, {})

            def log_message(self, *args) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def service(monkeypatch):
    fake = FakeService()
    for name, provider in providers.HOSTED.items():
        monkeypatch.setitem(providers.HOSTED, name, dataclasses.replace(provider, url=fake.url))
        monkeypatch.setenv(provider.key_variable, KEY)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def _request():
    """A real request, as the game would build it."""
    captured = []

    class Capture(KeywordBackend):
        def submit(self, request):
            captured.append(request)
            return super().submit(request)

    GameSession(Capture(), soldiers_per_century=8).staff.send_order("Titus, take the hill")
    assert captured[0].officer in ROSTER and captured[0].trigger is Trigger.ORDER
    return captured[0]


def test_groq_request_has_what_groq_needs(service) -> None:
    assert connect("groq").submit(_request()).result().text == ANSWER
    body = service.bodies[0]
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert "maxLength" not in json.dumps(body)
    assert "chat_template_kwargs" not in body
    connect("groq", "qwen/qwen3.8-27b").submit(_request()).result()
    assert service.bodies[1]["reasoning_effort"] == "none"


def test_only_questions_that_ask_for_it_are_thought_over(service) -> None:
    backend = connect("cerebras")
    backend.submit(_request()).result()
    backend.submit(dataclasses.replace(_request(), think=True)).result()
    assert [b["reasoning_effort"] for b in service.bodies] == ["none", "low"]
    assert service.bodies[1]["max_tokens"] > service.bodies[0]["max_tokens"]


def test_openrouter_only_uses_hosts_that_enforce_the_format(service) -> None:
    connect("openrouter").submit(_request()).result()
    assert service.bodies[0]["provider"] == {"require_parameters": True}


def test_missing_or_wrong_key_is_explained_without_showing_it(service, monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "wrong-key")
    with pytest.raises(SetupError, match="GROQ_API_KEY") as refused:
        connect("groq")
    assert "wrong-key" not in str(refused.value)
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(SetupError, match="console.groq.com"):
        connect("groq")


@pytest.mark.parametrize("pasted", [f"\x1b[200~{KEY}\x1b[201~", f"\x16{KEY}", f" {KEY}\r\n"])
def test_hidden_characters_from_pasting_are_removed(service, monkeypatch, pasted: str) -> None:
    monkeypatch.setenv("GROQ_API_KEY", pasted)
    assert connect("groq").submit(_request()).result().text == ANSWER


def test_a_paste_that_only_typed_ctrl_v_is_explained(service, monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "\x16")
    with pytest.raises(SetupError, match="paste didn't work"):
        connect("groq")


def test_short_rate_limit_is_waited_out(service) -> None:
    service.failures = [(429, {"Retry-After": "0.05"})]
    assert connect("groq").submit(_request()).result().text == ANSWER
    assert len(service.bodies) == 2


def test_a_model_over_its_limit_is_swapped_and_left_to_rest(service) -> None:
    backend = connect("groq")
    service.failures = [(429, {"Retry-After": "300"})]
    assert backend.submit(_request()).result().model == "openai/gpt-oss-20b"
    assert backend.submit(_request()).result().model == "openai/gpt-oss-20b"
    assert [b["model"] for b in service.bodies] == [
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "openai/gpt-oss-20b",
    ]


def test_all_models_over_their_limits_fails_fast_and_says_when_to_retry(service) -> None:
    service.failures = [(429, {"Retry-After": wait}) for wait in ("300", "200", "400")]
    with pytest.raises(ModelUnavailable, match="try again in 200s"):
        connect("groq").submit(_request()).result()
    assert len(service.bodies) == 3
    assert service.bodies[2]["reasoning_effort"] == "none"  # each keeps its own settings


def test_a_garbled_answer_is_asked_for_once_more(service) -> None:
    service.failures = [(400, {})]
    assert connect("groq", "openai/gpt-oss-20b").submit(_request()).result().text == ANSWER
    service.failures = [(400, {})] * 2
    with pytest.raises(ModelUnavailable, match="server error 400"):
        connect("groq", "openai/gpt-oss-20b").submit(_request()).result()


def test_naming_a_model_means_only_that_model(service) -> None:
    service.failures = [(429, {"Retry-After": "300"})]
    with pytest.raises(ModelUnavailable):
        connect("groq", "openai/gpt-oss-120b").submit(_request()).result()
    assert len(service.bodies) == 1


def test_hosted_officers_play_and_survive_an_outage(service) -> None:
    session = GameSession(connect("groq"), seed=3, soldiers_per_century=8, wait_for_model=True)
    session.staff.send_order("Titus, take the hill")
    for _ in range(20):
        session.advance()
    titus = next(p for p in session.staff.posts if p.officer.name == "Titus")
    assert titus.decision.place == "hill"

    service.failures = [(429, {"Retry-After": "0.05"})] * 2 + [(500, {})]
    session.staff.send_order("Titus, take the farm")
    for _ in range(20):
        session.advance()
    assert titus.decision.place == "hill"  # keeps doing what he was doing
    assert any("server error 500" in line.text for line in session.staff.log)

    service.content = None  # all its tokens spent on reasoning
    session.staff.send_order("Titus, take the farm")
    for _ in range(20):
        session.advance()
    assert any("empty answer" in line.text for line in session.staff.log)
