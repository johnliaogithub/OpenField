"""A Roman Legion vs Tribal Warband battle, both sides using real data-driven
heuristic policies (openfield/config/factions/*.yaml), driven entirely
through the real env.step(actions) interface. Generals emit free-text
orders; Centurions translate them into precise structured orders once close
enough to engage. Writes an animated GIF of the whole battle plus
before/after stills, or pass --live for an interactive pygame window
(zoom/pan). Run with:

    python scripts/run_battle.py
    python scripts/run_battle.py --live
"""

from __future__ import annotations

import argparse
from pathlib import Path

from openfield._openfield_core import Echelon, SoldierState
from openfield.agents import deterministic_seed
from openfield.env import OpenFieldParallelEnv
from openfield.policies.heuristic.century_fsm import CenturionPolicy
from openfield.policies.heuristic.legion_fsm import GeneralPolicy
from openfield.rendering.schematic_renderer import render_frame
from openfield.scenario import ScenarioSpec, resolve_faction_configs

CAMERA_MARGIN_M = 60.0  # generous room for routing soldiers to flee into frame
GIF_FRAME_DURATION_MS = 120


def build_scenario(args: argparse.Namespace) -> ScenarioSpec:
    return ScenarioSpec(
        factions=2,
        cohorts_per_faction=args.cohorts_per_faction,
        centuries_per_cohort=args.centuries_per_cohort,
        soldiers_per_century=args.soldiers_per_century,
        faction_names=tuple(args.faction_names),
        faction_spacing=args.faction_spacing,
    )


def build_policies(env: OpenFieldParallelEnv, spec: ScenarioSpec) -> dict:
    configs = resolve_faction_configs(spec)
    policies = {}
    for agent in env.possible_agents:
        unit = env.world.unit(env.agent_to_unit[agent])
        config = configs[unit.faction_id % len(configs)]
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


def _fixed_camera(
    world, width: int, height: int, margin_m: float
) -> tuple[tuple[float, float], float]:
    """A single origin/scale computed from the starting deployment, held
    fixed for every frame of the GIF -- an auto-fit-per-frame camera would
    zoom and pan every step as soldiers move and die, which reads as jittery
    rather than informative."""
    positions = [s.position for s in world.soldiers()]
    min_x = min(p.x for p in positions) - margin_m
    max_x = max(p.x for p in positions) + margin_m
    min_y = min(p.y for p in positions) - margin_m
    max_y = max(p.y for p in positions) + margin_m
    origin = ((min_x + max_x) / 2, (min_y + max_y) / 2)
    scale = max((max_x - min_x) / width, (max_y - min_y) / height)
    return origin, scale


def _print_summary(env: OpenFieldParallelEnv, steps: int, faction_names: tuple[str, ...]) -> None:
    total_by_faction: dict[int, int] = {}
    living_by_faction: dict[int, int] = {}
    for soldier in env.world.soldiers():
        faction_id = env.world.unit(soldier.parent_unit).faction_id
        total_by_faction[faction_id] = total_by_faction.get(faction_id, 0) + 1
        if soldier.state != SoldierState.Dead:
            living_by_faction[faction_id] = living_by_faction.get(faction_id, 0) + 1

    print(f"Battle ended after {steps} steps ({env.world.tick * env.dt:.1f}s sim time)")
    survivors = ", ".join(
        f"{name} ({faction_id}): {living_by_faction.get(faction_id, 0)}/"
        f"{total_by_faction.get(faction_id, 0)}"
        for faction_id, name in enumerate(faction_names)
    )
    print(f"Survivors -- {survivors}")


def run_gif(env: OpenFieldParallelEnv, policies: dict, faction_names: tuple[str, ...]) -> None:
    observations, _infos = env.reset(seed=1)

    out_dir = Path(__file__).resolve().parent.parent / "docs" / "demo_output"
    out_dir.mkdir(parents=True, exist_ok=True)

    width, height = 800, 600
    origin, scale = _fixed_camera(env.world, width, height, CAMERA_MARGIN_M)
    render_kwargs = {"width": width, "height": height, "origin": origin, "meters_per_pixel": scale}

    frames = [render_frame(env.world, **render_kwargs)]
    steps = 0
    while env.agents:
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, _rewards, _terminations, _truncations, _infos = env.step(actions)
        steps += 1
        frames.append(render_frame(env.world, events=env.last_step_events, **render_kwargs))

    frames[0].save(
        out_dir / "battle.gif",
        save_all=True,
        append_images=frames[1:],
        duration=GIF_FRAME_DURATION_MS,
        loop=0,
    )
    frames[0].save(out_dir / "battle_before.png")
    frames[-1].save(out_dir / "battle_after.png")

    _print_summary(env, steps, faction_names)
    print(f"Wrote {len(frames)}-frame battle.gif and before/after stills to {out_dir}")


def run_live(env: OpenFieldParallelEnv, policies: dict, faction_names: tuple[str, ...]) -> None:
    from openfield.rendering.live_viewer import LiveViewer

    observations, _infos = env.reset(seed=1)
    viewer = LiveViewer(
        env.world,
        faction_names=list(faction_names),
        dt=env.dt,
        ticks_per_step=env.ticks_per_step,
    )
    steps = 0

    def advance() -> tuple[bool, list]:
        nonlocal observations, steps
        if not env.agents:
            return False, []
        actions = {agent: policies[agent].act(agent, observations[agent]) for agent in env.agents}
        observations, _rewards, _terminations, _truncations, _infos = env.step(actions)
        steps += 1
        return True, env.last_step_events

    viewer.run(advance)
    _print_summary(env, steps, faction_names)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="open an interactive pygame window instead of writing a GIF",
    )
    parser.add_argument("--cohorts-per-faction", type=int, default=3)
    parser.add_argument("--centuries-per-cohort", type=int, default=2)
    parser.add_argument(
        "--soldiers-per-century", type=int, default=80
    )  # a real Roman century was ~80 men, not a round number
    parser.add_argument(
        "--faction-names",
        nargs=2,
        default=("roman_legion", "tribal_warband"),
        metavar=("SIDE_A", "SIDE_B"),
        help="two openfield/config/factions/*.yaml names, e.g. roman_legion roman_legion",
    )
    parser.add_argument(
        "--faction-spacing",
        type=float,
        default=80.0,
        help="meters between the two Legions' starting anchors -- widen this for large "
        "armies (a wide Legion line needs more room, or the two sides start overlapping)",
    )
    parser.add_argument("--max-steps", type=int, default=150)
    args = parser.parse_args()

    scenario = build_scenario(args)
    env = OpenFieldParallelEnv(scenario=scenario, max_steps=args.max_steps)
    policies = build_policies(env, scenario)
    for policy in policies.values():
        policy.reset()

    if args.live:
        run_live(env, policies, scenario.faction_names)
    else:
        run_gif(env, policies, scenario.faction_names)


if __name__ == "__main__":
    main()
