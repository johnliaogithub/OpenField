"""Three levels: the General's orders go to one commander, and his to six centurions."""

from __future__ import annotations

import json
from concurrent.futures import Future

import pytest
from openfield.command.backends import Answer, KeywordBackend
from openfield.command.battlefield import distance
from openfield.command.cohort import _mentions
from openfield.command.enemy import PLANS, EnemySetup
from openfield.command.officer import CENTURIES, CENTURIONS, COMMANDER, Decision, Trigger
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
        blank = dict.fromkeys(request.schema["properties"], "") | {"wake": "nothing", "obeys": True}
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
    backend = Scripted(second="Attack enemy_second", fifth="Go to the farm", news="Two go.")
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
    backend = Scripted(first="Hold here")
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
    backend = Scripted(**dict.fromkeys(CENTURIES, "Attack the enemy"))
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
    assert {"Titus", "Pullo"} <= {r["officer"] for r in records if r["type"] == "decision"}
    assert records[0]["type"] == "battle" and records[-1]["type"] == "end"
    assert records[-1]["result"] == session.result
    said = [line for r in records if r["type"] == "snapshot" for line in r["log"]]
    assert said[0][1:] == ["You", "Everyone attack the enemy"]


def test_the_commander_stands_still_or_rides_but_never_drifts():
    session = _session(plan="gang_up")
    session.staff.send_order("Everyone attack the enemy")
    spots = []
    while session.result is None and session.staff.now < 400:
        session.advance()
        spots.append(session.staff._superior_at())
    steps = [distance(a, b) for a, b in zip(spots, spots[1:], strict=False)]
    assert sum(steps) > 30  # he does follow his men
    assert steps.count(0.0) > len(steps) / 2
    creeping = [s for s in steps if 0 < s < 1]  # only the last step of a ride may be short
    rides = sum(a == 0 and b > 0 for a, b in zip(steps, steps[1:], strict=False))
    assert len(creeping) <= rides


def test_a_man_who_is_holding_is_not_told_to_hold_again():
    staff = _session().staff
    post = staff.posts[0]
    assert staff._pointless(post, "Hold where you are.")
    assert not staff._pointless(post, "Attack enemy_first head on.")
    assert not staff._pointless(post, "Hold off enemy_first at the farm.")


class Replies(Scripted):
    """Centurions give the test's reply to everything; only orders are really asked."""

    def __init__(self, obeys=True, news="", **answer):
        super().__init__(**answer)
        self.reply = {"obeys": obeys, "news": news}

    def submit(self, request):
        if request.officer is COMMANDER:
            return super().submit(request)
        future: Future[Answer] = Future()
        answer = {"action": "hold", "place": "here", "wake": "nothing", "memory": ""}
        future.set_result(Answer(json.dumps(answer | self.reply), "scripted"))
        return future


def _after_one_order(backend) -> GameSession:
    session = _session(backend)
    session.staff.send_order("Hold")
    for _ in range(60):
        session.advance()
    return session


def test_a_plain_yes_is_a_tick_and_wakes_nobody():
    backend = Replies(second="Hold where you are")
    staff = _after_one_order(backend).staff
    assert [r.trigger for r in backend.asked] == [Trigger.ORDER]
    assert "He confirmed." in staff._situation_prompt(Trigger.WORD, "", "")
    assert [line.speaker for line in staff.log] == ["You"]
    assert staff.confirmed == [(0, "Titus")]


@pytest.mark.parametrize(
    ("obeys", "news", "told"),
    [
        (True, "Horsemen in the wood!", 'Pullo obeys: "Horsemen in the wood!"'),
        (False, "We are surrounded.", 'Pullo does not obey, but does this, hold here: "We are'),
    ],
)
def test_news_and_refusals_wake_the_commander(obeys, news, told):
    backend = Replies(obeys, news, second="Hold where you are")
    _after_one_order(backend)
    assert [r.trigger for r in backend.asked] == [Trigger.ORDER, Trigger.WORD]
    assert told in backend.asked[1].messages[1]["content"]


def test_the_commanders_refusal_reaches_the_general_in_words():
    staff = _after_one_order(Scripted(obeys=False, news="They are too many.")).staff
    assert [line.report for line in staff.log] == ["Hold", "They are too many."]
    assert staff.confirmed == []


def test_he_speaks_of_flanks_as_they_stand_now():
    staff = _session().staff
    say = staff._for_the_general
    assert say("Lucius's century is nearly destroyed.") == "My left flank is nearly destroyed."
    assert say("Lucius and Pullo hold.") == "My left flank hold."
    assert say("enemy_sixth is beaten") == "The enemy before my right flank is beaten"
    assert say("Quintus holds the centre.") == "My centre holds the centre."
    spots = {p.unit_id: staff.env.fighting_position(p.unit_id) for p in staff.posts}
    servius, lucius = staff.posts[5].unit_id, staff.posts[0].unit_id
    where = staff.env.fighting_position
    staff.env.fighting_position = lambda u: spots[lucius] if u == servius else where(u)
    assert say("Servius is breaking.") == "My left flank is breaking."  # sent over from the right


def test_the_general_always_hears_that_a_flank_is_engaged():
    """Even when the model itself says nothing, or speaks of something else."""
    assert _mentions("My left flank fights.", "my left flank is engaged")
    assert not _mentions("My centre holds.", "my left flank is engaged")
    backend = Scripted(**dict.fromkeys(CENTURIES, "Attack the enemy"))
    session = _session(backend, plan="dig_in")
    staff = session.staff
    staff.send_order("Attack")
    began = heard = None
    while session.result is None and heard is None and staff.now < 400:
        session.advance()
        if began is None and any(staff._foes(p.unit_id) for p in staff.posts):
            began = staff.now
        heard = next((line for line in staff.log if "engaged" in line.report), None)
    assert heard is not None and heard.speaker == "Titus"
    assert "flank is engaged" in heard.report or "centre is engaged" in heard.report
    assert heard.time - began < 45  # he notices, then a rider brings it
    asked = next(r for r in backend.asked if "tell him in your news" in r.messages[1]["content"])
    assert "is engaged" in asked.messages[1]["content"]


def test_a_centurion_caught_on_the_march_is_asked_at_once():
    session = _session(Scripted())
    staff, post = session.staff, session.staff.posts[2]
    going = Decision("move", "25_m_left_of_enemy_sixth", "", memory="Help Servius")
    post.decision, post.in_contact = going, True
    enemy = staff.enemy_ids["second"]
    session.advance()
    assert not post.thoughts
    staff._blows[enemy, post.unit_id] = staff.now
    staff._notice_events()
    assert [t.trigger for t in post.thoughts] == [Trigger.CAUGHT]
    words = post.thoughts[0].request.messages[1]["content"]
    assert "caught in a fight on your way: enemy_second, 16 men, against your 16" in words
    assert "Help Servius" in words  # his note of what he set out to do
    post.thoughts.clear()
    staff._notice_events()
    assert not post.thoughts  # once is enough
