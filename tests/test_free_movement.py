"""A centurion can march to any spot, and sees little but what matters near him."""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest
from openfield.command.backends import KeywordBackend
from openfield.command.battlefield import RIVER_FIELD, distance, split_offset
from openfield.command.centurion import (
    narrowed,
    open_sides,
    parse,
    situation_prompt,
    spelled,
)
from openfield.command.enemy import EnemySetup
from openfield.command.officer import CENTURIONS, Decision, Force, Situation, Trigger
from openfield.game import GameSession

PLACES = ["here", "hill", "second_century", "enemy_second"]


def _answer(action, place="here", direction="none", metres=0, **more) -> str:
    return json.dumps(
        {"action": action, "place": place, "direction": direction, "distance": metres} | more
    )


@pytest.mark.parametrize(
    ("answer", "order"),
    [
        (("move", "enemy_second", "left", 25), "move 25_m_left_of_enemy_second"),
        (("move", "here", "ahead_right", 40), "move 40_m_ahead_right_of_here"),
        (("move", "hill"), "move hill"),
        (("move", "here", "ahead", 9999), "move 150_m_ahead_of_here"),
        (("move", "here"), "hold here"),
        (("attack", "enemy_second", "left", 25), "attack enemy_second"),
        (("attack", "hill"), "move hill"),
        (("hold", "hill", "left", 10), "hold here"),
        (("retreat", "here", "behind", 50), "retreat 50_m_behind_of_here"),
    ],
)
def test_answers_become_spots(answer, order):
    assert parse(_answer(*answer), PLACES).order == order


def test_an_unknown_place_is_refused():
    with pytest.raises(ValueError, match="not a legal order"):
        parse(_answer("move", "rome"), PLACES)


def test_spots_read_well():
    assert split_offset("25_m_behind_left_of_enemy_second") == (25, "behind_left", "enemy_second")
    assert spelled("move 25_m_behind_left_of_enemy_second") == (
        "move 25 m behind left of enemy_second"
    )
    assert spelled("move 40_m_ahead_of_(10,-3)") == "move 40 m ahead"
    assert spelled("attack enemy_second") == "attack enemy_second"


def _session() -> GameSession:
    session = GameSession(
        KeywordBackend(),
        seed=2,
        soldiers_per_century=16,
        officers=CENTURIONS,
        enemy=EnemySetup("dig_in", "straight"),
        wait_for_model=True,
    )
    session.staff._notice_events = lambda: None  # nobody changes his mind on the way
    return session


def test_he_marches_that_far_that_way_and_looks_where_he_chose():
    session = _session()
    staff, post = session.staff, session.staff.posts[0]
    x, y = session.env.fighting_position(post.unit_id)
    answer = parse(_answer("move", "here", "ahead_left", 30, face="left"), PLACES)
    post.decision = staff._fixed(post, answer)
    post.target_facing = staff._facing_at(post)
    for _ in range(60):
        session.advance()
    goal = (x + 30 * math.sqrt(0.5), y + 30 * math.sqrt(0.5))
    assert distance(session.env.fighting_position(post.unit_id), goal) < 6
    looks = staff._engaged(staff.strength(post.unit_id), post.unit_id).facing
    assert looks == pytest.approx(math.pi / 2, abs=0.3)


def _force(label, x, y, **more) -> Force:
    return Force(label, x, y, 80, 80, 1.0, 0.0, **more)


def test_he_sees_who_is_near_named_or_nearest():
    me = _force("first_century", 0, 0)
    friends = (
        _force("second_century", 0, -20, commander="Pullo"),
        _force("fifth_century", 0, -150, commander="Decimus"),
    )
    enemies = (_force("enemy_first", 180, 0), _force("enemy_sixth", 200, -150))
    now = Situation(0.0, me, friends, enemies)

    def seen(*named):
        view = narrowed(now, *named)
        return [f.label for f in (*view.friends, *view.enemies)]

    assert seen("Attack") == ["second_century", "enemy_first"]
    assert seen("Help Decimus against enemy_sixth") == [
        "second_century",
        "fifth_century",
        "enemy_first",
        "enemy_sixth",
    ]


def test_code_tells_him_which_sides_of_an_enemy_are_open():
    enemy = _force("enemy_second", 50, 0, facing=math.pi)  # looks at us
    friend, neighbour = _force("first_century", 38, 0), _force("enemy_third", 50, -17)
    assert open_sides(enemy, [friend, neighbour, enemy], 0.0) == [
        ("ahead", "his back"),
        ("left", "his flank"),
    ]
    dead = replace(neighbour, men=0)
    assert ("right", "his flank") in open_sides(enemy, [friend, dead], 0.0)


def test_a_man_held_in_a_fight_is_told_he_is_not_getting_there():
    me = _force("third_century", 0, 0, commander="Vorenus", foes=("enemy_second",))
    now = Situation(0.0, me, (), (_force("enemy_second", 11, 0, foes=("Vorenus",)),))
    going = Decision("move", "25_m_right_of_enemy_fifth", "")
    words = situation_prompt(Trigger.LOSSES, "", going, RIVER_FIELD, now, "")
    assert "enemy_second holds you in a fight" in words
    assert "fighting you" in words
