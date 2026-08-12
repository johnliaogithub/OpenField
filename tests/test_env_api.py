"""The agent-facing API boundary. Engine correctness is covered by the C++
suite (engine/tests/); these tests only prove the Python wrapper's contract
holds -- gym space shapes match what actions/observations actually look
like, and a full episode can be driven end-to-end through env.step() by a
policy with no idea whether it's heuristic or, later, learned.
"""

from __future__ import annotations

from openfield.env import OpenFieldParallelEnv
from openfield.policies.random_policy import RandomPolicy
from openfield.scenario import ScenarioSpec


def _small_env(max_steps: int = 5) -> OpenFieldParallelEnv:
    scenario = ScenarioSpec(
        factions=2, cohorts_per_faction=2, centuries_per_cohort=1, soldiers_per_century=4
    )
    return OpenFieldParallelEnv(scenario=scenario, max_steps=max_steps)


def test_possible_agents_cover_every_commanded_unit() -> None:
    env = _small_env()
    # 2 factions * (1 legion + 2 centuries) = 6 agents. Cohort is a
    # non-commanded pass-through in v1 and has no agent of its own.
    assert len(env.possible_agents) == 6
    assert sum(1 for a in env.possible_agents if a.startswith("legion_")) == 2
    assert sum(1 for a in env.possible_agents if a.startswith("century_")) == 4
    assert not any(a.startswith("cohort_") for a in env.possible_agents)


def test_reset_returns_observations_matching_the_declared_space_for_every_agent() -> None:
    env = _small_env()
    observations, infos = env.reset(seed=1)

    assert set(observations) == set(env.possible_agents)
    assert set(infos) == set(env.possible_agents)
    for agent, obs in observations.items():
        assert env.observation_space(agent).contains(obs)


def test_action_space_shape_differs_by_echelon() -> None:
    env = _small_env()
    legion_agent = next(a for a in env.possible_agents if a.startswith("legion_"))
    century_agent = next(a for a in env.possible_agents if a.startswith("century_"))

    # Legion (General) is a free-text language order; Century (Centurion) is
    # the precise structured order -- see docs/architecture.md.
    from gymnasium.spaces import Text

    assert isinstance(env.action_space(legion_agent), Text)
    assert "order_type" in env.action_space(century_agent).spaces


def test_random_policy_can_drive_a_full_episode_through_the_real_step_api() -> None:
    env = _small_env(max_steps=5)
    observations, _infos = env.reset(seed=7)
    policies = {
        agent: RandomPolicy(env.action_space(agent), seed=i)
        for i, agent in enumerate(env.possible_agents)
    }

    steps_taken = 0
    while env.agents and steps_taken < 10:
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, rewards, terminations, truncations, infos = env.step(actions)

        assert set(rewards) == set(actions)
        assert set(terminations) == set(actions)
        assert set(truncations) == set(actions)
        assert all(isinstance(r, float) for r in rewards.values())
        steps_taken += 1

    assert (
        steps_taken == 5
    )  # truncated by max_steps; no early termination expected from random wandering
    assert env.agents == []
