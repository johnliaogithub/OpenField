"""Where officers' answers come from. A backend takes a DecisionRequest and
returns a Future of an Answer holding raw JSON text; it never touches the simulation."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, NamedTuple, Protocol

from openfield.command.battlefield import distance
from openfield.command.officer import (
    ARRIVED,
    BESIDE,
    CENTURIONS,
    HERE,
    NOTHING,
    WINGS,
    DecisionRequest,
    Officer,
    Trigger,
    addressed_wings,
)


class Answer(NamedTuple):
    text: str
    model: str  # what actually answered; training data has to be labelled with this


class Backend(Protocol):
    model: str  # what answers when an officer has no model of his own

    def submit(self, request: DecisionRequest) -> Future[Answer]: ...


class ModelUnavailable(OSError):
    """The server refused or couldn't be reached. The message is written for
    the player, who sees it in the battle log."""


class ChatBackend:
    """Any OpenAI-compatible chat server: llama.cpp's llama-server on a
    laptop, vLLM on a training GPU, or a hosted service (see providers.py).
    Requests are sent concurrently and left to the server to batch."""

    def __init__(
        self,
        url: str = "http://127.0.0.1:8080/v1",
        model: str = "default",
        api_key: str = "",
        extra: dict[str, Any] | None = None,
        fallbacks: tuple[tuple[str, dict[str, Any]], ...] = (),
        thinking: dict[str, Any] | None = None,
        max_tokens: int = 200,
        limit_text_length: bool = True,
        patience_s: float = 10.0,
        max_concurrent: int = 3,
        timeout_s: float = 60.0,
        temperature: float = 0.3,
    ) -> None:
        """`extra` is merged into each request body, for settings that differ
        between services. `fallbacks` are (model, extra) pairs to use, in order,
        while earlier models are over their limit. `thinking` replaces
        parts of the body for requests that ask for it (DecisionRequest.think).
        `limit_text_length` keeps `maxLength` in the schema, which not every service
        accepts. `patience_s` is the longest rate-limit pause worth sitting out; beyond
        it the request fails."""
        self.url = url.rstrip("/")
        self.model = model
        self.extra = extra or {}
        self.fallbacks = fallbacks
        self.thinking = thinking or {}
        self._resting_until: dict[str, float] = {}
        self.max_tokens = max_tokens
        self.limit_text_length = limit_text_length
        self.patience_s = patience_s
        self.timeout_s = timeout_s
        self.temperature = temperature
        self.tokens = {"in": 0, "cached": 0, "out": 0}  # what a service charges for
        self.answer_seconds: list[float] = []  # server time only, no queueing or pauses
        self._headers = {
            "Content-Type": "application/json",
            # Python's default is blocked by some hosts' bot protection.
            "User-Agent": "python-client/1.0",
        }
        if api_key:
            self._headers["Authorization"] = f"Bearer {api_key}"
        self._pool = ThreadPoolExecutor(max_concurrent, thread_name_prefix="officer")

    def submit(self, request: DecisionRequest) -> Future[Answer]:
        return self._pool.submit(self._ask, request)

    def _ask(self, request: DecisionRequest) -> Answer:
        schema = request.schema
        if not self.limit_text_length:
            properties = {
                name: {key: value for key, value in field.items() if key != "maxLength"}
                for name, field in schema["properties"].items()
            }
            schema = schema | {"properties": properties}
        body = {
            "messages": list(request.messages),
            "temperature": self.temperature,
            "max_tokens": max(request.max_tokens, self.max_tokens),
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "decision", "strict": True, "schema": schema},
            },
        }
        # An officer's own model (a trained adapter) has no substitute.
        own = request.officer.model
        choices = ((own, self.extra),) if own else ((self.model, self.extra), *self.fallbacks)
        if request.think:
            choices = tuple((model, extra | self.thinking) for model, extra in choices)
        reply, model = self._first_available(body, choices)
        content = reply["choices"][0]["message"].get("content")
        if not content:  # a reasoning model can spend its whole allowance thinking
            raise ValueError("the model returned an empty answer")
        return Answer(content, model)

    def _first_available(
        self, body: dict[str, Any], choices: tuple[tuple[str, dict[str, Any]], ...]
    ) -> tuple[dict[str, Any], str]:
        """Tries each model that isn't resting from a rate limit. If all of
        them are, waits for the first one back, within patience_s. One 400 is
        forgiven: it's also what a service says when its model garbled the
        answer format, and asking again usually works."""
        deadline = time.monotonic() + self.patience_s
        garbled = False
        while True:
            for model, extra in choices:
                if self._resting_until.get(model, 0.0) > time.monotonic():
                    continue
                try:
                    return self._post(body | {"model": model} | extra), model
                except urllib.error.HTTPError as error:
                    if error.code == 400 and not garbled:
                        garbled = True
                        continue
                    if error.code != 429:
                        raise ModelUnavailable(_explain(error)) from None
                    self._resting_until[model] = time.monotonic() + _retry_after(error)
            back = min(self._resting_until.get(model, 0.0) for model, _extra in choices)
            if back > deadline:
                wait = max(1, round(back - time.monotonic()))
                raise ModelUnavailable(f"rate limit reached; try again in {wait}s")
            time.sleep(max(0.0, back - time.monotonic()))

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.url}/chat/completions",
            data=json.dumps(body).encode(),
            headers=self._headers,
        )
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
            reply = json.load(response)
        self.answer_seconds.append(time.perf_counter() - started)
        usage = reply.get("usage") or {}
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        self.tokens["in"] += usage.get("prompt_tokens") or 0
        self.tokens["cached"] += cached
        self.tokens["out"] += usage.get("completion_tokens") or 0
        return reply

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def _retry_after(error: urllib.error.HTTPError) -> float:
    try:
        return max(0.05, float(error.headers.get("Retry-After", "")))
    except ValueError:
        return 10.0


def _explain(error: urllib.error.HTTPError) -> str:
    if error.code in (401, 403):
        return f"the API key was refused ({error.code})"
    if error.code == 402:
        return "out of credit (402)"
    detail = error.read(300).decode(errors="replace").strip()
    return f"server error {error.code}: {detail}"


class KeywordBackend:
    """No model: matches words. Instant and deterministic, for tests and for
    playing without a server. It is also the baseline a model has to beat."""

    model = "keyword"

    def submit(self, request: DecisionRequest) -> Future[Answer]:
        future: Future[Answer] = Future()
        answer = self._answer(request)
        if request.officer.unit == "century":  # he only speaks up when there's news
            said = answer.pop("report")
            answer |= {"obeys": True, "news": said if request.trigger is Trigger.LOSSES else ""}
        future.set_result(Answer(json.dumps(answer), self.model))
        return future

    def _answer(self, request: DecisionRequest) -> dict[str, Any]:
        wing = request.officer.wing
        if request.officer.unit == "cohort":
            return _pass_on(request)
        if request.trigger is Trigger.LOSSES:
            return {"action": "hold", "place": HERE, "report": "Heavy losses here, General."}
        if request.trigger is Trigger.AWAITED and request.current.place.startswith(BESIDE):
            enemy = "enemy_" + request.current.place.rsplit("_", 1)[1]
            return {"action": "attack", "place": enemy, "report": "Into their side!"}
        running = [e for e in request.situation.enemies if e.running > 0]
        running.sort(key=lambda e: distance(e.position, request.situation.own.position))
        if request.trigger is Trigger.ENEMY_RUNS:
            if request.officer.chases and running:
                return {"action": "pursue", "place": running[0].label, "report": "After them!"}
            now = request.current
            if now.place in request.schema["properties"]["place"]["enum"] and not (
                now.action == "attack" and now.place in {e.label for e in running if e.men == 0}
            ):  # carry on as he was
                wake, same = now.wake, {"action": now.action, "place": now.place}
                return same | {"wake": wake, "memory": now.memory, "report": "They're running."}
            return {"action": "hold", "place": HERE, "report": "They're running. We stand."}
        if request.trigger in (Trigger.AWAITED, Trigger.TARGET_GONE, Trigger.CHASE_OVER):
            return {"action": "hold", "place": HERE, "report": "Holding here."}
        if request.trigger is Trigger.CONTACT:
            if request.current.place.startswith(BESIDE):  # on his way round: carry on
                return {
                    "action": "move",
                    "place": request.current.place,
                    "wake": ARRIVED,
                    "report": "Going round them.",
                }
            nearest = min(
                (e for e in request.situation.enemies if e.men > 0),
                key=lambda e: (
                    abs(e.x - request.situation.own.x) + abs(e.y - request.situation.own.y)
                ),
            )
            return _attack(request, nearest.label, "Engaging the enemy.")

        text = _part_for(request.officer, request.order_text.lower())
        places = request.schema["properties"]["place"]["enum"]
        place = next((p for p in places if p != HERE and re.search(rf"\b{p}\b", text)), None)
        if re.search(r"\b(retreat|withdraw|fall back|pull back)\b", text):
            return {"action": "retreat", "place": place or "camp", "report": "Falling back."}
        if running and re.search(r"\b(pursue|chase|hunt|run (them|him) down)\b", text):
            return {"action": "pursue", "place": running[0].label, "report": "After them!"}
        if re.search(r"\b(attack|charge|engage|pursue|chase|hunt)\b", text):
            target = f"enemy_{wing}" if f"enemy_{wing}" in places else HERE
            if target == HERE:
                return {"action": "hold", "place": HERE, "report": "Nobody to attack."}
            flank = re.search(r"\b(left|right) side\b", text)
            return _attack(request, target, "Attacking.", f"{flank[1]}_of_" if flank else "")
        if place:
            return {"action": "move", "place": place, "report": f"Marching to the {place}."}
        return {"action": "hold", "place": HERE, "report": "Holding here."}


def _pass_on(request: DecisionRequest) -> dict[str, Any]:
    """A cohort's commander who adds nothing: the General's words go to whoever they name."""
    answer = dict.fromkeys(request.schema["properties"], "") | {"obeys": True, "wake": NOTHING}
    if request.trigger is Trigger.ORDER:
        for century in addressed_wings(request.order_text, CENTURIONS):
            if century in answer:
                answer[century] = request.order_text
    return answer


def _attack(request: DecisionRequest, target: str, report: str, beside: str = "") -> dict[str, str]:
    """Straight in, or round to a side first if asked to or a friend has the front."""
    if not beside and f"attack {target}" in {
        f.doing for f in request.situation.friends if f.men > 0
    }:
        enemy = next(e for e in request.situation.enemies if e.label == target)
        beside = BESIDE[0] if request.situation.own.y > enemy.y else BESIDE[1]
    if beside:
        place, wake = f"{beside}{target}", ARRIVED
        return {"action": "move", "place": place, "wake": wake, "report": "Going round them."}
    return {"action": "attack", "place": target, "report": report}


def _part_for(officer: Officer, text: str) -> str:
    """ "left hold, right attack" -> the clause that starts with this wing."""
    clauses = re.split(rf"\b(?=(?:{'|'.join(WINGS)}|center)\b)", text)
    mine = [c for c in clauses if re.match("|".join(officer.called), c)]
    return " ".join(mine) or text
