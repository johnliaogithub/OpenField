"""The chain of command: riders, officers' answers, and what Cohorts then do."""

from __future__ import annotations

import json
from concurrent.futures import Future

import pytest
from openfield.command.backends import KeywordBackend
from openfield.command.officer import ROSTER, Trigger, parse_decision
from openfield.command.staff import addressed_wings
from openfield.game import PLAYER, GameSession


class HeldBackend:
    """Answers only when told to, standing in for a slow model."""

    def __init__(self) -> None:
        self.requests = []
        self.futures: list[Future[str]] = []

    def submit(self, request) -> Future[str]:
        self.requests.append(request)
        self.futures.append(Future())
        return self.futures[-1]

    def answer(self, index: int, action: str, place: str, report: str = "Yes.") -> None:
        text = json.dumps({"action": action, "place": place, "report": report})
        self.futures[index].set_result(text)


def _session(backend, **kwargs) -> GameSession:
    return GameSession(backend, seed=3, soldiers_per_century=16, **kwargs)


def _run(session: GameSession, seconds: int) -> None:
    for _ in range(seconds):
        session.advance()


def _post(session: GameSession, wing: str):
    return next(p for p in session.staff.posts if p.officer.wing == wing)


@pytest.mark.parametrize(
    ("text", "wings"),
    [
        ("Advance the left flank to the riverbank", ["left"]),
        ("Gaius, take the farm", ["right"]),
        ("Left hold, right attack", ["left", "right"]),
        ("Gaius, support Titus at the hill", ["right"]),
        ("Centre, go and support Marcus on the left", ["centre"]),
        ("Center, up the hill", ["centre"]),
        ("Hold your ground", ["left", "centre", "right"]),
        ("Everyone follow Marcus", ["left", "centre", "right"]),
    ],
)
def test_riders_go_to_whoever_the_order_names(text: str, wings: list[str]) -> None:
    assert addressed_wings(text, ROSTER) == wings


def test_left_is_the_players_left() -> None:
    session = _session(KeywordBackend())
    ys = [session.env.units[session.staff.own_ids[w]].y for w in ("left", "centre", "right")]
    assert ys == sorted(ys, reverse=True)
    assert session.staff.locate("enemy_left")[1] > session.staff.locate("enemy_right")[1]


def test_order_takes_effect_on_arrival_even_if_the_model_answers_instantly() -> None:
    session = _session(KeywordBackend())
    session.staff.send_order("Left flank, march to the riverbank")
    _run(session, 3)
    assert _post(session, "left").decision.place == "here"
    _run(session, 20)
    assert _post(session, "left").decision.place == "riverbank"
    assert _post(session, "right").decision.place == "here"


def test_slow_model_delays_the_officer_but_not_the_battle() -> None:
    backend = HeldBackend()
    session = _session(backend)
    session.staff.send_order("Left flank, march to the riverbank")
    _run(session, 30)  # the rider arrived long ago
    assert session.staff.now == pytest.approx(30.0)
    assert _post(session, "left").decision.place == "here"
    backend.answer(0, "move", "riverbank")
    _run(session, 1)
    assert _post(session, "left").decision.place == "riverbank"


def test_a_late_answer_cannot_undo_a_newer_order() -> None:
    backend = HeldBackend()
    session = _session(backend)
    session.staff.send_order("Left, march to the riverbank")
    session.staff.send_order("Left, march to the hill")
    _run(session, 25)
    backend.answer(1, "move", "hill")
    _run(session, 1)
    backend.answer(0, "move", "riverbank")
    _run(session, 1)
    assert _post(session, "left").decision.place == "hill"


def test_men_actually_go_where_the_officer_decides() -> None:
    session = _session(KeywordBackend())
    session.staff.send_order("Left flank, march to the riverbank")
    before = session.env.fighting_position(_post(session, "left").unit_id)
    _run(session, 60)
    x, y = session.env.fighting_position(_post(session, "left").unit_id)
    assert x > before[0] + 20 and y > before[1] + 10


def test_reports_ride_back_before_the_player_reads_them() -> None:
    session = _session(KeywordBackend())
    session.staff.send_order("Titus, take the hill")
    while _post(session, "centre").decision.place != "hill":
        session.advance()
    assert not [line for line in session.staff.log if line.speaker == "Titus"]
    _run(session, 15)
    assert [line for line in session.staff.log if line.speaker == "Titus"]


def test_a_dead_model_is_reported_and_changes_nothing() -> None:
    backend = HeldBackend()
    session = _session(backend)
    session.staff.send_order("Left, march to the hill")
    backend.futures[0].set_exception(ConnectionRefusedError("refused"))
    _run(session, 25)
    assert _post(session, "left").decision.action == "hold"
    assert "no answer" in session.staff.log[-1].text


def test_officers_are_asked_when_the_enemy_gets_close() -> None:
    backend = HeldBackend()
    session = _session(backend)
    while not backend.requests and session.result is None:
        session.advance()
    assert backend.requests[0].trigger is Trigger.CONTACT


def test_answers_outside_the_rules_are_rejected() -> None:
    places = ["here", "hill"]
    good = '{"action": "move", "place": "hill", "report": "Going."}'
    assert parse_decision(good, places).place == "hill"
    for bad in ("not json", "[]", good.replace("hill", "moon"), good.replace("move", "fly")):
        with pytest.raises(ValueError):
            parse_decision(bad, places)


def test_same_answers_give_the_same_battle_and_a_training_record(tmp_path) -> None:
    results = []
    for run in ("a", "b"):
        path = tmp_path / f"{run}.jsonl"
        session = _session(KeywordBackend(), wait_for_model=True, record_to=path)
        session.staff.send_order("Everyone attack the enemy")
        while session.result is None:
            session.advance()
        results.append((session.result, session.fighting(PLAYER), path.read_text()))
    assert results[0] == results[1]
    records = [json.loads(line) for line in results[0][2].splitlines()]
    assert {r["officer"] for r in records} == {"Marcus", "Titus", "Gaius"}
    assert sum(r["kills"] for r in records) > 0
    assert records[0]["messages"][0]["role"] == "system"
