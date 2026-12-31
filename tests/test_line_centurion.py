"""Centuries told to hold: when one helps the other, and when it stays put."""

import math

import numpy as np
from openfield import _openfield_core as core
from openfield.policies.heuristic.line_centurion import LineCenturionPolicy

POST = (0.0, 20.0)
SISTER = (0.0, 0.0)
HER_ENEMY = (10.0, 0.0)  # fighting her, 22 m from the Century at POST


def decide(policy, me, enemies, order=core.OrderType.MoveTo, sister=SISTER):
    def units(spots):
        rows = [[x, y, 80.0, 0.0, float(core.UnitState.Idle)] for x, y in spots]
        return np.array(rows, dtype=np.float32).reshape(-1, 5), np.ones(len(rows), dtype=np.int8)

    enemy_units, enemy_mask = units(enemies)
    friendly_units, friendly_mask = units([sister])
    action = policy.act(
        "century",
        {
            "self_unit": {"position": np.array(me, dtype=np.float32)},
            "received_order": {
                "order_type": int(order),
                "target_position": np.array(POST, dtype=np.float32),
                "target_facing": np.zeros(1, dtype=np.float32),
                "aggression": np.full(1, 0.6, dtype=np.float32),
            },
            "enemy_units": enemy_units,
            "enemy_mask": enemy_mask,
            "friendly_units": friendly_units,
            "friendly_mask": friendly_mask,
        },
    )
    return core.OrderType(action["order_type"]), action["target_position"], action


def test_an_idle_century_swings_into_the_side_of_his_sisters_enemy():
    kind, spot, action = decide(LineCenturionPolicy(), POST, [HER_ENEMY])
    assert kind == core.OrderType.Engage
    np.testing.assert_allclose(spot, HER_ENEMY)
    # Facing across the enemy's line (-y), not head on beside her (+x).
    assert abs(math.remainder(action["target_facing"][0] + math.pi / 2, math.tau)) < 0.01


def test_he_stays_when_he_has_an_enemy_of_his_own_to_watch():
    kind, spot, _ = decide(LineCenturionPolicy(), POST, [HER_ENEMY, (25.0, 30.0)])
    assert kind == core.OrderType.MoveTo
    np.testing.assert_allclose(spot, POST)


def test_he_stays_when_her_fight_is_too_far_from_his_post():
    kind, spot, _ = decide(LineCenturionPolicy(), POST, [(10.0, -30.0)], sister=(0.0, -30.0))
    assert kind == core.OrderType.MoveTo
    np.testing.assert_allclose(spot, POST)


def test_he_goes_back_to_his_post_when_her_enemy_is_beaten():
    policy = LineCenturionPolicy()
    decide(policy, POST, [HER_ENEMY])
    kind, spot, _ = decide(policy, (8.0, 3.0), [])
    assert kind == core.OrderType.MoveTo
    np.testing.assert_allclose(spot, POST)
    # Out of place, he gets back in line before helping again.
    assert decide(policy, (12.0, 32.0), [HER_ENEMY])[0] == core.OrderType.MoveTo
