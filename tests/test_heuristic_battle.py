"""The heuristic Legion (General, text orders) / Century (Centurion,
structured orders) FSMs produce valid actions and can drive a real battle
end-to-end through env.step() -- the same interface a learned policy will
use later. See openfield/policies/heuristic/.
"""

from __future__ import annotations

from openfield._openfield_core import Echelon, OrderType
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.policies.random_policy import RandomPolicy
from openfield.scenario import ScenarioSpec


def _build_env_and_policies(max_steps: int = 20) -> tuple[OpenFieldParallelEnv, dict]:
    scenario = ScenarioSpec(
        factions=2, cohorts_per_faction=2, centuries_per_cohort=1, soldiers_per_century=6
    )
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=max_steps)
    policies = {}
    for agent in env.possible_agents:
        unit = env.world.unit(env.agent_to_unit[agent])
        if unit.echelon == Echelon.Legion:
            policies[agent] = GeneralPolicy()
        else:
            policies[agent] = CenturionPolicy(seed=deterministic_seed(agent))
    return env, policies


def test_heuristic_actions_match_the_declared_action_space() -> None:
    env, policies = _build_env_and_policies()
    observations, _infos = env.reset(seed=3)
    for agent in env.agents:
        action = policies[agent].act(agent, observations[agent])
        assert env.action_space(agent).contains(action)


def test_heuristic_vs_heuristic_battle_runs_to_completion_through_env_step() -> None:
    env, policies = _build_env_and_policies(max_steps=20)
    observations, _infos = env.reset(seed=3)

    steps = 0
    while env.agents and steps < 20:
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, _rewards, _terminations, _truncations, _infos = env.step(actions)
        steps += 1

    assert steps > 0
    assert env.agents == []  # ended via termination (wipeout) or truncation (max_steps)


def _single_century_setup() -> tuple[OpenFieldParallelEnv, dict, str, str]:
    scenario = ScenarioSpec(
        factions=2, cohorts_per_faction=1, centuries_per_cohort=1, soldiers_per_century=6
    )
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=10)
    observations, _infos = env.reset(seed=2)
    legion_agent = next(a for a in env.possible_agents if a.startswith("legion_0_"))
    century_agent = next(a for a in env.possible_agents if a.startswith("century_0_"))
    return env, observations, legion_agent, century_agent


def test_a_disloyal_centurion_holds_instead_of_following_the_generals_message() -> None:
    env, observations, legion_agent, century_agent = _single_century_setup()
    general = GeneralPolicy()
    disloyal_centurion = CenturionPolicy(loyalty=0.0, seed=1)  # never complies

    actions = {legion_agent: general.act(legion_agent, observations[legion_agent])}
    actions[century_agent] = disloyal_centurion.act(century_agent, observations[century_agent])
    for agent in env.agents:
        if agent not in actions:
            actions[agent] = RandomPolicy(env.action_space(agent), seed=0).act(
                agent, observations[agent]
            )

    observations, *_ = env.step(actions)

    # The General should have ordered an advance...
    assert "advance" in observations[century_agent]["general_message"].lower()
    # ...but a zero-loyalty centurion holds instead of complying.
    next_action = disloyal_centurion.act(century_agent, observations[century_agent])
    assert next_action["order_type"] == int(OrderType.Hold)


def test_a_fully_loyal_centurion_advances_toward_the_enemy_while_out_of_range() -> None:
    env, observations, legion_agent, century_agent = _single_century_setup()
    general = GeneralPolicy()
    loyal_centurion = CenturionPolicy(loyalty=1.0, seed=1)  # always complies while healthy

    actions = {legion_agent: general.act(legion_agent, observations[legion_agent])}
    actions[century_agent] = loyal_centurion.act(century_agent, observations[century_agent])
    for agent in env.agents:
        if agent not in actions:
            actions[agent] = RandomPolicy(env.action_space(agent), seed=0).act(
                agent, observations[agent]
            )

    observations, *_ = env.step(actions)

    assert "advance" in observations[century_agent]["general_message"].lower()
    # Factions start ~80m apart; one step of movement isn't enough to close
    # to engage_distance, so it should still be marching, not yet Engage.
    next_action = loyal_centurion.act(century_agent, observations[century_agent])
    assert next_action["order_type"] == int(OrderType.MoveTo)
