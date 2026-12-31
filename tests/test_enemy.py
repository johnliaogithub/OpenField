"""The enemy General's plans: does each do what it says?"""

import json
from concurrent.futures import Future

import numpy as np
import pytest
from openfield.command.backends import Answer, KeywordBackend
from openfield.command.battlefield import distance
from openfield.command.enemy import (
    BAIT_CHASED_M,
    DUG_IN_S,
    LINES,
    PLANS,
    EnemySetup,
)
from openfield.command.officer import WINGS
from openfield.game import GameSession


class Patient(KeywordBackend):
    """Officers who hold until ordered, whatever comes near."""

    def submit(self, request):
        if request.order_text:
            return super().submit(request)
        future = Future()
        text = json.dumps({"action": "hold", "place": "here", "report": "Holding."})
        future.set_result(Answer(text, self.model))
        return future


def battle(plan, line="straight", soldiers=20):
    enemy = EnemySetup(plan, line, distance=170.0, start_s=5.0)
    return GameSession(
        Patient(), seed=1, soldiers_per_century=soldiers, wait_for_model=True, enemy=enemy
    )


def where(session):
    return {w: session.env.fighting_position(u) for w, u in session.staff.enemy_ids.items()}


def moved(session, start):
    return {w: distance(start[w], spot) for w, spot in where(session).items()}


def test_the_seed_decides_everything_and_every_plan_comes_up():
    assert EnemySetup.pick(7) == EnemySetup.pick(7)
    picked = [EnemySetup.pick(seed) for seed in range(200)]
    assert {p.plan for p in picked} == set(PLANS)
    assert {p.line for p in picked} == set(LINES)
    # Choosing the plan yourself changes nothing else about the battle.
    assert EnemySetup.pick(7, "bait").distance == EnemySetup.pick(7).distance


def test_starting_lines_leave_room_and_keep_left_on_the_left():
    for seed in range(200):
        for plan in PLANS:
            spots = EnemySetup.pick(seed, plan).spots()
            ys = [y for _x, y in spots]
            assert ys == sorted(ys, reverse=True)
            assert all(x > 95 for x, _y in spots)
            assert distance(spots[0], spots[1]) > 40 and distance(spots[1], spots[2]) > 40


@pytest.mark.parametrize("plan", PLANS)
def test_he_starts_where_the_setup_says_and_waits_there(plan):
    session = battle(plan)
    session._enemy.setup = EnemySetup(plan, "straight", distance=170.0, start_s=1e9)
    start = where(session)
    for wing, spot in zip(WINGS, session.enemy_setup.spots(), strict=True):
        assert distance(start[wing], spot) < 10
    for _ in range(40):
        session.advance()
    assert max(moved(session, start).values()) < 6


def test_digging_in_ends_when_you_never_come():
    session = battle("dig_in")
    start = where(session)
    while session.staff.now < DUG_IN_S - 5:
        session.advance()
    assert max(moved(session, start).values()) < 6
    for _ in range(40):
        session.advance()
    assert min(moved(session, start).values()) > 15


def test_pincers_leave_the_centre_alone_at_first():
    session = battle("pincers")
    start = where(session)
    for _ in range(80):
        session.advance()
    gone = moved(session, start)
    assert gone["centre"] < 6 and min(gone["left"], gone["right"]) > 40
    ys = {w: y for w, (_x, y) in where(session).items()}
    assert ys["left"] > 55 and ys["right"] < -55  # outside the player's ends, at +-50


def test_the_heavy_wing_holds_its_third_back():
    session = battle("heavy_wing")
    start = where(session)
    for _ in range(80):
        session.advance()
    gone = moved(session, start)
    assert gone["right"] < 6 and min(gone["left"], gone["centre"]) > 40


def test_the_bait_comes_out_and_goes_back():
    session = battle("bait")
    start = where(session)
    furthest = 0.0
    back = False
    for _ in range(200):
        session.advance()
        gone = moved(session, start)
        furthest = max(furthest, gone["centre"])
        assert max(gone["left"], gone["right"]) < 12  # the jaws only turn to watch
        if furthest > 70 and gone["centre"] < 15:
            back = True
            break
    assert back


def test_following_the_bait_springs_the_trap():
    session = battle("bait")
    session.staff.send_order("Titus, take the hill")  # 65 m from their line
    start = where(session)
    near = False
    for _ in range(200):
        session.advance()
        titus = np.array(session.env.fighting_position(session.staff.own_ids["centre"]))
        near = near or titus[0] > start["centre"][0] - BAIT_CHASED_M + 5
        if near and min(moved(session, start)[w] for w in ("left", "right")) > 15:
            return
    pytest.fail("the wings never closed in")


def test_the_reserve_is_sent_once_the_fight_is_on():
    session = battle("reserve", soldiers=40)
    start = where(session)
    while session._enemy._first_blood is None:
        session.advance()
    assert moved(session, start)["centre"] < 6
    for _ in range(80):
        session.advance()
    assert moved(session, start)["centre"] > 25
