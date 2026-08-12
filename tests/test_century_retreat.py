"""Regression test for a real bug: CenturionPolicy's retreat direction used
to be computed relative to the unit's own current facing, which retreat
itself flips to point away from the enemy -- so the *next* retreat call
computed the opposite of a retreat, and the unit zigzagged every step
instead of actually withdrawing. The fix computes the retreat direction from
the enemy's actual position instead, which doesn't change out from under
itself. See docs/architecture.md and openfield/policies/heuristic/century_fsm.py.
"""

from __future__ import annotations

import numpy as np
from openfield._openfield_core import OrderType
from openfield.policies.heuristic.century_fsm import CenturionPolicy


def _observation(self_position, self_facing, enemy_position) -> dict:
    return {
        "self_unit": {
            "position": np.array(self_position, dtype=np.float32),
            "facing": np.array([self_facing], dtype=np.float32),
            "strength_frac": np.array([0.1], dtype=np.float32),  # force the retreat override
            "avg_morale": np.array([0.1], dtype=np.float32),
        },
        "general_message": "",
        "received_order": {
            "order_type": 0,
            "target_position": np.zeros(2, dtype=np.float32),
            "target_facing": np.zeros(1, dtype=np.float32),
            "formation_type": 0,
            "aggression": np.array([0.5], dtype=np.float32),
        },
        "enemy_mask": np.array([1] + [0] * 7, dtype=np.int8),
        "enemy_units": np.array(
            [[enemy_position[0], enemy_position[1], 1.0, 1.0, 0.0]] + [[0.0] * 5] * 7,
            dtype=np.float32,
        ),
    }


def test_retreat_direction_stays_consistent_across_repeated_calls() -> None:
    """The historical bug: calling act() twice in a row (as consecutive RL
    steps would) with the unit's facing updated to match the first retreat's
    target_facing (exactly what env.py's engine does between steps) used to
    flip the second retreat's direction by ~180 degrees. It shouldn't.
    """
    policy = CenturionPolicy(seed=1)
    enemy_position = (100.0, 0.0)

    first_obs = _observation(
        self_position=(0.0, 0.0), self_facing=0.0, enemy_position=enemy_position
    )
    first_action = policy.act("century_0_0", first_obs)
    assert first_action["order_type"] == int(OrderType.Retreat)
    first_direction = first_action["target_position"] - first_obs["self_unit"]["position"]

    # Simulate what the engine does between RL steps: the unit's facing is
    # now whatever the first retreat order's target_facing was.
    second_obs = _observation(
        self_position=(-5.0, 0.0),  # it moved a bit toward the first retreat target
        self_facing=float(first_action["target_facing"][0]),
        enemy_position=enemy_position,
    )
    second_action = policy.act("century_0_0", second_obs)
    assert second_action["order_type"] == int(OrderType.Retreat)
    second_direction = second_action["target_position"] - second_obs["self_unit"]["position"]

    # Both retreats should point the same general way (away from the enemy,
    # roughly -x here) -- not flipped ~180 degrees from each other.
    cosine_similarity = float(np.dot(first_direction, second_direction)) / (
        float(np.linalg.norm(first_direction)) * float(np.linalg.norm(second_direction))
    )
    assert cosine_similarity > 0.9

    # And concretely: retreating from an enemy at +x should move -x, both times.
    assert first_direction[0] < 0
    assert second_direction[0] < 0
