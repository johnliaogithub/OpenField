"""Running down a beaten enemy: who is asked, who wants to, and what the men then do."""

from __future__ import annotations

import json

import numpy as np
import pytest
from openfield import _openfield_core as core
from openfield.command.backends import KeywordBackend
from openfield.command.battlefield import RIVER_FIELD
from openfield.command.enemy import EnemySetup
from openfield.command.officer import (
    HERE,
    Decision,
    Force,
    Situation,
    Trigger,
    allowed_places,
    parse_decision,
    sensible,
)
from openfield.env import _compute_unit_stats
from openfield.game import GameSession

ROUTING = int(core.SoldierState.Routing)


def _session() -> GameSession:
    return GameSession(
        KeywordBackend(),
        seed=1,
        soldiers_per_century=16,
        enemy=EnemySetup("gang_up", "straight", start_s=1e9),
        wait_for_model=True,
    )


def _break(session: GameSession, wing: str, at: tuple[float, float], share: float = 1.0) -> None:
    """Show the staff an enemy wing with this share of its men running, around `at`."""
    table = session.env.soldier_table.copy()
    theirs = session.env.units[session.staff.enemy_ids[wing]].children
    men = np.flatnonzero(np.isin(table[:, 5], theirs))
    men = men[: round(share * len(men))]
    table[men, 0], table[men, 1], table[men, 2] = at[0], at[1], ROUTING
    session.env.soldier_table = table
    session.env._unit_stats = _compute_unit_stats(table, session.env._parents)


def _situation(men: int, running: int) -> Situation:
    me = Force("right_wing", 0.0, 0.0, 160, 160, 1.0, 0.0)
    enemy = Force("enemy_right", 40.0, 0.0, men, 160, 0.2, 0.5, running=running)
    return Situation(0.0, me, (), (enemy,))


def test_only_the_bold_officer_gives_chase_by_himself():
    orders = {}
    for i in range(3):
        session = _session()
        staff, post = session.staff, session.staff.posts[i]
        x, y = session.env.fighting_position(post.unit_id)
        _break(session, post.officer.wing, (x + 30.0, y))
        wing = post.officer.wing
        happened = staff._newly_running(post)
        assert f"enemy_{wing}" in happened
        assert staff._newly_running(post) == ""  # asked once about each wing
        staff._think(post, Trigger.ENEMY_RUNS, "", staff.now, happened)
        staff._apply(post, post.thoughts.pop())
        orders[post.officer.name] = post.decision.order
    assert orders == {"Marcus": "hold here", "Titus": "hold here", "Gaius": "pursue enemy_right"}


def test_he_hears_of_the_nearest_enemy_running():
    session = _session()
    post = session.staff.posts[2]
    x, y = session.env.fighting_position(post.unit_id)
    _break(session, "left", (x + 60.0, y))
    _break(session, "right", (x + 20.0, y))
    assert "enemy_right" in session.staff._newly_running(post)


def test_a_few_men_running_or_far_away_is_no_reason_to_ask():
    session = _session()
    post = session.staff.posts[2]
    x, y = session.env.fighting_position(post.unit_id)
    _break(session, "right", (x + 30.0, y), share=0.2)
    assert session.staff._newly_running(post) == ""
    _break(session, "right", (x + 100.0, y))
    assert session.staff._newly_running(post) == ""


def test_the_chase_follows_the_running_men_and_ends_when_they_are_gone():
    session = _session()
    staff, post = session.staff, session.staff.posts[2]
    x, y = session.env.fighting_position(post.unit_id)
    _break(session, "right", (x + 50.0, y - 10.0))
    post.decision = Decision("pursue", "enemy_right", "")
    action = staff._to_action(post)
    assert action["order_type"] == int(core.OrderType.Engage)
    assert action["aggression"][0] >= core.PURSUE_AGGRESSION
    assert action["target_position"] == pytest.approx((x + 50.0, y - 10.0), abs=0.1)
    post.decided_at = -100.0
    assert not staff._target_gone(post)

    _break(session, "right", (9999.0, 0.0))  # off the field
    assert staff._target_gone(post)
    assert staff._to_action(post)["order_type"] == int(core.OrderType.MoveTo)  # he stops


def test_any_officer_gives_chase_when_ordered():
    session = _session()
    post = session.staff.posts[0]
    x, y = session.env.fighting_position(post.unit_id)
    _break(session, "left", (x + 30.0, y))
    session.staff._think(post, Trigger.ORDER, "Marcus, run them down", 0.0)
    session.staff._apply(post, post.thoughts.pop())
    assert post.decision.order == "pursue enemy_left"


def test_attacking_runners_is_a_chase_and_chasing_standing_men_an_attack():
    attack = Decision("attack", "enemy_right", "")
    pursue = Decision("pursue", "enemy_right", "")

    def check(decision, men, running):
        now = _situation(men, running)
        return sensible(decision, RIVER_FIELD, now, "", (40.0, 0.0)).action

    assert check(attack, 0, 30) == "pursue"
    assert check(attack, 50, 30) == "attack"
    assert check(pursue, 50, 30) == "pursue"
    assert check(pursue, 50, 0) == "attack"
    assert "enemy_right" in allowed_places(RIVER_FIELD, _situation(0, 30))
    assert "enemy_right" not in allowed_places(RIVER_FIELD, _situation(0, 0))


def test_nobody_can_pursue_a_place():
    for place, order in ((HERE, "hold here"), ("hill", "move hill")):
        assert (
            parse_decision(json.dumps({"action": "pursue", "place": place}), [place]).order == order
        )
    beside = "left_of_enemy_left"
    text = json.dumps({"action": "pursue", "place": beside})
    assert parse_decision(text, [beside]).order == "pursue enemy_left"
