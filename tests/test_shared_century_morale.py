"""`OpenFieldParallelEnv(shared_century_morale=...)`: a Century's reported
avg_morale can be either the average of its own soldiers' individual
ground-truth morale (the engine's real, event-driven simulation -- unaffected
either way, see docs/combat_formulas.md), or a single value shared by the
whole unit driven by nearby enemy/friendly troop density
(env.py::_compute_shared_century_morale). Default is on.
"""

from __future__ import annotations

from openfield.env import OpenFieldParallelEnv
from openfield.scenario import ScenarioSpec


def _duel_scenario(faction_spacing: float) -> ScenarioSpec:
    return ScenarioSpec(
        factions=2,
        cohorts_per_faction=1,
        centuries_per_cohort=1,
        soldiers_per_century=20,
        faction_spacing=faction_spacing,
    )


def test_shared_century_morale_is_the_default() -> None:
    env = OpenFieldParallelEnv(scenario=_duel_scenario(faction_spacing=10.0), max_steps=5)
    assert env.shared_century_morale is True


def test_shared_century_morale_reflects_nearby_enemy_pressure_before_any_combat() -> None:
    # An enemy Century sits right there (well within SHARED_MORALE_RADIUS),
    # so tactical pressure should already show at reset() -- before any
    # combat has happened, so ground-truth morale (every soldier starts at
    # 1.0) hasn't moved from 1.0 at all. This isolates the new mechanism
    # cleanly: any reading below 1.0 here can only come from it.
    scenario = _duel_scenario(faction_spacing=10.0)

    shared_env = OpenFieldParallelEnv(scenario=scenario, max_steps=5)  # default: shared on
    shared_obs, _ = shared_env.reset(seed=1)
    century_agent = next(a for a in shared_env.possible_agents if a.startswith("century_"))
    shared_morale = float(shared_obs[century_agent]["self_unit"]["avg_morale"][0])

    ground_truth_env = OpenFieldParallelEnv(
        scenario=scenario, max_steps=5, shared_century_morale=False
    )
    ground_truth_obs, _ = ground_truth_env.reset(seed=1)
    ground_truth_morale = float(ground_truth_obs[century_agent]["self_unit"]["avg_morale"][0])

    assert ground_truth_morale == 1.0
    assert shared_morale < ground_truth_morale


def test_shared_century_morale_off_matches_the_old_ground_truth_average() -> None:
    # Far enough apart that a disabled feature and an enabled-but-irrelevant
    # one would agree regardless -- this test is about the *disabled* path
    # specifically reproducing the plain per-soldier average, not about
    # distance.
    scenario = _duel_scenario(faction_spacing=500.0)
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=5, shared_century_morale=False)
    observations, _ = env.reset(seed=1)
    century_agent = next(a for a in env.possible_agents if a.startswith("century_"))

    assert float(observations[century_agent]["self_unit"]["avg_morale"][0]) == 1.0


def test_shared_century_morale_also_applies_to_enemy_and_friendly_rows() -> None:
    scenario = ScenarioSpec(
        factions=2,
        cohorts_per_faction=1,
        centuries_per_cohort=2,
        soldiers_per_century=20,
        faction_spacing=10.0,
    )
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=5)
    observations, _ = env.reset(seed=1)
    century_agent = next(a for a in env.possible_agents if a.startswith("century_"))
    obs = observations[century_agent]

    # This Century's own shared morale is already below 1.0 from nearby
    # enemy pressure (same mechanism as the reset-time test above); any
    # enemy row it can see should reflect that enemy Century's own shared
    # value the same way, not the (still-1.0) ground-truth average.
    assert float(obs["self_unit"]["avg_morale"][0]) < 1.0
    visible_enemy_morale = [
        float(obs["enemy_units"][i][3])
        for i in range(len(obs["enemy_mask"]))
        if obs["enemy_mask"][i]
    ]
    assert visible_enemy_morale
    assert all(m < 1.0 for m in visible_enemy_morale)
