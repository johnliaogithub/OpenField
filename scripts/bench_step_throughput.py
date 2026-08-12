"""M7 throughput benchmark: measures env-steps/sec at v1 scale (~1920
soldiers/side: 4 cohorts * 6 centuries * 80 soldiers), single-instance and
vectorized (N=8/16/32), to turn "how much compute headroom do we have" from
an assumption (docs/architecture.md, risk #1) into a measured number. Run
with:

    python scripts/bench_step_throughput.py
"""

from __future__ import annotations

import time

from openfield._openfield_core import Echelon
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.scenario import ScenarioSpec, resolve_faction_configs
from openfield.vector_env import VectorOpenFieldEnv

SCALE_SCENARIO = ScenarioSpec(
    factions=2,
    cohorts_per_faction=4,
    centuries_per_cohort=6,
    soldiers_per_century=80,
    faction_names=("roman_legion", "tribal_warband"),
)
STEPS_PER_RUN = 10


def _policies_for(env: OpenFieldParallelEnv) -> dict:
    configs = resolve_faction_configs(env.scenario)
    policies = {}
    for agent in env.possible_agents:
        unit = env.world.unit(env.agent_to_unit[agent])
        config = configs[unit.faction_id]
        if unit.echelon == Echelon.Legion:
            policies[agent] = GeneralPolicy(
                retreat_strength_frac=config.policy.retreat_strength_frac,
                retreat_morale=config.policy.retreat_morale,
            )
        else:
            policies[agent] = CenturionPolicy(
                loyalty=config.policy.loyalty,
                retreat_strength_frac=config.policy.retreat_strength_frac,
                retreat_morale=config.policy.retreat_morale,
                engage_distance=config.policy.engage_distance,
                max_pursuit_distance=config.policy.max_pursuit_distance,
                aggression=config.policy.aggression,
                seed=deterministic_seed(agent),
            )
    return policies


def bench_single_instance(steps: int = STEPS_PER_RUN) -> float:
    env = OpenFieldParallelEnv(scenario=SCALE_SCENARIO, max_steps=steps + 1)
    observations, _infos = env.reset(seed=1)
    policies = _policies_for(env)

    start = time.perf_counter()
    for _ in range(steps):
        if not env.agents:
            break
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, *_ = env.step(actions)
    elapsed = time.perf_counter() - start
    return steps / elapsed


def bench_vectorized(num_envs: int, steps: int = STEPS_PER_RUN) -> float:
    venv = VectorOpenFieldEnv(scenario=SCALE_SCENARIO, num_envs=num_envs, max_steps=steps + 1)
    observations = venv.reset(seed=1)
    policies = _policies_for(venv.envs[0])

    start = time.perf_counter()
    for _ in range(steps):
        actions_batch = [
            {agent: policies[agent].act(agent, obs[agent]) for agent in env.agents}
            for env, obs in zip(venv.envs, observations, strict=True)
        ]
        results = venv.step(actions_batch)
        observations = [r[0] for r in results]
    elapsed = time.perf_counter() - start
    return (steps * num_envs) / elapsed


def main() -> None:
    soldiers_per_side = (
        SCALE_SCENARIO.cohorts_per_faction
        * SCALE_SCENARIO.centuries_per_cohort
        * SCALE_SCENARIO.soldiers_per_century
    )
    total_soldiers = soldiers_per_side * SCALE_SCENARIO.factions
    print(f"Scale: {soldiers_per_side} soldiers/side, {total_soldiers} total")
    print(f"({STEPS_PER_RUN} RL steps per configuration, {10 * 0.2:.0f}s sim time each)\n")

    single = bench_single_instance()
    print(f"Single instance:     {single:6.1f} env-steps/sec")

    for num_envs in (8, 16, 32):
        aggregate = bench_vectorized(num_envs)
        print(
            f"Vectorized N={num_envs:<3}:      {aggregate:6.1f} env-steps/sec aggregate "
            f"({aggregate / num_envs:5.2f}/instance, {aggregate / single:4.1f}x single-instance)"
        )

    print(
        "\nNote: at this scale, per-instance Python-side observation building "
        "(not the parallelized C++ stepping) is the likely bottleneck -- see "
        "docs/architecture.md risk #1. This number is what tells you whether "
        "that's actually true, or whether it's fine."
    )


if __name__ == "__main__":
    main()
