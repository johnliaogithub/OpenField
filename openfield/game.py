"""One playable battle, with no window and no clock of its own: the live game,
the tests and training rollouts all drive this same object."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openfield import _openfield_core as core
from openfield.command.backends import Backend
from openfield.command.battlefield import RIVER_FIELD, Battlefield
from openfield.command.cohort import CohortStaff
from openfield.command.enemy import EnemySetup, ScriptedEnemy
from openfield.command.officer import ROSTER, WINGS, Officer
from openfield.command.staff import CommandStaff
from openfield.env import OpenFieldParallelEnv
from openfield.factions import load_named_faction
from openfield.policies.heuristic.line_centurion import LineCenturionPolicy
from openfield.scenario import ScenarioSpec

TICKS_PER_STEP = 5  # one second: officers' orders and Centurions react at this rate
DEFEAT_FRACTION = 0.25  # a side with fewer men than this still fighting has lost
PLAYER, ENEMY = 0, 1
SNAPSHOT_S = 5  # how often a recorded battle notes where everyone is
CENTURY_SPOTS = tuple((0.0, y) for y in (58.5, 41.5, 8.5, -8.5, -41.5, -58.5))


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
        enemy: EnemySetup | None = None,
        planning: bool = False,
        commander: Officer | None = None,
    ) -> None:
        """`enemy` is his plan and starting line; by default the seed picks both.
        With `planning`, time stands still until begin(), while officers answer
        the opening orders. With officer.CENTURIONS as `officers`, each Century of
        the player's has its own AI and starts where it would under the usual three. A
        `commander` (officer.COMMANDER) takes the player's orders and gives them theirs."""
        self._backend = backend
        self.enemy_setup = enemy or EnemySetup.pick(seed)
        alone = officers[0].unit == "century"
        self.env = OpenFieldParallelEnv(
            ScenarioSpec(
                # The engine gives orders to Cohorts, so a Century with its own AI
                # is a Cohort of one.
                cohorts_per_faction=(len(officers), len(WINGS)),
                centuries_per_cohort=(1 if alone else 2, 2),
                soldiers_per_century=soldiers_per_century,
                cohort_spots=(CENTURY_SPOTS if alone else None, self.enemy_setup.spots()),
                faction_names=("roman_legion", enemy_faction),
                command_cohorts=True,
            ),
            ticks_per_step=TICKS_PER_STEP,
            max_steps=int(max_minutes * 60),
        )
        self._observations, _infos = self.env.reset(seed=seed)
        self.battlefield = battlefield
        settings = {
            "faction": PLAYER,
            "wait_for_model": wait_for_model,
            "record_to": record_to,
            "planning": planning,
        }
        everyone = (self.env, battlefield, officers, backend)
        self.staff = (
            CohortStaff(*everyone, commander=commander, **settings)
            if commander
            else CommandStaff(*everyone, **settings)
        )
        self._enemy = ScriptedEnemy(self.env, self.enemy_setup)
        policies = [
            LineCenturionPolicy(load_named_faction(name).policy.stands_fast)
            for name in self.env.scenario.faction_names
        ]
        self._centurions = [
            (agent, policies[self.env.units[unit_id].faction_id])
            for agent, unit_id in self.env.agent_to_unit.items()
            if self.env.units[unit_id].echelon == core.Echelon.Century
        ]
        self._legions = {
            u.faction_id: u.id for u in self.env.units if u.parent == core.INVALID_UNIT
        }
        self.result: str | None = None
        self.record_to = record_to
        self._finished = False
        self._said = 0, 0  # lines of each log already recorded
        self._record(
            {
                "type": "battle",
                "seed": seed,
                "officers": [o.name for o in officers],
                "commander": commander.name if commander else None,
                "enemy": enemy_faction,
                "enemy_plan": self.enemy_setup.plan,
                "soldiers_per_century": soldiers_per_century,
                "model": backend.model,
            }
        )

    @property
    def seconds_per_step(self) -> float:
        return self.env.ticks_per_step * self.env.dt

    def fighting(self, faction: int) -> int:
        stats = self.env.unit_stats(self._legions[faction])
        return stats.alive - stats.routing

    def begin(self) -> None:
        """Planning is over."""
        self.staff.planning = False

    def advance(self) -> None:
        """One simulated second. Does nothing once the battle is over."""
        if self.result is not None:
            return
        if self.staff.planning:
            self.staff.orders()  # hears the officers' answers; nobody moves yet
            return
        actions = self.staff.orders() | self._enemy.orders()
        for agent, policy in self._centurions:
            actions[agent] = policy.act(agent, self._observations[agent])
        self._observations, *_ = self.env.step(actions)
        self.staff.observe_combat()
        if self.env.world.tick % (SNAPSHOT_S * TICKS_PER_STEP) == 0:
            self._snapshot()

        beaten = [
            self.fighting(side) < DEFEAT_FRACTION * self.env.unit_stats(self._legions[side]).total
            for side in (PLAYER, ENEMY)
        ]
        if any(beaten) or not self.env.agents:
            self.result = {
                (False, True): "victory",
                (True, False): "defeat",
            }.get(tuple(beaten), "draw")
            self.finish()

    def finish(self) -> None:
        """Close the record. Also for a battle the player walks away from."""
        if self._finished:
            return
        self._finished = True
        self.staff.finish()
        self._snapshot()
        tokens = getattr(self._backend, "tokens", None)
        questions = len(getattr(self._backend, "answer_seconds", ()))
        end = {"result": self.result, "time": self.staff.now}
        self._record({"type": "end", **end, "questions": questions, "tokens": tokens})

    def _snapshot(self) -> None:
        """Where everyone stands, and what has been said since the last one."""
        if self.record_to is None:
            return
        staff = self.staff
        logs = staff.log, getattr(staff, "inner_log", [])
        new = [log[said:] for log, said in zip(logs, self._said, strict=True)]
        self._said = len(logs[0]), len(logs[1])
        ours = {
            p.officer.wing: self._standing(p.unit_id)
            | {"does": p.decision.order, "fights": staff.is_fighting(p)}
            for p in staff.posts
        }
        enemies = {wing: self._standing(unit_id) for wing, unit_id in staff.enemy_ids.items()}
        self._record(
            {
                "type": "snapshot",
                "time": staff.now,
                "general": staff.general,
                "ours": ours,
                "enemies": enemies,
                "log": [[line.time, line.speaker, line.text] for line in new[0]],
                "inner_log": [[line.time, line.speaker, line.text] for line in new[1]],
                "confirmed": staff.confirmed,
            }
        )

    def _standing(self, unit_id: int) -> dict[str, Any]:
        force = self.staff.strength(unit_id)
        return {"x": round(force.x, 1), "y": round(force.y, 1), "men": force.men}

    def _record(self, row: dict[str, Any]) -> None:
        if self.record_to is not None:
            with self.record_to.open("a") as file:
                file.write(json.dumps(row) + "\n")
