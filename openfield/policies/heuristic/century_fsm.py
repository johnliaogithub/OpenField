"""Heuristic Centurion (Century) policy (the Roman side, in v1).

This is the "VLC" layer: it receives the General's raw language order
(`general_message`) plus a coarse auto-derived structured position
(`received_order`), and turns them into the precise, structured order the
engine actually executes -- standing behind the exact same Policy interface
a learned VLC will use later (see policies/base.py).

Behavior: parse the General's message for simple intent (advance/hold/
retreat); if advancing, march toward the nearest visible enemy Century until
within `engage_distance`, then switch to Engage. A local casualty/morale
ratio bad enough overrides everything with a retreat, regardless of orders --
command compliance is a policy decision the engine doesn't enforce, see
docs/architecture.md. `loyalty` is the odds of following the General's
message at all, independent of that survival override.

Pursuit is deliberately bounded (`max_pursuit_distance`): without a cap, a
Centurion chasing a fleeing enemy's ever-moving position never gives up,
which drags both sides in a straight line across the map indefinitely if
neither ever gets close enough to re-engage -- a real bug this had, not a
hypothetical one (see docs/architecture.md). Retreat also does not get a
formation speed boost over a pursuing Line for the same reason: a fleeing
unit that's systematically faster than everyone chasing it can never be
caught, which turns "retreat" into a permanent, un-loseable escape rather
than a real risk.
"""

from __future__ import annotations

import random
from typing import Any

import numpy as np

from openfield import _openfield_core as core


class CenturionPolicy:
    def __init__(
        self,
        loyalty: float = 0.85,
        retreat_strength_frac: float = 0.4,
        retreat_morale: float = 0.35,
        engage_distance: float = 20.0,
        max_pursuit_distance: float = 60.0,
        aggression: float = 0.6,
        seed: int | None = None,
    ) -> None:
        self.loyalty = loyalty
        self.retreat_strength_frac = retreat_strength_frac
        self.retreat_morale = retreat_morale
        self.engage_distance = engage_distance
        self.max_pursuit_distance = max_pursuit_distance
        self.aggression = aggression
        self._rng = random.Random(seed)

    def reset(self) -> None:
        pass

    def act(self, agent: str, observation: dict[str, Any]) -> dict[str, Any]:
        del agent
        self_unit = observation["self_unit"]
        strength = float(self_unit["strength_frac"][0])
        morale = float(self_unit["avg_morale"][0])

        if strength < self.retreat_strength_frac or morale < self.retreat_morale:
            # Bad enough to break off regardless of what the General said.
            return self._retreat_order(observation)

        if self._rng.random() >= self.loyalty:
            # Disobeys: holds its current ground rather than following orders.
            return self._order(core.OrderType.Hold, self_unit["position"], self_unit["facing"][0])

        message = observation["general_message"].lower()
        if "retreat" in message:
            return self._retreat_order(observation)
        if "hold" in message:
            return self._order(core.OrderType.Hold, self_unit["position"], self_unit["facing"][0])

        # Advance/engage intent (the default message, and the fallback for
        # anything we don't recognize): close on the nearest visible enemy,
        # engaging once within range.
        enemy_position, enemy_distance = _nearest_enemy(observation, self_unit)
        if enemy_position is not None and enemy_distance <= self.engage_distance:
            facing = _facing_toward(self_unit, enemy_position)
            return self._order(core.OrderType.Engage, enemy_position, facing)

        if enemy_position is not None and enemy_distance <= self.max_pursuit_distance:
            facing = _facing_toward(self_unit, enemy_position)
            return self._order(core.OrderType.MoveTo, enemy_position, facing)

        # No enemy close enough to be worth chasing (or none visible at all):
        # reform on the General's last coarse position instead of pursuing
        # indefinitely -- see the module docstring.
        directive = observation["received_order"]
        return self._order(
            core.OrderType.MoveTo,
            np.asarray(directive["target_position"]),
            float(directive["target_facing"][0]),
        )

    def _retreat_order(self, observation: dict[str, Any]) -> dict[str, Any]:
        self_unit = observation["self_unit"]
        position = np.asarray(self_unit["position"], dtype=np.float32)
        facing = float(self_unit["facing"][0])

        # Direction must come from the enemy's actual position, not this
        # unit's own facing: facing gets set to point away from the enemy as
        # soon as a retreat starts, so "away from where I'm currently facing"
        # would compute the *opposite* of a retreat on the very next call --
        # a self-referential flip that zigzagged every step. See
        # docs/architecture.md.
        enemy_position, _distance = _nearest_enemy(observation, self_unit)
        if enemy_position is not None:
            away_direction = _safe_normalize(
                position - enemy_position, fallback_angle=facing + np.pi
            )
        else:
            away_direction = _forward_vector(facing + np.pi)

        target = position + away_direction * 40.0
        target_facing = float(np.arctan2(away_direction[1], away_direction[0]))
        # Deliberately Line, not Column: Column is faster (see
        # formationSpeedMultiplier in docs/combat_formulas.md), and a
        # fleeing unit that outruns everyone chasing it can never be caught.
        return self._order(
            core.OrderType.Retreat, target, target_facing, formation_type=core.FormationType.Line
        )

    def _order(
        self,
        order_type: core.OrderType,
        target_position: Any,
        target_facing: float,
        formation_type: core.FormationType = core.FormationType.Line,
    ) -> dict[str, Any]:
        return {
            "order_type": int(order_type),
            "target_position": np.asarray(target_position, dtype=np.float32),
            "target_facing": np.array([target_facing], dtype=np.float32),
            "formation_type": int(formation_type),
            "engage_target": 0,
            "aggression": np.array([self.aggression], dtype=np.float32),
        }


def _nearest_enemy(
    observation: dict[str, Any], self_unit: dict[str, Any]
) -> tuple[np.ndarray | None, float]:
    enemy_mask = observation["enemy_mask"]
    if not enemy_mask.any():
        return None, float("inf")
    self_position = np.asarray(self_unit["position"], dtype=np.float32)
    enemy_units = observation["enemy_units"]
    visible_indices = [i for i in range(len(enemy_mask)) if enemy_mask[i]]
    positions = [enemy_units[i][:2] for i in visible_indices]
    distances = [float(np.linalg.norm(np.asarray(pos) - self_position)) for pos in positions]
    nearest = int(np.argmin(distances))
    return np.asarray(positions[nearest], dtype=np.float32), distances[nearest]


def _facing_toward(self_unit: dict[str, Any], target: np.ndarray) -> float:
    self_position = np.asarray(self_unit["position"], dtype=np.float32)
    direction = np.asarray(target, dtype=np.float32) - self_position
    if float(np.linalg.norm(direction)) < 1e-3:
        return float(self_unit["facing"][0])
    return float(np.arctan2(direction[1], direction[0]))


def _forward_vector(facing: float) -> np.ndarray:
    return np.array([np.cos(facing), np.sin(facing)], dtype=np.float32)


def _safe_normalize(vector: np.ndarray, fallback_angle: float) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm > 1e-3:
        return vector / norm
    return np.array([np.cos(fallback_angle), np.sin(fallback_angle)], dtype=np.float32)
