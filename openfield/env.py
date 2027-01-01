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
from typing import Any, NamedTuple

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

# Radius within which nearby Centuries' living soldiers count toward a
# Century's shared tactical morale -- see _compute_shared_century_morale.
SHARED_MORALE_RADIUS = 40.0
# Morale lost per nearby enemy soldier, and gained -- at half the rate, the
# same asymmetry as the engine's own per-soldier morale shocks/boosts (being
# outnumbered is more alarming than being reinforced is reassuring) -- per
# nearby friendly soldier from another Century.
SHARED_MORALE_PRESSURE_PER_ENEMY = 1.0 / 300.0
SHARED_MORALE_SUPPORT_PER_FRIENDLY = 1.0 / 600.0


class OpenFieldParallelEnv(ParallelEnv):
    metadata = {"name": "openfield_v0", "is_parallelizable": True}

    def __init__(
        self,
        scenario: ScenarioSpec | None = None,
        ticks_per_step: int = TICKS_PER_STEP,
        dt: float = INTERNAL_DT,
        max_steps: int = 300,
        shared_century_morale: bool = True,
    ) -> None:
        self.scenario = scenario or ScenarioSpec()
        self.ticks_per_step = ticks_per_step
        self.dt = dt
        self.max_steps = max_steps
        # When on (the default), a Century's own avg_morale -- everywhere it
        # appears in observations: self_unit, and any child/friendly/enemy
        # row that's a Century -- is a single value shared by the whole unit,
        # driven by nearby enemy/friendly troop density (see
        # _compute_shared_century_morale) instead of the average of its
        # soldiers' individual ground-truth morale. This only changes what a
        # Centurion agent *perceives*; the engine's own per-soldier morale
        # simulation (routing, hit-chance penalties, ...) is unaffected
        # either way -- see docs/combat_formulas.md.
        self.shared_century_morale = shared_century_morale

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
        # Recomputed once per reset()/step() (see _compute_unit_stats) right
        # before building observations, not once per unit-row per agent --
        # see docs/architecture.md.
        self._unit_stats: dict[int, _UnitStats] = {}
        # Recomputed alongside _unit_stats, only when shared_century_morale
        # is on -- see _compute_shared_century_morale.
        self._century_tactical_morale: dict[int, float] = {}
        self._index_tree()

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
        self._index_tree()

        observations = self.observe_all()
        infos = {agent: {} for agent in self.agents}
        return observations, infos

    def _index_tree(self) -> None:
        """The parts of the command tree that never change during a battle:
        who belongs to whom. Looked up instead of re-walked through pybind11
        for every event and every observing agent."""
        units = self.world.units()
        self._chains: list[tuple[int, ...]] = []
        for unit in units:  # a parent's id is always lower than its child's
            above = self._chains[unit.parent] if unit.parent != core.INVALID_UNIT else ()
            self._chains.append((unit.id, *above))
        self._soldier_unit: list[int] = [0] * sum(len(u.soldiers) for u in units)
        for unit in units:
            for soldier_id in unit.soldiers:
                self._soldier_unit[soldier_id] = unit.id
        self._parents = [u.parent for u in units]
        self._factions = [u.faction_id for u in units]
        self._echelons = [u.echelon for u in units]

    def observe_all(self) -> dict[str, Any]:
        """Observations for every live agent. The only way observations should
        be built: it takes the step's snapshot first, so no caller can hand
        out strengths and morale left over from an earlier step."""
        self._refresh_unit_caches()
        return {agent: self._build_observation(agent) for agent in self.agents}

    def _refresh_unit_caches(self) -> None:
        self.soldier_table = self.world.soldier_table()
        self.units = [_UnitView.of(unit) for unit in self.world.units()]
        self._tick_events = [
            (
                event.was_kill,
                event.damage,
                self.chain_of(event.attacker),
                self.chain_of(event.defender),
            )
            for event in self.world.events()
        ]
        self._unit_stats = _compute_unit_stats(self.soldier_table, self._parents)
        self._century_tactical_morale = (
            _compute_shared_century_morale(self.units, self._unit_stats)
            if self.shared_century_morale
            else {}
        )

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
        observations = self.observe_all()
        terminated = self._battle_decided()
        truncated = self._steps_elapsed >= self.max_steps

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

    def chain_of(self, soldier_id: int) -> tuple[int, ...]:
        """The soldier's own unit and every unit above it."""
        return self._chains[self._soldier_unit[soldier_id]]

    def unit_stats(self, unit_id: int) -> _UnitStats:
        return self._unit_stats[unit_id]

    def fighting_position(self, unit_id: int) -> tuple[float, float]:
        """The middle of a unit's men who are still fighting. Its formation
        anchor averages in anyone running away, which puts a half-routed
        Cohort somewhere between the battle and the horizon."""
        stats = self._unit_stats[unit_id]
        fit = stats.alive - stats.routing
        if fit == 0:
            unit = self.units[unit_id]
            return unit.x, unit.y
        return stats.fit_x_sum / fit, stats.fit_y_sum / fit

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
        unit = self.units[unit_id]

        self_unit = {
            "position": np.array([unit.x, unit.y], dtype=np.float32),
            "facing": np.array([unit.facing], dtype=np.float32),
            "formation_type": unit.formation_type,
            "strength_frac": np.array(
                [_strength_fraction(self._unit_stats, unit_id)], dtype=np.float32
            ),
            "avg_morale": np.array(
                [
                    _resolved_avg_morale(
                        unit, unit_id, self._unit_stats, self._century_tactical_morale
                    )
                ],
                dtype=np.float32,
            ),
            "avg_fatigue": np.array([_avg_fatigue(self._unit_stats, unit_id)], dtype=np.float32),
            "state": unit.state,
        }

        received = unit.received_order
        received_target = received.target_position
        received_order = {
            "order_type": int(received.type),
            "target_position": np.array(
                [received_target.x, received_target.y],
                dtype=np.float32,
            ),
            "target_facing": np.array([received.target_facing], dtype=np.float32),
            "formation_type": int(received.formation_type),
            "aggression": np.array([received.aggression], dtype=np.float32),
        }
        # Only non-Legion echelons have a superior to report a message from;
        # Legion (the General itself) always sees an empty string here.
        general_message = (
            self._general_message_by_faction.get(unit.faction_id, "")
            if unit.echelon != core.Echelon.Legion
            else ""
        )

        self_position = (unit.x, unit.y)

        child_units, child_mask, _child_ids = _unit_rows(
            self.units,
            unit.children,
            MAX_CHILDREN,
            self_position,
            self._unit_stats,
            self._century_tactical_morale,
        )

        parent = self.units[unit.parent] if unit.parent != core.INVALID_UNIT else None
        siblings = [cid for cid in parent.children if cid != unit_id] if parent is not None else []
        if not siblings and unit.echelon == core.Echelon.Century and parent is not None:
            # Alone in his Cohort: his neighbours are the Legion's other Centuries.
            siblings = [
                cid
                for cohort in self.units[parent.parent].children
                if cohort != parent.id
                for cid in self.units[cohort].children
            ]
        friendly_units, friendly_mask, _friendly_ids = _unit_rows(
            self.units,
            siblings,
            MAX_VISIBLE,
            self_position,
            self._unit_stats,
            self._century_tactical_morale,
        )

        enemy_ids = [
            u.id
            for u in self.units
            if u.echelon == unit.echelon and u.faction_id != unit.faction_id
        ]
        enemy_units, enemy_mask, nearest_enemy_ids = _unit_rows(
            self.units,
            enemy_ids,
            MAX_VISIBLE,
            self_position,
            self._unit_stats,
            self._century_tactical_morale,
        )
        self._last_enemy_ids[agent] = nearest_enemy_ids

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
            "recent_events": _event_rows(self._tick_events, self._chains[unit_id], EVENT_WINDOW),
            "sim_time": np.array([self.world.tick * self.dt], dtype=np.float32),
        }

    # -- rewards ----------------------------------------------------------

    def _compute_rewards(self, events: list[core.CombatEvent]) -> dict[str, float]:
        rewards = {agent: 0.0 for agent in self.agents}
        unit_to_agent = {
            unit_id: agent for agent, unit_id in self.agent_to_unit.items() if agent in rewards
        }

        for event in events:
            delta = (_KILL_REWARD if event.was_kill else 0.0) + _DAMAGE_REWARD_SCALE * event.damage
            for unit_id in self.chain_of(event.attacker):
                if unit_id in unit_to_agent:
                    rewards[unit_to_agent[unit_id]] += delta
            for unit_id in self.chain_of(event.defender):
                if unit_id in unit_to_agent:
                    rewards[unit_to_agent[unit_id]] -= delta

        # The General has no soldiers of its own to fight with -- its reward
        # is entirely a small share of its faction's Centurion agents' own
        # rewards. Only Centurions: a commanded Cohort's reward is already
        # the sum of its Centuries', so adding it too would count them twice.
        for unit_id, agent in unit_to_agent.items():
            if self._echelons[unit_id] != core.Echelon.Legion:
                continue
            child_total = sum(
                rewards[other_agent]
                for other_id, other_agent in unit_to_agent.items()
                if self._echelons[other_id] == core.Echelon.Century
                and self._factions[other_id] == self._factions[unit_id]
            )
            rewards[agent] += _CHILD_REWARD_WEIGHT * child_total

        return rewards

    def _battle_decided(self) -> bool:
        """Reads this step's snapshot -- call after observe_all()."""
        standing = [
            u for u in self.units if u.parent == core.INVALID_UNIT and self._unit_stats[u.id].alive
        ]
        return len({u.faction_id for u in standing}) <= 1


def _safe_normalize(vector: np.ndarray, fallback_angle: float) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm > 1e-3:
        return vector / norm
    return np.array([np.cos(fallback_angle), np.sin(fallback_angle)], dtype=np.float32)


class _UnitView(NamedTuple):
    """One unit's plain-Python state for a single step. Every attribute read
    on a pybind11 Unit copies a struct, so they're each read once, here."""

    id: int
    parent: int
    children: list[int]
    echelon: core.Echelon
    faction_id: int
    x: float
    y: float
    facing: float
    formation_type: int
    state: int
    received_order: core.UnitOrder

    @staticmethod
    def of(unit: core.Unit) -> _UnitView:
        formation = unit.formation
        anchor = formation.anchor
        return _UnitView(
            unit.id,
            unit.parent,
            unit.children,
            unit.echelon,
            unit.faction_id,
            anchor.x,
            anchor.y,
            formation.facing,
            int(formation.type),
            int(unit.state),
            unit.received_order,
        )


class _UnitStats(NamedTuple):
    alive: int
    total: int
    morale_sum: float
    fatigue_sum: float
    routing: int
    fit_x_sum: float
    fit_y_sum: float


def _compute_unit_stats(table: np.ndarray, parents: list[int]) -> dict[int, _UnitStats]:
    """Strength, morale and fatigue totals for every unit: one vectorized
    pass over the soldiers, then children summed into parents. Reverse id
    order works because a unit's id is always assigned after its parent's.
    See docs/architecture.md for why this isn't done per observing agent."""
    owner = table[:, 5].astype(np.intp)
    state = table[:, 2].astype(np.intp)
    alive = state != int(core.SoldierState.Dead)
    routing = state == int(core.SoldierState.Routing)
    fit = alive & ~routing
    count = len(parents)
    columns = np.stack(
        [
            np.bincount(owner, weights=alive, minlength=count),
            np.bincount(owner, minlength=count),
            np.bincount(owner, weights=table[:, 3] * alive, minlength=count),
            np.bincount(owner, weights=table[:, 4] * alive, minlength=count),
            np.bincount(owner, weights=routing, minlength=count),
            np.bincount(owner, weights=table[:, 0] * fit, minlength=count),
            np.bincount(owner, weights=table[:, 1] * fit, minlength=count),
        ],
        axis=1,
    )
    for unit_id in range(count - 1, -1, -1):
        if parents[unit_id] != core.INVALID_UNIT:
            columns[parents[unit_id]] += columns[unit_id]
    return {
        unit_id: _UnitStats(int(row[0]), int(row[1]), row[2], row[3], int(row[4]), row[5], row[6])
        for unit_id, row in enumerate(columns.tolist())
    }


def _compute_shared_century_morale(
    units: list[_UnitView], stats: dict[int, _UnitStats]
) -> dict[int, float]:
    """An alternative to the engine's own per-soldier ground-truth morale
    (which stays the real, event-driven simulation the C++ engine's combat
    mechanics actually use for routing/hit-chance -- see
    docs/combat_formulas.md) for what a Centurion agent *perceives*: one
    value shared by the whole Century, pressured down by nearby enemy troop
    density and shored up by nearby friendly Centuries' troop density,
    rather than the average of its own soldiers' individual psychological
    states. O(centuries^2) -- centuries number in the hundreds even at the
    largest scale this project runs at (two full Legions/side), negligible
    next to the O(soldiers) work elsewhere in a step. See
    docs/architecture.md."""
    centuries = [
        (u.id, u.x, u.y, u.faction_id, stats[u.id].alive)
        for u in units
        if u.echelon == core.Echelon.Century
    ]
    result: dict[int, float] = {}
    for unit_id, ax, ay, faction_id, alive in centuries:
        if stats[unit_id].total == 0:
            result[unit_id] = 0.0
            continue
        enemy_pressure = 0
        friendly_support = 0
        for other_id, ox, oy, other_faction_id, other_alive in centuries:
            if other_id == unit_id or other_alive == 0:
                continue
            if (ox - ax) ** 2 + (oy - ay) ** 2 > SHARED_MORALE_RADIUS**2:
                continue
            if other_faction_id == faction_id:
                friendly_support += other_alive
            else:
                enemy_pressure += other_alive
        morale = (
            1.0
            - SHARED_MORALE_PRESSURE_PER_ENEMY * enemy_pressure
            + SHARED_MORALE_SUPPORT_PER_FRIENDLY * friendly_support
        )
        result[unit_id] = max(0.0, min(1.0, morale))
    return result


def _strength_fraction(stats: dict[int, _UnitStats], unit_id: int) -> float:
    unit_stats = stats[unit_id]
    return unit_stats.alive / unit_stats.total if unit_stats.total else 0.0


def _avg_morale(stats: dict[int, _UnitStats], unit_id: int) -> float:
    unit_stats = stats[unit_id]
    return unit_stats.morale_sum / unit_stats.alive if unit_stats.alive else 0.0


def _resolved_avg_morale(
    unit: _UnitView,
    unit_id: int,
    stats: dict[int, _UnitStats],
    century_tactical_morale: dict[int, float],
) -> float:
    """The per-soldier ground-truth average, unless `unit` is a Century and
    shared_century_morale is on (`century_tactical_morale` non-empty), in
    which case the shared tactical value -- see
    _compute_shared_century_morale -- takes over for what gets *reported*,
    without touching the engine's own ground truth."""
    if unit.echelon == core.Echelon.Century and unit_id in century_tactical_morale:
        return century_tactical_morale[unit_id]
    return _avg_morale(stats, unit_id)


def _avg_fatigue(stats: dict[int, _UnitStats], unit_id: int) -> float:
    unit_stats = stats[unit_id]
    return unit_stats.fatigue_sum / unit_stats.alive if unit_stats.alive else 0.0


def _unit_rows(
    units: list[_UnitView],
    unit_ids: list[int],
    max_rows: int,
    observer_position: tuple[float, float],
    stats: dict[int, _UnitStats],
    century_tactical_morale: dict[int, float],
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Selects the `max_rows` *nearest* units to `observer_position`, not
    just the first `max_rows` by id/construction order. With more units of
    an echelon than fit in the observation -- routine once a battle has more
    than a handful of Centuries per side -- naive list-order truncation gave
    every unit in the army the exact same fixed handful of "visible" units
    regardless of where it actually stood, so most of a large army never had
    a geometrically real opponent in its own observation at all. Also
    returns the ordered ids actually selected, so a caller (engage_target
    index resolution, see `_dict_to_unit_order`) can stay in sync with what
    row index actually corresponds to which unit. See docs/architecture.md."""
    ox, oy = observer_position
    candidates = []
    for uid in unit_ids:
        unit = units[uid]
        ax, ay = unit.x, unit.y
        dx, dy = ax - ox, ay - oy
        candidates.append((dx * dx + dy * dy, uid, unit, ax, ay))
    candidates.sort(key=lambda item: item[0])
    nearest = candidates[:max_rows]

    rows = np.zeros((max_rows, 5), dtype=np.float32)
    mask = np.zeros((max_rows,), dtype=np.int8)
    for i, (_dist_sq, unit_id, unit, ax, ay) in enumerate(nearest):
        rows[i] = [
            ax,
            ay,
            _strength_fraction(stats, unit_id),
            _resolved_avg_morale(unit, unit_id, stats, century_tactical_morale),
            float(unit.state),
        ]
        mask[i] = 1
    return rows, mask, [uid for _dist_sq, uid, _unit, _ax, _ay in nearest]


def _event_rows(
    events: list[tuple[bool, float, tuple[int, ...], tuple[int, ...]]],
    chain: tuple[int, ...],
    window: int,
) -> np.ndarray:
    # Last internal tick's events touching this unit's soldiers, not
    # accumulated across the whole RL step -- a simpler, still-real signal
    # good enough until reward shaping is revisited alongside real
    # objectives; the `rewards` dict already uses the full accumulation.
    rows = np.zeros((window, 4), dtype=np.float32)
    count = 0
    ancestors = set(chain)
    for was_kill, damage, attacker_chain, defender_chain in events:
        if count >= window:
            break
        attacking = not ancestors.isdisjoint(attacker_chain)
        defending = not ancestors.isdisjoint(defender_chain)
        if not attacking and not defending:
            continue
        rows[count] = [
            1.0 if was_kill and attacking else 0.0,
            1.0 if was_kill and defending else 0.0,
            damage if attacking else 0.0,
            damage if defending else 0.0,
        ]
        count += 1
    return rows
