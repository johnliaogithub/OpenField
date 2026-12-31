"""Officers doing things in steps: an action, one alarm, and a note to himself."""

import json
from concurrent.futures import Future

import numpy as np
import pytest
from openfield.command.backends import Answer, KeywordBackend
from openfield.command.battlefield import RIVER_FIELD
from openfield.command.enemy import EnemySetup, Move
from openfield.command.officer import (
    HERE,
    HOLD_HERE,
    NOTHING,
    ROSTER,
    WINGS,
    Decision,
    Force,
    Situation,
    Trigger,
    build_request,
    parse_decision,
    sensible,
)
from openfield.game import GameSession


class Scripted:
    """`answer(request)` returns (action, place, wake, memory), or None to hold."""

    model = "scripted"

    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def submit(self, request):
        self.asked.append(request)
        reply = self.answer(request) or ("hold", HERE, NOTHING, "")
        action, place, wake, memory = reply
        assert place in request.schema["properties"]["place"]["enum"]
        text = {"action": action, "place": place, "wake": wake, "memory": memory, "report": "Yes."}
        future = Future()
        future.set_result(Answer(json.dumps(text), self.model))
        return future

    def triggers(self, name):
        return [r.trigger for r in self.asked if r.officer.name == name]


def battle(backend, soldiers=20, enemy_waits=True):
    enemy = EnemySetup("gang_up", "straight", start_s=1e9 if enemy_waits else 25.0)
    session = GameSession(
        backend, seed=1, soldiers_per_century=soldiers, wait_for_model=True, enemy=enemy
    )
    return session


def run(session, seconds, until=lambda: False):
    for _ in range(seconds):
        if until():
            return
        session.advance()


def test_missing_alarm_or_note_never_loses_an_order():
    decision = parse_decision('{"action": "hold", "place": "here", "wake": "tuesday"}', [HERE])
    assert (decision.action, decision.wake, decision.memory) == ("hold", NOTHING, "")
    spot = "left_of_enemy_left"
    decision = parse_decision(json.dumps({"action": "attack", "place": spot}), [spot])
    assert decision.order == f"move {spot}"  # that's empty ground


@pytest.mark.parametrize(("name", "wing", "sign"), [("Marcus", "left", 1), ("Gaius", "right", -1)])
def test_a_flank_attack_in_two_steps(name, wing, sign):
    beside = f"{wing}_of_enemy_{wing}"  # the open end of their line

    def answer(request):
        if request.officer.name != name:
            return None
        if request.trigger is Trigger.AWAITED:
            return "attack", f"enemy_{wing}", NOTHING, ""
        return "move", beside, "arrived", "Going round, then attack."

    backend = Scripted(answer)
    session = battle(backend)
    staff, post = session.staff, session.staff.posts[WINGS.index(wing)]
    staff.send_order(f"{name}, take them in the side")
    run(session, 400, until=lambda: Trigger.AWAITED in backend.triggers(name))
    enemy = np.array(session.env.fighting_position(staff.enemy_ids[wing]))
    here = np.array(session.env.fighting_position(post.unit_id))
    assert sign * (here - enemy)[1] > 25  # out beyond his flank, level with him
    assert abs((here - enemy)[0]) < 26  # he turned to face them, which moves his middle
    prompt = backend.asked[-1].messages[-1]["content"]
    assert 'Your note to yourself: "Going round, then attack."' in prompt
    assert f"has happened: you have arrived at {beside}." in prompt
    run(session, 10)
    assert post.decision.order == f"attack enemy_{wing}"


def test_waiting_for_a_friend_to_engage():
    def answer(request):
        if request.officer.name == "Titus":
            return "attack", "enemy_centre", NOTHING, ""
        if request.officer.name == "Gaius" and request.trigger is Trigger.AWAITED:
            return "attack", "enemy_right", NOTHING, ""
        if request.officer.name == "Gaius":
            return "hold", HERE, "centre_wing_fighting", "Wait for Titus, then attack."
        return None

    backend = Scripted(answer)
    session = battle(backend)
    titus = session.staff.posts[1]
    session.staff.send_order("Everyone, attack once Titus has them busy")
    run(session, 60)
    assert Trigger.AWAITED not in backend.triggers("Gaius")
    run(session, 300, until=lambda: Trigger.AWAITED in backend.triggers("Gaius"))
    near = min(
        np.hypot(*np.subtract(session.env.fighting_position(titus.unit_id), enemy))
        for enemy in map(session.env.fighting_position, session.staff.enemy_ids.values())
    )
    assert near < 20
    last = next(r for r in backend.asked if r.trigger is Trigger.AWAITED)
    assert "Titus is now fighting." in last.messages[-1]["content"]
    # It has happened, so he can't ask to be woken for it again.
    assert "centre_wing_fighting" not in last.schema["properties"]["wake"]["enum"]


def test_timer_rings_once_and_alarms_cannot_ring_nonstop():
    backend = Scripted(
        lambda r: ("hold", HERE, "after_15_seconds" if r.trigger is Trigger.ORDER else NOTHING, "")
    )
    session = battle(backend, soldiers=10)
    session.staff.send_order("Gaius, wait")
    run(session, 60)
    assert backend.triggers("Gaius") == [Trigger.ORDER, Trigger.AWAITED]

    backend = Scripted(lambda r: ("move", "camp", "arrived", ""))  # and he's always already there
    session = battle(backend, soldiers=10)
    session.staff.send_order("Titus, to the camp")
    run(session, 300)
    assert 2 <= len(backend.triggers("Titus")) <= 10
    reports = [line for line in session.staff.log if line.speaker == "Titus"]
    assert len(reports) == 1  # nothing new to say


def test_an_order_on_its_way_is_never_lost():
    """He used to drop it if he had a thought of his own while the rider rode."""
    backend = Scripted(lambda r: ("retreat", "camp", NOTHING, "") if r.order_text else None)
    session = battle(backend, soldiers=10)
    staff, post = session.staff, session.staff.posts[2]
    staff.send_order("Gaius, fall back to camp")
    arrives = post.thoughts[0].due
    session.advance()
    staff._think(post, Trigger.CONTACT, "", staff.now + 3)  # answered before the order arrives
    staff._think(post, Trigger.LOSSES, "", arrives + 5)  # answered after it
    run(session, 40)
    assert post.decision.order == "retreat camp"


def test_officer_is_asked_again_when_his_target_is_destroyed():
    backend = Scripted(
        lambda r: (
            None if r.trigger is Trigger.TARGET_GONE else ("attack", "enemy_right", NOTHING, "")
        )
    )
    session = battle(backend, soldiers=10)
    staff = session.staff
    staff.send_order("Everyone, attack the enemy right")
    gone = lambda: any(Trigger.TARGET_GONE in backend.triggers(n) for n in ("Marcus", "Gaius"))  # noqa: E731
    run(session, 900, until=lambda: gone() or session.result is not None)
    assert gone()


def test_keyword_officers_go_round_a_friend():
    session = battle(KeywordBackend(), soldiers=10)
    staff = session.staff
    staff.send_order("Gaius, attack from the right side")
    run(session, 20)
    assert staff.posts[2].decision.order == "move right_of_enemy_right"
    run(session, 300, until=lambda: staff.posts[2].decision.action == "attack")
    assert staff.posts[2].decision.order == "attack enemy_right"


def test_a_wing_told_to_hold_keeps_its_ground_under_attack() -> None:
    session = battle(Scripted(lambda r: None), soldiers=80, enemy_waits=False)
    env = session.env
    unit = session.staff.posts[1].unit_id
    start = np.array(env.fighting_position(unit))
    attacked = 0
    for _ in range(330):
        session.advance()
        stats = env.unit_stats(unit)
        if stats.alive - stats.routing < 0.8 * stats.total:
            break
        attacked += session.staff.posts[1].in_contact
        assert np.linalg.norm(np.array(env.fighting_position(unit)) - start) < 6.0
    assert attacked > 10


def test_going_beside_an_enemy_who_gives_chase_is_not_a_race_off_the_map() -> None:
    session = battle(
        Scripted(lambda r: ("move", "left_of_enemy_left", NOTHING, "")), enemy_waits=False
    )
    session._enemy._decide = lambda wing: Move(target="left")
    session.staff.send_order("Marcus, go round their left")
    unit = session.staff.posts[0].unit_id
    fought = 0
    for _ in range(350):
        session.advance()
        stats = session.env.unit_stats(unit)
        if stats.alive == stats.routing:
            break  # beaten: the last survivors may run where they like
        fought += session.staff.posts[0].in_contact
        assert abs(session.env.fighting_position(unit)[1]) < 200
    assert fought > 60


def field_with(me, *enemies, men=80):
    """Titus at `me`, with his friends well behind him to either side."""
    own = Force("centre_wing", *me, men, 160, 0.5, 0.5)
    friends = (
        Force("left_wing", 0.0, 90.0, 160, 160, 1.0, 0.0, "Marcus"),
        Force("right_wing", 0.0, -90.0, 160, 160, 1.0, 0.0, "Gaius"),
    )
    foes = tuple(
        Force(f"enemy_{wing}", *spot, 160, 160, 1.0, 0.0)
        for wing, spot in zip(("centre", "left", "right"), enemies, strict=False)
    )
    return Situation(0.0, own, friends, foes)


HILL, CAMP = (105.0, 0.0), (-40.0, 0.0)  # battlefield.RIVER_FIELD


@pytest.mark.parametrize(
    ("me", "enemies", "chosen", "ordered", "expected"),
    [
        # The hill is behind the enemy: he falls back the other way.
        ((60, 0), [(82, 0)], ("retreat", "hill", HILL), "fall back", "retreat camp"),
        ((60, 0), [(82, 0)], ("retreat", "hill", HILL), "fall back to the hill", "retreat camp"),
        # The enemy got round behind: the hill is now the right way to run.
        ((60, 0), [(38, 0)], ("retreat", "hill", HILL), "fall back", "retreat hill"),
        ((60, 0), [(38, 0)], ("retreat", "camp", CAMP), "fall back", "retreat hill"),
        # An enemy at his shoulder isn't in the way.
        ((60, 0), [(62, 20)], ("retreat", "camp", CAMP), "fall back", "retreat camp"),
        # Toward a distant enemy, but the General asked for it by name.
        ((0, 0), [(220, 0)], ("retreat", "hill", HILL), "back to the hill", "retreat hill"),
        # Advancing through the enemy is an order he can be given, not an idea to have.
        ((60, 0), [(82, 0)], ("move", "hill", HILL), "take the hill", "move hill"),
        ((60, 0), [(82, 0)], ("move", "hill", HILL), "stay alive", "hold here"),
        # Ringed in.
        (
            (60, 0),
            [(82, 0), (48, 20), (48, -20)],
            ("retreat", "camp", CAMP),
            "fall back",
            "hold here",
        ),
    ],
)
def test_nobody_retreats_through_the_enemy(me, enemies, chosen, ordered, expected):
    action, place, spot = chosen
    decision = Decision(action, place, "")
    result = sensible(decision, RIVER_FIELD, field_with(me, *enemies), ordered, spot)
    assert result.order == expected


def test_an_officer_is_told_what_lies_past_the_enemy():
    now = field_with((60, 0), (82, 0))
    titus = next(o for o in ROSTER if o.wing == "centre")
    told = build_request(titus, ROSTER, Trigger.LOSSES, "", HOLD_HERE, RIVER_FIELD, now)
    text = told.messages[1]["content"]
    assert "hill: 45 m ahead, past enemy_centre" in text
    assert "ways back: camp" in text
