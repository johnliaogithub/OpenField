"""Three levels: the General's orders go to one commander, and his to six centurions."""

from __future__ import annotations

import json
from concurrent.futures import Future

import pytest
from openfield.command.backends import Answer, KeywordBackend
from openfield.command.enemy import PLANS, EnemySetup
from openfield.command.officer import CENTURIES, CENTURIONS, COMMANDER, Trigger
from openfield.game import GameSession


class Scripted(KeywordBackend):
    """Centurions match words; the commander answers what the test says."""

    def __init__(self, **answer):
        self.answer, self.asked = answer, []

    def submit(self, request):
        if request.officer is not COMMANDER:
            return super().submit(request)
        self.asked.append(request)
        future: Future[Answer] = Future()
        blank = dict.fromkeys(request.schema["properties"], "") | {"wake": "nothing"}
        answer = blank | self.answer if request.trigger is Trigger.ORDER else blank
        future.set_result(Answer(json.dumps(answer), "scripted"))
        return future


def _session(backend=None, plan="dig_in", **kwargs) -> GameSession:
    return GameSession(
        backend or KeywordBackend(),
        seed=2,
        soldiers_per_century=16,
        officers=CENTURIONS,
        commander=COMMANDER,
        enemy=EnemySetup(plan, "straight"),
        wait_for_model=True,
        **kwargs,
    )


def test_an_order_goes_down_two_steps_and_one_report_comes_back():
    backend = Scripted(second="Attack enemy_second", fifth="Go to the farm", report="Two go.")
    session = _session(backend)
    staff = session.staff
    staff.send_order("Pullo, attack")
    assert [r.wing for r in staff.riders] == ["cohort"]  # even if it names a centurion
    assert not any(p.thoughts for p in staff.posts)
    while staff.riders[0].wing == "cohort" and staff.riders[0].outbound:
        session.advance()
    for _ in range(40):
        session.advance()
    orders = {p.officer.wing: p.last_order for p in staff.posts if p.last_order}
    assert orders == {"second": "Attack enemy_second", "fifth": "Go to the farm"}
    assert staff.posts[4].decision.place == "farm"
    assert [(line.speaker, line.report) for line in staff.log] == [
        ("You", "Pullo, attack"),
        ("Titus", "Two go."),
    ]
    assert {"Titus to Pullo", "Pullo", "Titus to Decimus", "Decimus"} <= {
        line.speaker for line in staff.inner_log
    }


def test_centurions_answer_to_their_commander_and_he_to_the_general():
    backend = Scripted(first="Hold here", report="Yes.")
    session = _session(backend, planning=True)
    session.staff.send_order("Hold")
    asked = backend.asked[0]
    system, now = (m["content"] for m in asked.messages)
    assert "for the General" in " ".join(system.split())
    assert all(f"- {c} (" in now and f"enemy_{c}: 16 men" in now for c in CENTURIES)
    assert 'The order: "Hold"' in now
    session.staff._apply_commander()
    system, now = (m["content"] for m in session.staff.posts[0].thoughts[0].request.messages)
    assert "the General" not in system + now
    assert "Titus commands your whole cohort" in system
    session.advance()  # planning: no rides, so both answers are in at once
    assert session.staff.posts[0].decision.action == "hold"


def test_what_centurions_do_by_themselves_reaches_him_in_batches():
    backend = Scripted(report="On our way.", **dict.fromkeys(CENTURIES, "Attack the enemy"))
    session = _session(backend, plan="gang_up")
    session.staff.send_order("Attack")
    times = []
    while session.result is None and session.staff.now < 400:
        before = len(backend.asked)
        session.advance()
        times += [session.staff.now] * (len(backend.asked) - before)
    triggers = [r.trigger for r in backend.asked]
    assert triggers.count(Trigger.CONTACT) == 1
    assert Trigger.WORD in triggers
    word = [t for t, r in zip(times, backend.asked[1:], strict=True) if r.trigger is Trigger.WORD]
    assert all(b - a >= 20 for a, b in zip(word, word[1:], strict=False))


def test_a_dead_model_leaves_the_centurions_as_they_were():
    class Dead(KeywordBackend):
        def submit(self, request):
            future: Future[Answer] = Future()
            future.set_exception(OSError("no server"))
            return future

    session = _session(Dead())
    session.staff.send_order("Attack")
    for _ in range(60):
        session.advance()
    assert any("no server" in line.report for line in session.staff.log)
    assert all(p.decision.action == "hold" for p in session.staff.posts)


@pytest.mark.parametrize("plan", PLANS)
def test_a_whole_battle_against_every_plan(plan, tmp_path):
    session = _session(plan=plan, record_to=tmp_path / "r.jsonl")
    session.staff.send_order("Everyone attack the enemy")
    for _ in range(900):
        session.advance()
    assert session.result is not None
    records = [json.loads(row) for row in (tmp_path / "r.jsonl").open()]
    assert {"Titus", "Pullo"} <= {r["officer"] for r in records}
