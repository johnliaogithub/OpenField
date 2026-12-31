"""The General on the field: where riders find him, and what he may know."""

from __future__ import annotations

import base64

import numpy as np
from openfield.command.backends import KeywordBackend
from openfield.command.battlefield import distance
from openfield.command.enemy import EnemySetup
from openfield.command.staff import RIDER_SPEED
from openfield.game import ENEMY, PLAYER, GameSession
from openfield.rendering.live_server import MARGIN_M, RALLYING, UNSEEN, LiveServer


def _session(planning: bool = False) -> GameSession:
    return GameSession(
        KeywordBackend(),
        seed=3,
        soldiers_per_century=16,
        enemy=EnemySetup("gang_up", "straight"),
        planning=planning,
        wait_for_model=True,
    )


def _server(session: GameSession) -> LiveServer:
    server = LiveServer(session, first_person=True)
    server.close()  # only its messages are needed
    return server


def _soldiers(step: dict) -> np.ndarray:
    return np.frombuffer(base64.b64decode(step["soldiers"]), "<f4").reshape(-1, 4)


def _seconds_until_reply(session: GameSession, limit: int = 200) -> float:
    asked = session.staff.now
    while not any(line.speaker != "You" for line in session.staff.log):
        assert session.staff.now - asked < limit
        session.advance()
    return session.staff.now - asked


def test_orders_and_answers_are_quicker_when_the_general_is_near():
    far, near = _session(), _session()
    x, y = near.staff.locate("left_wing")
    near.staff.ride_to(x, y)
    for session in (far, near):
        session.staff.send_order("Marcus, hold here")
    assert _seconds_until_reply(near) < _seconds_until_reply(far) / 2


def test_a_report_finds_the_general_where_he_has_ridden():
    session = _session()
    staff = session.staff
    staff.send_order("Marcus, hold here")
    while not any(not r.outbound for r in staff.riders):
        session.advance()
    rider = next(r for r in staff.riders if not r.outbound)
    left_from = rider.position
    staff.ride_to(-150.0, -200.0)
    while rider in staff.riders:
        assert staff.now < 200
        session.advance()
    ride = distance(left_from, staff.general) / RIDER_SPEED
    assert abs(staff.now - rider.left_at - ride) < 3


def test_the_general_stays_on_the_field():
    session = _session()
    session.staff.ride_to(9999.0, -9999.0)
    _least_x, most_x, least_y, _most_y = session.battlefield.bounds
    assert session.staff.general == (most_x, least_y)


def test_he_is_sent_only_the_men_in_sight():
    session = _session()
    server = _server(session)
    table = session.env.soldier_table
    truth = np.hypot(table[:, 0] + 60.0, table[:, 1]) <= session.battlefield.sight + MARGIN_M
    step = server.step_message()
    soldiers = _soldiers(step)
    assert ((soldiers[:, 2] != UNSEEN) == truth).all()
    assert not soldiers[~truth][:, [0, 1, 3]].any()
    assert step["enemies"] == [] and step["fighting"][1] is None
    assert not truth[server._sides == ENEMY].any()

    session.staff.ride_to(*session.staff.locate("enemy_centre"))
    soldiers = _soldiers(server.step_message())
    assert (soldiers[server._sides == ENEMY][:, 2] != UNSEEN).any()


def test_a_wing_out_of_sight_is_known_only_by_its_last_report():
    session = _session()
    staff, server = session.staff, _server(session)
    staff.send_order("Everyone attack the enemy")
    staff.ride_to(-150.0, -230.0)
    marcus = staff.posts[0]
    for _ in range(100):
        session.advance()
        post = server.step_message()["posts"][0]
        assert not post["seen"]
    true_x, _y = session.env.fighting_position(marcus.unit_id)
    assert post["reported_at"] < staff.now
    assert post["x"] < true_x - 10  # he has marched on since

    staff.ride_to(*session.env.fighting_position(marcus.unit_id))
    post = server.step_message()["posts"][0]
    assert post["seen"] and post["reported_at"] == staff.now and abs(post["x"] - true_x) < 0.01


def test_planning_stops_time_but_officers_answer():
    session = _session(planning=True)
    server = _server(session)
    server.handle({"order": "Everyone attack the enemy"})
    before = session.env.soldier_table.copy()
    session.advance()
    step = server.step_message()
    assert step["planning"] and step["time"] == 0
    assert {line["speaker"] for line in step["log"]} == {"You", "Marcus", "Titus", "Gaius"}
    assert (session.env.soldier_table == before).all()
    own = server._sides == PLAYER
    seen = _soldiers(step)[:, 2] != UNSEEN
    assert seen[own].all() and not seen[~own].any()

    server.handle({"begin": True})
    session.advance()
    step = server.step_message()
    assert not step["planning"] and step["time"] == 1
    assert [p.decision.action for p in session.staff.posts] == ["attack"] * 3


def test_the_mist_lifts_when_the_battle_is_over():
    session = _session()
    server = _server(session)
    session.result = "victory"
    step = server.step_message()
    assert (_soldiers(step)[:, 2] != UNSEEN).all()
    assert len(step["enemies"]) == 3 and None not in step["fighting"]


def test_the_window_is_told_who_is_getting_his_breath_back():
    session = _session()
    server = _server(session)
    table = session.env.soldier_table.copy()
    table[0, 7] = 1.0
    session.env.soldier_table = table
    states = _soldiers(server.step_message())[:, 2]
    assert states[0] == RALLYING and (states[1:] != RALLYING).all()
