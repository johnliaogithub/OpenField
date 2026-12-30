"""A Centurion serving under an officer: carries out his Cohort's order and
fights whatever gets close. Unlike CenturionPolicy it never decides whether to
obey -- in the command game, judgment and disobedience belong to the officer
above it, who can explain himself."""

from __future__ import annotations

from typing import Any

import numpy as np

from openfield import _openfield_core as core
from openfield.policies.heuristic.century_fsm import _facing_toward

FIGHT_M = 20.0  # any enemy this close is fought, unless retreating
CHASE_M = 60.0  # under an attack order, go for the nearest Century within this
LEASH_M = 35.0  # when moving or holding, don't be drawn further than this from the post


class LineCenturionPolicy:
    def reset(self) -> None:
        pass

    def act(self, agent: str, observation: dict[str, Any]) -> dict[str, Any]:
        del agent
        me, order = observation["self_unit"], observation["received_order"]
        order_type = core.OrderType(order["order_type"])
        enemy, enemy_distance = _nearest_standing_enemy(observation, me["position"])

        reach = CHASE_M if order_type == core.OrderType.Engage else FIGHT_M
        fight = (
            enemy is not None
            and order_type != core.OrderType.Retreat
            and enemy_distance <= reach
            and not (
                order_type == core.OrderType.MoveTo
                and np.linalg.norm(enemy - order["target_position"]) > LEASH_M
                and np.linalg.norm(me["position"] - order["target_position"]) <= LEASH_M
                and enemy_distance > FIGHT_M / 2
            )
        )
        if fight:
            order_type, target = core.OrderType.Engage, enemy
            facing = _facing_toward(me, enemy)
        else:
            target, facing = order["target_position"], float(order["target_facing"][0])
        return {
            "order_type": int(order_type),
            "target_position": np.asarray(target, dtype=np.float32),
            "target_facing": np.array([facing], dtype=np.float32),
            "formation_type": int(core.FormationType.Line),
            "engage_target": 0,
            "aggression": order["aggression"],
        }


def _nearest_standing_enemy(
    observation: dict[str, Any], position: np.ndarray
) -> tuple[np.ndarray | None, float]:
    """Skips Centuries that are wiped out or broken: a destroyed unit keeps
    its last position, and guarding the bodies isn't a plan."""
    best, best_distance = None, float("inf")
    for row, visible in zip(observation["enemy_units"], observation["enemy_mask"], strict=True):
        _x, _y, strength, _morale, state = row
        if not visible or strength == 0.0 or int(state) == int(core.UnitState.Broken):
            continue
        separation = float(np.linalg.norm(row[:2] - position))
        if separation < best_distance:
            best, best_distance = row[:2], separation
    return best, best_distance
