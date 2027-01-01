"""The chain of command: riders, officers' answers, and what Cohorts then do."""

from __future__ import annotations

import json
from concurrent.futures import Future

import pytest
from openfield.command.backends import Answer, KeywordBackend
from openfield.command.enemy import EnemySetup
from openfield.command.officer import ROSTER, Trigger, parse_decision
from openfield.command.staff import addressed_wings
from openfield.game import PLAYER, GameSession


class HeldBackend:
    """Answers only when told to, standing in for a slow model."""

    model = "held"

    def __init__(self) -> None:
        self.requests = []
        self.futures: list[Future[Answer]] = []

    def submit(self, request) -> Future[Answer]:
        self.requests.append(request)
        self.futures.append(Future())
        return self.futures[-1]

    def answer(self, index: int, action: str, place: str, report: str = "Yes.") -> None:
        text = json.dumps({"action": action, "place": place, "report": report})
        self.futures[index].set_result(Answer(text, self.model))


def _session(backend, **kwargs) -> GameSession:
    enemy = EnemySetup("gang_up", "straight")
    return GameSession(backend, seed=3, soldiers_per_century=16, enemy=enemy, **kwargs)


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
        ("Gaius, move to Titus", ["right"]),
        ("Marcus, regroup with the centre", ["left"]),
        ("Move to the hill, Titus", ["centre"]),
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


class FixedBackend:
    """Each wing always gives the same answer."""

    model = "fixed"

    def __init__(self, **answers: tuple[str, str]) -> None:
        self.answers = answers

    def submit(self, request) -> Future[Answer]:
        action, place = self.answers.get(request.officer.wing, ("hold", "here"))
        future: Future[Answer] = Future()
        text = json.dumps({"action": action, "place": place, "report": "Yes."})
        future.set_result(Answer(text, self.model))
        return future


def _positions(answers: dict, seconds: int) -> dict[str, tuple[float, float]]:
    session = _session(FixedBackend(**answers), wait_for_model=True)
    session._enemy.orders = lambda: {}  # nobody to interrupt the march
    session.staff.send_order("Everyone, as planned")
    _run(session, seconds)
    return {w: session.env.fighting_position(u) for w, u in session.staff.own_ids.items()}


def test_joining_a_friend_means_standing_beside_him() -> None:
    at = _positions({"right": ("move", "left_wing")}, 180)
    # They start 100 m apart, with Titus standing in between.
    assert 25 < abs(at["left"][1] - at["right"][1]) < 50
    assert abs(at["left"][0] - at["right"][0]) < 12


def test_following_a_friend_who_is_moving() -> None:
    at = _positions({"right": ("move", "centre_wing"), "centre": ("move", "hill")}, 200)
    assert at["centre"][0] > 80
    assert abs(at["centre"][0] - at["right"][0]) < 25


def test_two_wings_joining_each_other_do_not_wander_off() -> None:
    at = _positions({"right": ("move", "centre_wing"), "centre": ("move", "right_wing")}, 160)
    assert abs(at["centre"][0]) < 15 and abs(at["right"][0]) < 15
    assert 20 < at["centre"][1] - at["right"][1] < 50


def _gaps(at: dict[str, tuple[float, float]]) -> list[float]:
    ys = sorted(y for _x, y in at.values())
    return [b - a for a, b in zip(ys, ys[1:], strict=False)]


@pytest.mark.parametrize("place", ["hill", "farm", "camp"])
def test_wings_sent_to_one_place_line_up_in_order(place: str) -> None:
    at = _positions({w: ("move", place) for w in ("left", "centre", "right")}, 220)
    assert all(gap > 25 for gap in _gaps(at))
    assert at["left"][1] > at["centre"][1] > at["right"][1]


def test_both_flanks_joining_the_centre_leave_room() -> None:
    at = _positions({"left": ("move", "right_wing"), "centre": ("move", "right_wing")}, 220)
    assert all(gap > 25 for gap in _gaps(at))


def test_whoever_holds_a_place_first_keeps_it() -> None:
    backend = FixedBackend(centre=("move", "hill"))
    session = _session(backend, wait_for_model=True)
    session._enemy.orders = lambda: {}
    session.staff.send_order("Titus, take the hill")
    _run(session, 170)
    before = session.env.fighting_position(_post(session, "centre").unit_id)
    backend.answers = {"centre": ("hold", "here"), "right": ("move", "hill")}
    session.staff.send_order("Titus, hold there. Gaius, join him on the hill")
    _run(session, 170)
    after = session.env.fighting_position(_post(session, "centre").unit_id)
    gaius = session.env.fighting_position(_post(session, "right").unit_id)
    assert abs(after[1] - before[1]) < 5 and abs(after[0] - before[0]) < 5
    assert 25 < after[1] - gaius[1] < 50


def test_last_wing_standing_can_still_be_told_to_join_a_dead_one(monkeypatch) -> None:
    session = _session(FixedBackend(right=("move", "left_wing")))
    dead = {session.staff.own_ids[w] for w in ("left", "centre")}
    real = session.env.unit_stats

    def stats(unit_id: int):
        found = real(unit_id)
        return found._replace(alive=0, routing=0) if unit_id in dead else found

    monkeypatch.setattr(session.env, "unit_stats", stats)
    session.staff.send_order("Gaius, join Marcus")
    _run(session, 30)
    assert _post(session, "right").decision.place == "left_wing"


def test_attacks_on_one_enemy_still_converge() -> None:
    session = _session(
        FixedBackend(left=("attack", "enemy_centre"), centre=("attack", "enemy_centre"))
    )
    session.staff.send_order("Everyone, as planned")
    _run(session, 25)
    assert _post(session, "left").slot == _post(session, "centre").slot == 0


def test_officers_are_told_which_ally_is_whose() -> None:
    backend = HeldBackend()
    _session(backend).staff.send_order("Gaius, take the farm")
    assert "centre_wing (Titus): 32 men" in backend.requests[0].messages[1]["content"]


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
    rows = [json.loads(line) for line in results[0][2].splitlines()]
    records = [r for r in rows if r["type"] == "decision"]
    assert {r["officer"] for r in records} == {"Marcus", "Titus", "Gaius"}
    assert sum(r["kills"] for r in records) > 0
    assert records[0]["messages"][0]["role"] == "system"
