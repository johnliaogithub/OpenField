"""A Centurion serving under an officer: carries out his Cohort's order, fights
whatever gets close, and helps the Cohort's other Century ("sister" below) when
she's in a fight and he isn't. Unlike CenturionPolicy it never decides whether to
obey -- in the command game, judgment and disobedience belong to the officer
above it, who can explain himself."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from openfield import _openfield_core as core
from openfield.policies.heuristic.century_fsm import _facing_toward

FIGHT_M = 20.0  # any enemy this close is fought, unless retreating
CHASE_M = 60.0  # under an attack order, go for the nearest Century within this
CALM_M = 30.0  # a Century at its post relaxes once no enemy is this close
LEASH_M = 35.0  # when moving, don't be drawn further than this from the destination
SISTER_FIGHTS_M = 14.0  # Centuries whose middles are this close are fighting
SUPPORT_M = 35.0  # a Century at its post leaves it for an enemy of hers this near
ROUND_M = 20.0  # how wide to pass an enemy's side before turning in on it
TURN_IN_RAD = math.radians(65)  # this near straight out from his side, turn in
AT_POST_M = 15.0  # this close to where it was sent, a Century stands its ground
FRONT_RAD = math.pi / 3  # at its post, turn only for enemies further round than this
ATTACK = np.full(1, 0.6, dtype=np.float32)
STAND_FAST = np.zeros(1, dtype=np.float32)  # aggression: nobody leaves the ranks


class LineCenturionPolicy:
    def __init__(self, stands_fast: bool = True) -> None:
        self.stands_fast = stands_fast  # False: rushes whoever comes near his post
        self._turned: dict[str, float] = {}  # who has turned at his post, and which way
        self._round: dict[str, float] = {}  # who is going round, and by which side (+-1)

    def reset(self) -> None:
        self._turned.clear()
        self._round.clear()

    def act(self, agent: str, observation: dict[str, Any]) -> dict[str, Any]:
        me, order = observation["self_unit"], observation["received_order"]
        order_type = core.OrderType(order["order_type"])
        enemies = _standing(observation["enemy_units"], observation["enemy_mask"])
        sisters = _standing(observation["friendly_units"], observation["friendly_mask"])
        enemy, enemy_distance = _nearest(enemies, me["position"])

        post, facing = order["target_position"], float(order["target_facing"][0])
        aggression = order["aggression"]
        help_her = self._help_sister(agent, order_type, me["position"], post, enemies, sisters)
        if help_her is not None:
            self._turned.pop(agent, None)
            return _action(*help_her, ATTACK)
        self._round.pop(agent, None)

        if (
            self.stands_fast
            and order_type == core.OrderType.MoveTo
            and enemy is not None
            and enemy_distance <= (CALM_M if agent in self._turned else FIGHT_M)
            and np.linalg.norm(me["position"] - post) <= AT_POST_M
        ):
            # Holding: fight from the ranks. Once turned, stay so until it's calm.
            facing = self._turned.get(agent, facing)
            toward = _facing_toward(me, enemy)
            if abs(math.remainder(toward - facing, math.tau)) > FRONT_RAD:
                facing = toward
            self._turned[agent] = facing
            return _action(core.OrderType.Engage, post, facing, STAND_FAST)

        self._turned.pop(agent, None)

        # Running down the beaten: only stop for someone who stands in the way.
        pursuing = order_type == core.OrderType.Engage and aggression[0] >= core.PURSUE_AGGRESSION
        reach = CHASE_M if order_type == core.OrderType.Engage and not pursuing else FIGHT_M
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
            how = ATTACK if pursuing else aggression
            return _action(core.OrderType.Engage, enemy, _facing_toward(me, enemy), how)
        return _action(order_type, post, facing, aggression)

    def _help_sister(
        self,
        agent: str,
        order_type: core.OrderType,
        me: np.ndarray,
        post: np.ndarray,
        enemies: list[np.ndarray],
        sisters: list[np.ndarray],
    ) -> tuple[core.OrderType, np.ndarray, float] | None:
        """Holding with nobody in front of him while she fights: swing into her
        enemy's side. None if there's nothing of the kind and he should carry on
        as ordered. Under an attack order he already goes for the nearest enemy,
        and measured worse when he took the long way round instead."""
        if order_type != core.OrderType.MoveTo or not enemies or not sisters:
            return None
        going = agent in self._round
        if not going and np.linalg.norm(me - post) > AT_POST_M:
            return None  # still on the march

        def hers(enemy: np.ndarray) -> bool:
            _sister, gap = _nearest(sisters, enemy)
            # Already going round? Then don't turn back for being the closer one.
            return gap <= SISTER_FIGHTS_M and (going or gap < np.linalg.norm(enemy - me))

        shared = [e for e in enemies if hers(e)]
        free = [e for e in enemies if not hers(e)]
        _other, free_distance = _nearest(free, me)
        if free_distance <= CALM_M:
            return None  # he has an enemy of his own to watch
        shared = [e for e in shared if np.linalg.norm(e - post) <= SUPPORT_M]
        enemy, distance = _nearest(shared, me)
        if enemy is None or free_distance <= distance:
            return None

        sister, _gap = _nearest(sisters, enemy)
        ahead = (enemy - sister) / max(1e-3, float(np.linalg.norm(enemy - sister)))
        left = np.array([-ahead[1], ahead[0]])
        if not going:
            self._round[agent] = 1.0 if (me - sister) @ left >= 0 else -1.0
        out = left * self._round[agent]
        facing = math.atan2(-out[1], -out[0])
        straight_out = float((me - enemy) @ out) / max(1e-3, distance)
        if straight_out >= math.cos(TURN_IN_RAD):
            return core.OrderType.Engage, enemy, facing
        return core.OrderType.MoveTo, enemy + out * ROUND_M, facing


def _action(
    order_type: core.OrderType, target: np.ndarray, facing: float, aggression: np.ndarray
) -> dict[str, Any]:
    return {
        "order_type": int(order_type),
        "target_position": np.asarray(target, dtype=np.float32),
        "target_facing": np.array([facing], dtype=np.float32),
        "formation_type": int(core.FormationType.Line),
        "engage_target": 0,
        "aggression": aggression,
    }


def _standing(rows: np.ndarray, mask: np.ndarray) -> list[np.ndarray]:
    """Where the Centuries still in the fight are. Skips those wiped out or
    broken: a destroyed unit keeps its last position, and guarding the bodies
    isn't a plan."""
    broken = int(core.UnitState.Broken)
    return [
        row[:2]
        for row, visible in zip(rows, mask, strict=True)
        if visible and row[2] > 0.0 and int(row[4]) != broken
    ]


def _nearest(spots: list[np.ndarray], position: np.ndarray) -> tuple[np.ndarray | None, float]:
    if not spots:
        return None, float("inf")
    nearest = min(spots, key=lambda spot: float(np.linalg.norm(spot - position)))
    return nearest, float(np.linalg.norm(nearest - position))
