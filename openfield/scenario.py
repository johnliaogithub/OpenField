"""Scenario builder: turns a ScenarioSpec into a World plus an agent_id ->
unit_id mapping covering every commanded echelon.

v1 commands Legion (General, language orders) and Century (Centurion, the
precise code-based order) -- Cohort is a pass-through organizational layer
with no agent of its own, auto-deriving its position from the Legion's own
formation the same way Century auto-derives from Cohort's. See
docs/architecture.md.

`faction_names` pulls real data-driven configs (openfield/config/factions/
*.yaml, via openfield/factions.py); leaving it unset falls back to a plain
default SoldierClass per faction.
"""

from __future__ import annotations

from dataclasses import dataclass

from openfield import _openfield_core as core
from openfield.agents import make_agent_id
from openfield.factions import FactionConfig, load_named_faction

COMMANDED_ECHELONS = [core.Echelon.Legion, core.Echelon.Century]


@dataclass(frozen=True)
class ScenarioSpec:
    factions: int = 2
    cohorts_per_faction: int | tuple[int, ...] = 2  # the same for all, or one number each
    centuries_per_cohort: int | tuple[int, ...] = 2
    soldiers_per_century: int = 8
    faction_spacing: float = 80.0  # meters between each faction's starting Legion anchor
    seed: int = 0
    faction_names: tuple[str, ...] | None = None  # e.g. ("roman_legion", "tribal_warband")
    # Also give each Cohort its own agent (`cohort_<faction>_<index>`), so an
    # officer can command it. Off by default: Cohort is then a pass-through.
    command_cohorts: bool = False
    # Where each faction's Cohorts start, as (x, y), instead of in a line. None
    # for a faction keeps the line.
    cohort_spots: tuple[tuple[tuple[float, float], ...] | None, ...] | None = None


def resolve_faction_configs(spec: ScenarioSpec) -> list[FactionConfig]:
    if spec.faction_names is not None:
        return [load_named_faction(name) for name in spec.faction_names]
    return [FactionConfig(name=f"faction_{i}") for i in range(spec.factions)]


def _for_faction(count: int | tuple[int, ...], faction_index: int) -> int:
    return count if isinstance(count, int) else count[faction_index]


def build_world(spec: ScenarioSpec) -> tuple[core.World, dict[str, int]]:
    """Builds a symmetric multi-faction battle and returns (world, agent_id
    -> unit_id) covering every commanded echelon (Legion and Century)."""
    world = core.World(spec.seed)
    faction_configs = resolve_faction_configs(spec)
    agent_to_unit: dict[str, int] = {}

    for faction_index in range(spec.factions):
        config = faction_configs[faction_index % len(faction_configs)]
        cohorts = _for_faction(spec.cohorts_per_faction, faction_index)
        centuries = _for_faction(spec.centuries_per_cohort, faction_index)
        soldier_class = world.register_soldier_class(config.soldier_class.to_engine())

        faction = world.add_faction()
        facing = 0.0 if faction_index == 0 else 3.14159265
        legion_anchor = core.Vec2(faction_index * spec.faction_spacing, 0.0)

        legion = world.add_unit(faction, core.Echelon.Legion, core.INVALID_UNIT)
        agent_to_unit[make_agent_id(core.Echelon.Legion, faction_index, 0)] = legion
        world.set_formation(
            legion,
            core.FormationType.Line,
            1,
            cohorts,
            config.formation.legion_rank_spacing,
            config.formation.legion_file_spacing,
            legion_anchor,
            facing,
        )
        # Read back so each Cohort spawns at its actual slot within the
        # Legion's Line layout, rather than every Cohort (and everything
        # under it) stacking on top of legion_anchor.
        legion_formation = world.unit(legion).formation

        century_index = 0
        for cohort_index in range(cohorts):
            spots = spec.cohort_spots[faction_index] if spec.cohort_spots else None
            cohort_anchor = (
                core.Vec2(*spots[cohort_index])
                if spots
                else legion_formation.slot_world_position(0, cohort_index)
            )
            cohort = world.add_unit(faction, core.Echelon.Cohort, legion)
            if spec.command_cohorts:
                agent_to_unit[make_agent_id(core.Echelon.Cohort, faction_index, cohort_index)] = (
                    cohort
                )
            world.set_formation(
                cohort,
                core.FormationType.Line,
                1,
                centuries,
                config.formation.cohort_rank_spacing,
                config.formation.cohort_file_spacing,
                cohort_anchor,
                facing,
            )
            cohort_formation = world.unit(cohort).formation

            for local_index in range(centuries):
                century_anchor = cohort_formation.slot_world_position(0, local_index)
                century = world.add_unit(faction, core.Echelon.Century, cohort)
                agent_to_unit[make_agent_id(core.Echelon.Century, faction_index, century_index)] = (
                    century
                )
                century_index += 1

                for _ in range(spec.soldiers_per_century):
                    world.add_soldier(century, century_anchor, facing, soldier_class)
                century_files = max(1, spec.soldiers_per_century // config.formation.century_ranks)
                world.set_formation(
                    century,
                    core.FormationType.Line,
                    config.formation.century_ranks,
                    century_files,
                    config.formation.century_rank_spacing,
                    config.formation.century_file_spacing,
                    century_anchor,
                    facing,
                )
                world.snap_to_formation_slots(century)

    world.set_commanded_echelons(
        COMMANDED_ECHELONS + ([core.Echelon.Cohort] if spec.command_cohorts else [])
    )
    return world, agent_to_unit
