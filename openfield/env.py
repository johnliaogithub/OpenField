"""The agent-facing Gymnasium/PettingZoo-shaped API boundary.

Two different roles now, matching the two commanded echelons:
- General (Legion): emits a free-text language order. A fixed, deliberately
  dumb keyword bridge (`_translate_general_message`) turns it into a coarse
  structured order purely so the engine's geometric propagation has
  something numeric to spread Cohorts/Centuries with -- the real tactical
  decision happens at the Centurion level below.
- Centurion (Century): emits the existing precise, structured order, and
  sees the General's raw text directly in its own observation.

Every agent, on both sides, goes through this identical env.step() whether
its policy is heuristic (all of v1) or, later, learned -- that
interchangeability is the entire reason this file exists before any
training happens. See docs/architecture.md.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

import numpy as np
from pettingzoo import ParallelEnv

from openfield import _openfield_core as core
from openfield.scenario import ScenarioSpec, build_world
from openfield.spaces import (
    EVENT_WINDOW,
    MAX_CHILDREN,
    MAX_VISIBLE,
    general_action_space,
    unit_observation_space,
    unit_order_space,
)

TICKS_PER_STEP = 10
INTERNAL_DT = 0.2  # seconds; TICKS_PER_STEP * INTERNAL_DT = sim-seconds per RL step

# Reward is a stubbed-but-real signal (kills/damage), not yet the full
# formula from docs/architecture.md (order-progress and wipeout terms wait
# for real objectives). Only Centurions (Century) actually fight -- the
# General's reward is entirely the small share of its faction's Centurions'
# rewards below.
_KILL_REWARD = 5.0
_DAMAGE_REWARD_SCALE = 0.01
_CHILD_REWARD_WEIGHT = 0.1

_RETREAT_DISTANCE_M = 40.0


class OpenFieldParallelEnv(ParallelEnv):
    metadata = {"name": "openfield_v0", "is_parallelizable": True}

    def __init__(
        self,
        scenario: ScenarioSpec | None = None,
        ticks_per_step: int = TICKS_PER_STEP,
        dt: float = INTERNAL_DT,
        max_steps: int = 300,
    ) -> None:
        self.scenario = scenario or ScenarioSpec()
        self.ticks_per_step = ticks_per_step
        self.dt = dt
        self.max_steps = max_steps

        self.world, self.agent_to_unit = build_world(self.scenario)
        self.possible_agents = list(self.agent_to_unit.keys())
        self.agents = list(self.possible_agents)
        self._steps_elapsed = 0
        self._last_enemy_ids: dict[str, list[int]] = {}
        self._general_message_by_faction: dict[int, str] = {}
        # Every CombatEvent from the internal ticks of the most recent step(),
        # not just the last tick -- rewards need this same accumulation (see
        # step() below), and it's the only place a debug/render consumer
        # (LiveViewer's javelin animation) can see events from ticks that
        # aren't the final one, since World.events() only holds the current
        # tick's events.
        self.last_step_events: list[core.CombatEvent] = []

    def observation_space(self, agent: str):
        del agent
        return unit_observation_space()

    def action_space(self, agent: str):
        unit = self.world.unit(self.agent_to_unit[agent])
        if unit.echelon == core.Echelon.Legion:
            return general_action_space()
        return unit_order_space()

    def reset(self, seed: int | None = None, options: dict | None = None):
        del options
        scenario = (
            dataclasses.replace(self.scenario, seed=seed) if seed is not None else self.scenario
        )
        self.world, self.agent_to_unit = build_world(scenario)
        self.agents = list(self.possible_agents)
        self._steps_elapsed = 0
        self._last_enemy_ids = {}
        self._general_message_by_faction = {}
        self.last_step_events = []

        observations = {agent: self._build_observation(agent) for agent in self.agents}
        infos = {agent: {} for agent in self.agents}
        return observations, infos

    def step(self, actions: dict[str, Any]):
        step_inputs = [
            self._action_to_step_input(agent, action) for agent, action in actions.items()
        ]

        # The chosen action is applied once; it persists as each unit's
        # currentOrder for the remaining internal ticks (nothing resubmits
        # it), decoupling agent decision frequency from combat/movement
        # resolution frequency -- see docs/architecture.md.
        accumulated_events: list[core.CombatEvent] = []
        for tick_index in range(self.ticks_per_step):
            self.world.step(step_inputs if tick_index == 0 else [], self.dt)
            accumulated_events.extend(self.world.events())
        self.last_step_events = accumulated_events

        self._steps_elapsed += 1
        terminated = self._battle_decided()
        truncated = self._steps_elapsed >= self.max_steps

        observations = {agent: self._build_observation(agent) for agent in self.agents}
        rewards = self._compute_rewards(accumulated_events)
        terminations = {agent: terminated for agent in self.agents}
        truncations = {agent: truncated for agent in self.agents}
        infos = {agent: {} for agent in self.agents}

        if terminated or truncated:
            self.agents = []

        return observations, rewards, terminations, truncations, infos

    def render(self):
        from openfield.rendering.schematic_renderer import render_frame

        return render_frame(self.world)

    def close(self) -> None:
        pass

    # -- action translation ----------------------------------------------

    def _action_to_step_input(self, agent: str, action: Any) -> core.UnitStepInput:
        unit_id = self.agent_to_unit[agent]
        unit = self.world.unit(unit_id)

        step_input = core.UnitStepInput()
        step_input.unit = unit_id

        if unit.echelon == core.Echelon.Legion:
            message = str(action)
            self._general_message_by_faction[unit.faction_id] = message
            step_input.own_order = self._translate_general_message(unit, message)
        else:
            step_input.own_order = self._dict_to_unit_order(agent, action)
        return step_input

    def _translate_general_message(self, unit: core.Unit, message: str) -> core.UnitOrder:
        """Deliberately dumb keyword bridge, not a policy: the engine's
        geometric propagation needs *some* structured order to spread
        Cohorts/Centuries with, regardless of whether the text came from a
        heuristic or a real VLM. Century's own observation gets this same
        raw text, unmodified, for the actual tactical interpretation."""
        text = message.lower()
        self_position = np.array(
            [unit.formation.anchor.x, unit.formation.anchor.y], dtype=np.float32
        )
        enemy_position = self._nearest_enemy_legion_position(unit, fallback=self_position)

        order = core.UnitOrder()
        order.formation_type = core.FormationType.Line
        order.aggression = 0.6

        if "retreat" in text:
            order.type = core.OrderType.Retreat
            away = self_position - enemy_position
            direction = _safe_normalize(away, fallback_angle=unit.formation.facing + np.pi)
            target = self_position + direction * _RETREAT_DISTANCE_M
            order.target_position = core.Vec2(float(target[0]), float(target[1]))
            order.target_facing = float(np.arctan2(direction[1], direction[0]))
        elif "hold" in text:
            order.type = core.OrderType.Hold
            order.target_position = core.Vec2(float(self_position[0]), float(self_position[1]))
            order.target_facing = unit.formation.facing
        else:
            order.type = core.OrderType.Engage
            order.target_position = core.Vec2(float(enemy_position[0]), float(enemy_position[1]))
            direction = _safe_normalize(
                enemy_position - self_position, fallback_angle=unit.formation.facing
            )
            order.target_facing = float(np.arctan2(direction[1], direction[0]))
        return order

    def _nearest_enemy_legion_position(self, unit: core.Unit, fallback: np.ndarray) -> np.ndarray:
        enemies = [
            u
            for u in self.world.units()
            if u.echelon == core.Echelon.Legion and u.faction_id != unit.faction_id
        ]
        if not enemies:
            return fallback
        positions = [
            np.array([e.formation.anchor.x, e.formation.anchor.y], dtype=np.float32)
            for e in enemies
        ]
        distances = [float(np.linalg.norm(p - fallback)) for p in positions]
        return positions[int(np.argmin(distances))]

    def _dict_to_unit_order(self, agent: str, action: dict) -> core.UnitOrder:
        order = core.UnitOrder()
        order.type = core.OrderType(int(action["order_type"]))
        order.target_position = core.Vec2(
            float(action["target_position"][0]), float(action["target_position"][1])
        )
        order.target_facing = float(action["target_facing"][0])
        order.formation_type = core.FormationType(int(action["formation_type"]))
        order.aggression = float(action["aggression"][0])

        enemy_index = int(action["engage_target"])
        enemy_ids = self._last_enemy_ids.get(agent, [])
        order.engage_target = (
            enemy_ids[enemy_index - 1] if 1 <= enemy_index <= len(enemy_ids) else core.INVALID_UNIT
        )
        return order

    # -- observation building ----------------------------------------------

    def _build_observation(self, agent: str) -> dict:
        unit_id = self.agent_to_unit[agent]
        unit = self.world.unit(unit_id)

        self_unit = {
            "position": np.array(
                [unit.formation.anchor.x, unit.formation.anchor.y], dtype=np.float32
            ),
            "facing": np.array([unit.formation.facing], dtype=np.float32),
            "formation_type": int(unit.formation.type),
            "strength_frac": np.array([_strength_fraction(self.world, unit)], dtype=np.float32),
            "avg_morale": np.array(
                [_average(self.world, unit, lambda s: s.morale)], dtype=np.float32
            ),
            "avg_fatigue": np.array(
                [_average(self.world, unit, lambda s: s.fatigue)], dtype=np.float32
            ),
            "state": int(unit.state),
        }

        received_order = {
            "order_type": int(unit.received_order.type),
            "target_position": np.array(
                [unit.received_order.target_position.x, unit.received_order.target_position.y],
                dtype=np.float32,
            ),
            "target_facing": np.array([unit.received_order.target_facing], dtype=np.float32),
            "formation_type": int(unit.received_order.formation_type),
            "aggression": np.array([unit.received_order.aggression], dtype=np.float32),
        }
        # Only non-Legion echelons have a superior to report a message from;
        # Legion (the General itself) always sees an empty string here.
        general_message = (
            self._general_message_by_faction.get(unit.faction_id, "")
            if unit.echelon != core.Echelon.Legion
            else ""
        )

        child_units, child_mask = _unit_rows(self.world, unit.children, MAX_CHILDREN)

        parent = self.world.unit(unit.parent) if unit.parent != core.INVALID_UNIT else None
        siblings = [cid for cid in parent.children if cid != unit_id] if parent is not None else []
        friendly_units, friendly_mask = _unit_rows(self.world, siblings, MAX_VISIBLE)

        enemy_ids = [
            u.id
            for u in self.world.units()
            if u.echelon == unit.echelon and u.faction_id != unit.faction_id
        ]
        self._last_enemy_ids[agent] = enemy_ids[:MAX_VISIBLE]
        enemy_units, enemy_mask = _unit_rows(self.world, enemy_ids, MAX_VISIBLE)

        return {
            "self_unit": self_unit,
            "received_order": received_order,
            "general_message": general_message,
            "child_units": child_units,
            "child_mask": child_mask,
            "friendly_units": friendly_units,
            "friendly_mask": friendly_mask,
            "enemy_units": enemy_units,
            "enemy_mask": enemy_mask,
            "recent_events": _event_rows(self.world, unit_id, EVENT_WINDOW),
            "sim_time": np.array([self.world.tick * self.dt], dtype=np.float32),
        }

    # -- rewards ----------------------------------------------------------

    def _compute_rewards(self, events: list[core.CombatEvent]) -> dict[str, float]:
        rewards = {agent: 0.0 for agent in self.agents}
        unit_to_agent = {
            unit_id: agent for agent, unit_id in self.agent_to_unit.items() if agent in rewards
        }

        for event in events:
            attacker_chain = set(
                _ancestor_units(self.world, self.world.soldier(event.attacker).parent_unit)
            )
            defender_chain = set(
                _ancestor_units(self.world, self.world.soldier(event.defender).parent_unit)
            )
            delta = (_KILL_REWARD if event.was_kill else 0.0) + _DAMAGE_REWARD_SCALE * event.damage
            for unit_id, agent in unit_to_agent.items():
                if unit_id in attacker_chain:
                    rewards[agent] += delta
                if unit_id in defender_chain:
                    rewards[agent] -= delta

        # The General has no soldiers of its own to fight with -- its reward
        # is entirely a small share of its faction's Centurion agents' own
        # rewards, found by faction membership rather than tree adjacency
        # (Legion's direct children are the non-agent Cohorts now).
        for unit_id, agent in unit_to_agent.items():
            unit = self.world.unit(unit_id)
            if unit.echelon != core.Echelon.Legion:
                continue
            child_total = sum(
                reward
                for other_unit_id, other_agent in unit_to_agent.items()
                if other_agent != agent
                and self.world.unit(other_unit_id).faction_id == unit.faction_id
                for reward in [rewards[other_agent]]
            )
            rewards[agent] += _CHILD_REWARD_WEIGHT * child_total

        return rewards

    def _battle_decided(self) -> bool:
        living_by_faction: dict[int, int] = {}
        for soldier in self.world.soldiers():
            if soldier.state == core.SoldierState.Dead:
                continue
            faction_id = self.world.unit(soldier.parent_unit).faction_id
            living_by_faction[faction_id] = living_by_faction.get(faction_id, 0) + 1
        return sum(1 for count in living_by_faction.values() if count > 0) <= 1


def _safe_normalize(vector: np.ndarray, fallback_angle: float) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm > 1e-3:
        return vector / norm
    return np.array([np.cos(fallback_angle), np.sin(fallback_angle)], dtype=np.float32)


def _strength_fraction(world: core.World, unit: core.Unit) -> float:
    soldiers = _soldiers_under(world, unit)
    if not soldiers:
        return 0.0
    alive = sum(1 for s in soldiers if s.state != core.SoldierState.Dead)
    return alive / len(soldiers)


def _average(world: core.World, unit: core.Unit, field: Callable[[core.Soldier], float]) -> float:
    soldiers = [s for s in _soldiers_under(world, unit) if s.state != core.SoldierState.Dead]
    if not soldiers:
        return 0.0
    return sum(field(s) for s in soldiers) / len(soldiers)


def _soldiers_under(world: core.World, unit: core.Unit) -> list[core.Soldier]:
    if unit.soldiers:
        return [world.soldier(sid) for sid in unit.soldiers]
    result: list[core.Soldier] = []
    for child_id in unit.children:
        result.extend(_soldiers_under(world, world.unit(child_id)))
    return result


def _unit_rows(
    world: core.World, unit_ids: list[int], max_rows: int
) -> tuple[np.ndarray, np.ndarray]:
    rows = np.zeros((max_rows, 5), dtype=np.float32)
    mask = np.zeros((max_rows,), dtype=np.int8)
    for i, unit_id in enumerate(unit_ids[:max_rows]):
        unit = world.unit(unit_id)
        rows[i] = [
            unit.formation.anchor.x,
            unit.formation.anchor.y,
            _strength_fraction(world, unit),
            _average(world, unit, lambda s: s.morale),
            float(int(unit.state)),
        ]
        mask[i] = 1
    return rows, mask


def _ancestor_units(world: core.World, unit_id: int) -> list[int]:
    chain = []
    current = unit_id
    while current != core.INVALID_UNIT:
        chain.append(current)
        current = world.unit(current).parent
    return chain


def _event_rows(world: core.World, unit_id: int, window: int) -> np.ndarray:
    # Last internal tick's events touching this unit's soldiers, not
    # accumulated across the whole RL step -- a simpler, still-real signal
    # good enough until reward shaping is revisited alongside real
    # objectives; the `rewards` dict already uses the full accumulation.
    rows = np.zeros((window, 4), dtype=np.float32)
    count = 0
    ancestors = set(_ancestor_units(world, unit_id))
    for event in world.events():
        if count >= window:
            break
        attacker_chain = set(_ancestor_units(world, world.soldier(event.attacker).parent_unit))
        defender_chain = set(_ancestor_units(world, world.soldier(event.defender).parent_unit))
        if not (ancestors & attacker_chain) and not (ancestors & defender_chain):
            continue
        rows[count] = [
            1.0 if event.was_kill and (ancestors & attacker_chain) else 0.0,
            1.0 if event.was_kill and (ancestors & defender_chain) else 0.0,
            event.damage if (ancestors & attacker_chain) else 0.0,
            event.damage if (ancestors & defender_chain) else 0.0,
        ]
        count += 1
    return rows
