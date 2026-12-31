"""One playable battle, with no window and no clock of its own: the live game,
the tests and training rollouts all drive this same object."""

from __future__ import annotations

import math
import random
from pathlib import Path

from openfield import _openfield_core as core
from openfield.agents import make_agent_id
from openfield.command.backends import Backend
from openfield.command.battlefield import RIVER_FIELD, Battlefield, distance
from openfield.command.officer import BESIDE, ROSTER, WINGS, Officer
from openfield.command.staff import AT_ENEMY_M, CommandStaff, beside, cohort_action, wing_units
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.line_centurion import LineCenturionPolicy
from openfield.scenario import ScenarioSpec

TICKS_PER_STEP = 5  # one second: officers' orders and Centurions react at this rate
DEFEAT_FRACTION = 0.25  # a side with fewer men than this still fighting has lost
PLAYER, ENEMY = 0, 1


class ScriptedEnemy:
    """Waits, then attacks: two wings gang up on one of the player's, chosen
    at random -- one from the front, one round the side -- and the third goes for
    whoever is opposite. No model."""

    def __init__(self, env: OpenFieldParallelEnv, seed: int) -> None:
        rng = random.Random(seed)
        self._env = env
        self._own = wing_units(env, ENEMY)
        self._targets = wing_units(env, PLAYER)
        self._start_s = rng.uniform(15.0, 40.0)
        victim = rng.choice(WINGS)
        helper = rng.choice([w for w in WINGS if w != victim])
        self._plan = {w: victim if w == helper else w for w in WINGS}
        self._helper = helper
        # Left and right as the player sees them, so the shorter way round.
        self._helper_side = BESIDE[0] if WINGS.index(helper) < WINGS.index(victim) else BESIDE[1]
        self._charging = False

    def _fighting(self, unit_id: int) -> int:
        stats = self._env.unit_stats(unit_id)
        return stats.alive - stats.routing

    def orders(self) -> dict[str, dict]:
        env = self._env
        if env.world.tick * env.dt < self._start_s:
            return {}
        actions = {}
        ids = sorted(self._own.values())
        for wing, unit_id in self._own.items():
            me = env.fighting_position(unit_id)
            target_id = self._targets[self._plan[wing]]
            if self._fighting(target_id) == 0:
                living = [t for t in self._targets.values() if self._fighting(t)]
                if not living:
                    continue
                target_id = min(living, key=lambda t: distance(me, env.fighting_position(t)))
            target = env.fighting_position(target_id)
            facing = math.atan2(target[1] - me[1], target[0] - me[0])
            order = core.OrderType.Engage
            if wing == self._helper and not self._charging:
                start = beside(target, 0.0, self._helper_side)
                self._charging = distance(me, start) < AT_ENEMY_M or self._fighting(target_id) == 0
                if not self._charging:
                    order, target = core.OrderType.MoveTo, start
            agent = make_agent_id(core.Echelon.Cohort, ENEMY, ids.index(unit_id))
            actions[agent] = cohort_action(order, target, facing)
        return actions


class GameSession:
    def __init__(
        self,
        backend: Backend,
        seed: int = 0,
        officers: tuple[Officer, ...] = ROSTER,
        battlefield: Battlefield = RIVER_FIELD,
        enemy_faction: str = "roman_legion",
        soldiers_per_century: int = 80,
        max_minutes: float = 30.0,
        wait_for_model: bool = False,
        record_to: Path | None = None,
    ) -> None:
        self.env = OpenFieldParallelEnv(
            ScenarioSpec(
                cohorts_per_faction=len(WINGS),
                centuries_per_cohort=2,
                soldiers_per_century=soldiers_per_century,
                faction_spacing=220.0,
                faction_names=("roman_legion", enemy_faction),
                command_cohorts=True,
            ),
            ticks_per_step=TICKS_PER_STEP,
            max_steps=int(max_minutes * 60),
        )
        self._observations, _infos = self.env.reset(seed=seed)
        self.battlefield = battlefield
        self.staff = CommandStaff(
            self.env,
            battlefield,
            officers,
            backend,
            faction=PLAYER,
            wait_for_model=wait_for_model,
            record_to=record_to,
        )
        self._enemy = ScriptedEnemy(self.env, seed)
        self._centurion = LineCenturionPolicy()
        self._centurions = [
            agent
            for agent, unit_id in self.env.agent_to_unit.items()
            if self.env.units[unit_id].echelon == core.Echelon.Century
        ]
        self._legions = {
            u.faction_id: u.id for u in self.env.units if u.parent == core.INVALID_UNIT
        }
        self.result: str | None = None

    @property
    def seconds_per_step(self) -> float:
        return self.env.ticks_per_step * self.env.dt

    def fighting(self, faction: int) -> int:
        stats = self.env.unit_stats(self._legions[faction])
        return stats.alive - stats.routing

    def advance(self) -> None:
        """One simulated second. Does nothing once the battle is over."""
        if self.result is not None:
            return
        actions = self.staff.orders() | self._enemy.orders()
        for agent in self._centurions:
            actions[agent] = self._centurion.act(agent, self._observations[agent])
        self._observations, *_ = self.env.step(actions)
        self.staff.observe_combat()

        beaten = [
            self.fighting(side) < DEFEAT_FRACTION * self.env.unit_stats(self._legions[side]).total
            for side in (PLAYER, ENEMY)
        ]
        if any(beaten) or not self.env.agents:
            self.result = {
                (False, True): "victory",
                (True, False): "defeat",
            }.get(tuple(beaten), "draw")
            self.staff.finish()
