"""Validates specific combat-behavior hypotheses with real measurements
instead of eyeballing a render or a GIF. Run before and after an
engine/policy change to show whether it actually helped -- not just assert
that it did. See docs/architecture.md.

Current check: does the outnumbered side of a lopsided fight oscillate in
place (moving a lot, tick to tick, without actually getting anywhere) once
heavily outnumbered, rather than either fighting stably or disengaging
cleanly? Measured as path-length-traveled vs net-displacement over a
tracking window, sampled at the internal tick (0.2s), not just once per RL
step (2s) -- an oscillation faster than one RL step would otherwise be
invisible/aliased.

    python scripts/validate_combat.py
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass

from openfield._openfield_core import Echelon, SoldierState
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.scenario import ScenarioSpec

SETTLE_STEPS = 150  # let a real fight run long enough for a natural imbalance to emerge
TRACK_STEPS = 40  # RL steps (80s sim time) to measure oscillation over, once outnumbered
MIN_PATH_TO_COUNT_M = 1.0  # soldiers that barely moved aren't "vibrating" -- exclude them
FLAG_RATIO = 3.0  # path_length / net_displacement above this counts as oscillating


@dataclass
class OscillationResult:
    tracked: int
    flagged: int
    mean_ratio: float
    max_ratio: float


def _build_env_and_policies(
    seed: int, soldiers_per_century: int = 40
) -> tuple[OpenFieldParallelEnv, dict]:
    # Matches scripts/run_battle.py's actual scale, not a simplified 1v1 --
    # with multiple Centuries per side, several of *my own* units can
    # independently target the same shrinking enemy remnant (each computes
    # "nearest enemy" on its own), which a single-century test can't
    # reproduce.
    scenario = ScenarioSpec(
        factions=2,
        cohorts_per_faction=3,
        centuries_per_cohort=2,
        soldiers_per_century=soldiers_per_century,
        faction_names=("roman_legion", "tribal_warband"),
    )
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=SETTLE_STEPS + TRACK_STEPS + 5)
    policies = {}
    for agent in env.possible_agents:
        unit = env.world.unit(env.agent_to_unit[agent])
        if unit.echelon == Echelon.Legion:
            policies[agent] = GeneralPolicy()
        else:
            policies[agent] = CenturionPolicy(seed=deterministic_seed(f"{seed}:{agent}"))
    return env, policies


def _step_recording_ticks(
    env: OpenFieldParallelEnv, actions: dict, history: dict[int, list[tuple[float, float]]]
) -> None:
    """Replicates OpenFieldParallelEnv.step()'s internal tick loop (same
    pattern VectorOpenFieldEnv already uses for the same reason: batching
    around the real per-tick World.step() calls), but records every tracked
    soldier's position after *each* internal tick rather than only once per
    RL step, so oscillation faster than 2s of sim time is actually visible.
    """
    step_inputs = [env._action_to_step_input(agent, action) for agent, action in actions.items()]
    for tick_index in range(env.ticks_per_step):
        env.world.step(step_inputs if tick_index == 0 else [], env.dt)
        for soldier_id in history:
            position = env.world.soldier(soldier_id).position
            history[soldier_id].append((position.x, position.y))


def measure_oscillation(seed: int, soldiers_per_century: int = 40) -> OscillationResult:
    env, policies = _build_env_and_policies(seed, soldiers_per_century)
    observations, _infos = env.reset(seed=seed)

    for _ in range(SETTLE_STEPS):
        if not env.agents:
            break
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, *_ = env.step(actions)

    if not env.agents:
        return OscillationResult(
            0, 0, 0.0, 0.0
        )  # battle already fully decided; nothing left to measure

    living_by_faction: dict[int, list[int]] = {0: [], 1: []}
    for soldier in env.world.soldiers():
        if soldier.state == SoldierState.Dead:
            continue
        faction_id = env.world.unit(soldier.parent_unit).faction_id
        living_by_faction.setdefault(faction_id, []).append(soldier.id)

    if not living_by_faction.get(0) or not living_by_faction.get(1):
        return OscillationResult(0, 0, 0.0, 0.0)  # one side already wiped out

    smaller_faction = min(living_by_faction, key=lambda f: len(living_by_faction[f]))
    track_ids = living_by_faction[smaller_faction]
    history: dict[int, list[tuple[float, float]]] = {sid: [] for sid in track_ids}

    for _ in range(TRACK_STEPS):
        if not env.agents:
            break
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        _step_recording_ticks(env, actions, history)
        observations = {agent: env._build_observation(agent) for agent in env.agents}

    ratios = []
    for positions in history.values():
        if len(positions) < 2:
            continue
        path_length = sum(
            (
                (positions[i + 1][0] - positions[i][0]) ** 2
                + (positions[i + 1][1] - positions[i][1]) ** 2
            )
            ** 0.5
            for i in range(len(positions) - 1)
        )
        if path_length < MIN_PATH_TO_COUNT_M:
            continue  # essentially stationary (e.g. a stable melee lock) -- not our concern here
        net_displacement = (
            (positions[-1][0] - positions[0][0]) ** 2 + (positions[-1][1] - positions[0][1]) ** 2
        ) ** 0.5
        ratios.append(path_length / max(net_displacement, 0.1))

    if not ratios:
        return OscillationResult(0, 0, 0.0, 0.0)

    flagged = sum(1 for r in ratios if r > FLAG_RATIO)
    return OscillationResult(len(ratios), flagged, statistics.mean(ratios), max(ratios))


def main() -> None:
    seeds = range(8)
    results = [measure_oscillation(seed) for seed in seeds]

    print(f"{'seed':<6}{'tracked':<10}{'flagged':<10}{'mean_ratio':<12}{'max_ratio':<10}")
    for seed, r in zip(seeds, results, strict=True):
        print(f"{seed:<6}{r.tracked:<10}{r.flagged:<10}{r.mean_ratio:<12.2f}{r.max_ratio:<10.2f}")

    total_tracked = sum(r.tracked for r in results)
    total_flagged = sum(r.flagged for r in results)
    frac = (total_flagged / total_tracked) if total_tracked else 0.0
    print(
        f"\n{total_flagged}/{total_tracked} tracked outnumbered-side soldiers "
        f"({frac:.0%}) moved > {MIN_PATH_TO_COUNT_M}m but covered > {FLAG_RATIO}x "
        f"their net displacement -- i.e. moved a lot without going anywhere."
    )


if __name__ == "__main__":
    main()
