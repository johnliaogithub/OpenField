"""One AI for each of the player's six Centuries, in place of three officers."""

from __future__ import annotations

import numpy as np
import pytest
from openfield.command.backends import KeywordBackend
from openfield.command.battlefield import distance
from openfield.command.enemy import PLANS, EnemySetup
from openfield.command.officer import CENTURIES, CENTURIONS, ROSTER, Decision
from openfield.command.staff import addressed_wings
from openfield.game import PLAYER, GameSession


def _session(officers=CENTURIONS, plan="gang_up", **kwargs) -> GameSession:
    return GameSession(
        KeywordBackend(),
        seed=2,
        soldiers_per_century=16,
        officers=officers,
        enemy=EnemySetup(plan, "straight"),
        wait_for_model=True,
        **kwargs,
    )


def test_it_is_the_same_battle_as_with_three_officers():
    def men(session):
        table = session.env.soldier_table
        return np.array(sorted(map(tuple, table[:, :2].round(3))))

    assert men(_session()) == pytest.approx(men(_session(ROSTER)), abs=0.01)


def test_each_century_goes_its_own_way():
    session = _session(plan="dig_in")
    staff = session.staff
    assert [p.officer.wing for p in staff.posts] == list(CENTURIES)
    ys = [session.env.fighting_position(p.unit_id)[1] for p in staff.posts]
    assert ys == sorted(ys, reverse=True)
    went = {0: "riverbank", 3: "camp", 5: "farm"}
    staff._notice_events = lambda: None  # nobody changes his mind on the way
    for i, place in went.items():
        staff.posts[i].decision = Decision("move", place, "")
    for _ in range(110):
        session.advance()
    for i, place in went.items():
        here = session.env.fighting_position(staff.posts[i].unit_id)
        assert distance(here, staff.locate(place)) < 10


def test_orders_reach_the_right_centurions():
    def sent(text):
        return addressed_wings(text, CENTURIONS)

    assert sent("Pullo, attack") == ["second"]
    assert sent("Fifth century, go round them") == ["fifth"]
    assert sent("Left hold, right attack") == ["first", "second", "fifth", "sixth"]
    assert sent("First attack, then hold") == list(CENTURIES)  # "first" isn't a name here
    assert sent("Quintus, support Vorenus") == ["fourth"]


def test_he_is_told_who_he_is_and_sees_who_is_before_him():
    session = _session()
    session.staff.send_order("Pullo, attack")
    request = session.staff.posts[1].thoughts[0].request
    system, now = (m["content"] for m in request.messages)
    assert "You are Pullo, a Roman centurion. You command the second century." in system
    assert " wing" not in system and "_wing" not in system
    assert "enemy_second: 16 men" in now and "enemy_sixth" not in now  # too far to matter


@pytest.mark.parametrize("plan", PLANS)
def test_a_whole_battle_against_every_plan(plan):
    session = _session(plan=plan)
    session.staff.send_order("Everyone attack the enemy")
    for _ in range(900):
        session.advance()
    assert session.result is not None
    assert session.fighting(PLAYER) >= 0


def test_an_idle_century_can_see_the_others_to_help_them():
    """Each is a Cohort of its own here, so its neighbours have to be looked for wider."""
    session = _session()
    seen = [
        session._observations[agent]["friendly_mask"].sum()
        for agent, _policy in session._centurions
        if agent.startswith("century_0")
    ]
    assert seen == [5] * 6
