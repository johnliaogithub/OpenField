"""Data-driven faction configs. Covers the YAML -> FactionConfig -> engine
SoldierClass round trip, and a Roman-vs-Warband battle sanity check (runs to
completion, no NaNs, plausible casualties) -- not a hardcoded win assertion,
since these are placeholder stats, not balanced ones.
"""

from __future__ import annotations

import math

from openfield._openfield_core import Echelon, SoldierState
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.factions import FactionConfig, load_named_faction
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.scenario import ScenarioSpec, resolve_faction_configs


def test_roman_and_warband_configs_load_with_expected_shape() -> None:
    roman = load_named_faction("roman_legion")
    warband = load_named_faction("tribal_warband")

    assert roman.name == "roman_legion"
    assert warband.name == "tribal_warband"
    assert roman.soldier_class.has_missile is True
    assert warband.soldier_class.has_missile is False
    # Warband is meant to break faster and disobey more often than Rome.
    assert warband.soldier_class.morale_fragility > roman.soldier_class.morale_fragility
    assert warband.policy.loyalty < roman.policy.loyalty


def test_soldier_class_config_round_trips_into_the_engine_type() -> None:
    config = load_named_faction("roman_legion")
    engine_class = config.soldier_class.to_engine()

    assert math.isclose(engine_class.base_speed, config.soldier_class.base_speed, rel_tol=1e-6)
    assert math.isclose(engine_class.melee_damage, config.soldier_class.melee_damage, rel_tol=1e-6)
    assert math.isclose(
        engine_class.morale_fragility, config.soldier_class.morale_fragility, rel_tol=1e-6
    )
    assert engine_class.has_missile == config.soldier_class.has_missile


def test_resolve_faction_configs_falls_back_to_generic_defaults_when_unset() -> None:
    spec = ScenarioSpec(factions=3)
    configs = resolve_faction_configs(spec)
    assert len(configs) == 3
    assert all(isinstance(c, FactionConfig) for c in configs)
    assert [c.name for c in configs] == ["faction_0", "faction_1", "faction_2"]


def test_roman_vs_warband_battle_runs_to_completion_with_plausible_casualties() -> None:
    scenario = ScenarioSpec(
        factions=2,
        cohorts_per_faction=2,
        centuries_per_cohort=1,
        soldiers_per_century=10,
        faction_names=("roman_legion", "tribal_warband"),
    )
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=120)
    observations, _infos = env.reset(seed=4)

    configs = resolve_faction_configs(scenario)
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

    total_soldiers = len(env.world.soldiers())
    steps = 0
    while env.agents and steps < 120:
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, rewards, terminations, truncations, infos = env.step(actions)
        steps += 1
        for reward in rewards.values():
            assert math.isfinite(reward)

    assert steps > 0
    for soldier in env.world.soldiers():
        assert math.isfinite(soldier.position.x)
        assert math.isfinite(soldier.position.y)
        assert math.isfinite(soldier.hp)
        assert 0.0 <= soldier.morale <= 1.0

    living = sum(1 for s in env.world.soldiers() if s.state != SoldierState.Dead)
    assert living < total_soldiers  # some fighting actually happened
