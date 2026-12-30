"""M7: VectorOpenFieldEnv batches N battle instances through core.step_batch.
These tests don't re-verify determinism at the engine level (that's
engine/tests/test_determinism.cpp) -- they confirm the Python wrapper reuses
OpenFieldParallelEnv's logic correctly: same seed produces the same result
whether stepped through the vector env or a plain loop of single envs, and a
full batch runs to completion without error.
"""

from __future__ import annotations

from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.random_policy import RandomPolicy
from openfield.scenario import ScenarioSpec
from openfield.vector_env import VectorOpenFieldEnv


def _scenario() -> ScenarioSpec:
    return ScenarioSpec(
        factions=2, cohorts_per_faction=2, centuries_per_cohort=1, soldiers_per_century=4
    )


def test_vector_env_possible_agents_match_a_single_instance() -> None:
    single = OpenFieldParallelEnv(scenario=_scenario())
    venv = VectorOpenFieldEnv(scenario=_scenario(), num_envs=4)
    assert venv.possible_agents == single.possible_agents


def test_vector_env_step_runs_a_full_batch_to_completion() -> None:
    venv = VectorOpenFieldEnv(scenario=_scenario(), num_envs=4, max_steps=5)
    observations = venv.reset(seed=10)
    policies = {
        agent: RandomPolicy(venv.envs[0].action_space(agent), seed=i)
        for i, agent in enumerate(venv.possible_agents)
    }

    for _ in range(5):
        actions_batch = [
            {agent: policies[agent].act(agent, obs[agent]) for agent in env.agents}
            for env, obs in zip(venv.envs, observations, strict=True)
        ]
        results = venv.step(actions_batch)
        observations = [r[0] for r in results]

    assert len(observations) == 4
    assert all(env.agents == [] for env in venv.envs)  # all truncated by max_steps=5


def test_vector_stepping_matches_sequential_single_env_stepping_for_the_same_seed() -> None:
    scenario = _scenario()

    # Reference: step one instance directly via OpenFieldParallelEnv.
    single_env = OpenFieldParallelEnv(scenario=scenario, max_steps=6)
    single_obs, _infos = single_env.reset(seed=42)
    policies = {
        agent: RandomPolicy(single_env.action_space(agent), seed=i)
        for i, agent in enumerate(single_env.possible_agents)
    }
    for _ in range(6):
        actions = {
            agent: policies[agent].act(agent, single_obs[agent]) for agent in single_env.agents
        }
        single_obs, _rewards, _terms, _truncs, _infos = single_env.step(actions)

    # Same seed, same action sequence, but driven through the vectorized path
    # (num_envs=1 so the batch and the reference cover identical scenarios).
    venv = VectorOpenFieldEnv(scenario=scenario, num_envs=1, max_steps=6, base_seed=42)
    vector_obs = venv.reset()
    replay_policies = {
        agent: RandomPolicy(venv.envs[0].action_space(agent), seed=i)
        for i, agent in enumerate(venv.possible_agents)
    }
    for _ in range(6):
        actions = {
            agent: replay_policies[agent].act(agent, vector_obs[0][agent])
            for agent in venv.envs[0].agents
        }
        results = venv.step([actions])
        vector_obs = [results[0][0]]

    for soldier_a, soldier_b in zip(
        single_env.world.soldiers(), venv.envs[0].world.soldiers(), strict=True
    ):
        assert soldier_a.position.x == soldier_b.position.x
        assert soldier_a.position.y == soldier_b.position.y
        assert soldier_a.hp == soldier_b.hp
        assert soldier_a.state == soldier_b.state


def test_vector_env_observations_track_casualties() -> None:
    # Regression: strength and morale come from a per-step snapshot, and the
    # vectorized step used to skip taking it, so they never left 100%.
    scenario = ScenarioSpec(
        cohorts_per_faction=1, centuries_per_cohort=1, soldiers_per_century=16, faction_spacing=4.0
    )
    env = VectorOpenFieldEnv(scenario=scenario, num_envs=2, max_steps=60)
    observations = env.reset(seed=1)
    policy = CenturionPolicy(loyalty=1.0, retreat_strength_frac=0.0, retreat_morale=0.0)
    lowest = 1.0
    for _ in range(40):
        actions = [
            {a: policy.act(a, obs[a]) for a in e.agents if a.startswith("century")}
            for e, obs in zip(env.envs, observations, strict=True)
        ]
        observations = [result[0] for result in env.step(actions)]
        for obs in observations:
            lowest = min(lowest, *(float(o["self_unit"]["strength_frac"][0]) for o in obs.values()))
    assert lowest < 1.0
