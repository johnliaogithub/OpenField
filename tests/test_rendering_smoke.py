"""Renderer smoke tests. Not a golden-image comparison -- just confirms
render_frame doesn't crash on a real World (including one with combat
events and casualties) and produces a correctly-shaped image. Visual
correctness is a human-in-the-loop check (see scripts/run_battle.py), not
something a smoke test can verify.
"""

from __future__ import annotations

from openfield._openfield_core import Echelon
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.rendering.schematic_renderer import render_frame
from openfield.scenario import ScenarioSpec
from PIL import Image


def _battle_env() -> OpenFieldParallelEnv:
    scenario = ScenarioSpec(
        factions=2,
        cohorts_per_faction=2,
        centuries_per_cohort=1,
        soldiers_per_century=8,
        faction_names=("roman_legion", "tribal_warband"),
    )
    return OpenFieldParallelEnv(scenario=scenario, max_steps=15)


def _policies(env: OpenFieldParallelEnv) -> dict:
    policies = {}
    for agent in env.possible_agents:
        unit = env.world.unit(env.agent_to_unit[agent])
        if unit.echelon == Echelon.Legion:
            policies[agent] = GeneralPolicy()
        else:
            policies[agent] = CenturionPolicy(seed=deterministic_seed(agent))
    return policies


def test_render_frame_on_a_fresh_world_produces_the_requested_size() -> None:
    env = _battle_env()
    env.reset(seed=1)
    image = render_frame(env.world, width=400, height=300)
    assert isinstance(image, Image.Image)
    assert image.size == (400, 300)
    assert image.mode == "RGB"


def test_render_frame_survives_a_battle_with_casualties_and_events() -> None:
    env = _battle_env()
    observations, _infos = env.reset(seed=3)
    policies = _policies(env)

    for _ in range(15):
        if not env.agents:
            break
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, *_ = env.step(actions)

    image = render_frame(env.world)
    assert isinstance(image, Image.Image)


def test_view_filter_restricts_which_soldiers_are_drawn() -> None:
    env = _battle_env()
    env.reset(seed=1)
    far_away_center = (10_000.0, 10_000.0)
    image = render_frame(env.world, width=200, height=200, view_filter=(far_away_center, 5.0))
    # Nothing should be in range -- the whole frame should just be background.
    colors = image.getcolors(maxcolors=10)
    assert colors is not None
    assert len(colors) == 1
