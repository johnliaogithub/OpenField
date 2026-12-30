"""Where officers' answers come from. A backend takes a DecisionRequest and
returns a Future of raw JSON text; it never touches the simulation."""

from __future__ import annotations

import json
import re
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Protocol

from openfield.command.officer import HERE, WINGS, DecisionRequest, Trigger


class Backend(Protocol):
    def submit(self, request: DecisionRequest) -> Future[str]: ...


class ChatBackend:
    """Any OpenAI-compatible chat server: llama.cpp's llama-server on a
    laptop, vLLM on a training GPU. Requests are sent concurrently and left
    to the server to batch, which is what those servers are good at."""

    def __init__(
        self,
        url: str = "http://127.0.0.1:8080/v1",
        max_concurrent: int = 3,
        timeout_s: float = 60.0,
        temperature: float = 0.3,
    ) -> None:
        self.url = url.rstrip("/")
        self.timeout_s = timeout_s
        self.temperature = temperature
        self._pool = ThreadPoolExecutor(max_concurrent, thread_name_prefix="officer")

    def submit(self, request: DecisionRequest) -> Future[str]:
        return self._pool.submit(self._ask, request)

    def _ask(self, request: DecisionRequest) -> str:
        body = {
            "model": request.officer.model or "default",
            "messages": list(request.messages),
            "temperature": self.temperature,
            "max_tokens": 120,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "decision", "strict": True, "schema": request.schema},
            },
            # Answer directly: a "thinking" preamble costs many seconds on a CPU.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        http_request = urllib.request.Request(
            f"{self.url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(http_request, timeout=self.timeout_s) as response:
            return json.load(response)["choices"][0]["message"]["content"]

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


class KeywordBackend:
    """No model: matches words. Instant and deterministic, for tests and for
    playing without a server. It is also the baseline a model has to beat."""

    def submit(self, request: DecisionRequest) -> Future[str]:
        future: Future[str] = Future()
        future.set_result(json.dumps(self._answer(request)))
        return future

    def _answer(self, request: DecisionRequest) -> dict[str, str]:
        wing = request.officer.wing
        if request.trigger is Trigger.LOSSES:
            return {"action": "hold", "place": HERE, "report": "Heavy losses here, General."}
        if request.trigger is Trigger.CONTACT:
            nearest = min(
                (e for e in request.situation.enemies if e.men > 0),
                key=lambda e: (
                    abs(e.x - request.situation.own.x) + abs(e.y - request.situation.own.y)
                ),
            )
            return {"action": "attack", "place": nearest.label, "report": "Engaging the enemy."}

        text = _part_for(wing, request.officer.name, request.order_text.lower())
        places = request.schema["properties"]["place"]["enum"]
        place = next((p for p in places if p != HERE and re.search(rf"\b{p}\b", text)), None)
        if re.search(r"\b(retreat|withdraw|fall back|pull back)\b", text):
            return {"action": "retreat", "place": place or "camp", "report": "Falling back."}
        if re.search(r"\b(attack|charge|engage)\b", text):
            target = f"enemy_{wing}" if f"enemy_{wing}" in places else HERE
            action = "attack" if target != HERE else "hold"
            return {"action": action, "place": target, "report": "Attacking."}
        if place:
            return {"action": "move", "place": place, "report": f"Marching to the {place}."}
        return {"action": "hold", "place": HERE, "report": "Holding here."}


def _part_for(wing: str, name: str, text: str) -> str:
    """ "left hold, right attack" -> the clause that starts with this wing."""
    clauses = re.split(rf"\b(?=(?:{'|'.join(WINGS)}|center)\b)", text)
    mine = [c for c in clauses if re.match(rf"{wing}|{name.lower()}", c)]
    return " ".join(mine) or text
