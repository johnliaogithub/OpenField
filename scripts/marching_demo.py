"""M1 sanity check: build a Legion -> Cohort -> Centuries -> Soldiers tree,
issue a single MoveTo order to a Cohort, and render before/after frames.

Not a real scenario (no combat, no policies yet -- those land in M4/M5) --
this exists purely to visually confirm formation movement and order
propagation to the non-commanded Century echelon look sane. Run with:

    python scripts/marching_demo.py
"""

from __future__ import annotations

from pathlib import Path

from openfield import _openfield_core as core
from openfield.rendering.schematic_renderer import render_frame


def build_cohort(
    world: core.World, faction: int, century_count: int, soldiers_per_century: int
) -> int:
    soldier_class = world.register_soldier_class(core.SoldierClass())

    legion = world.add_unit(faction, core.Echelon.Legion, core.INVALID_UNIT)
    cohort = world.add_unit(faction, core.Echelon.Cohort, legion)
    world.set_formation(
        cohort,
        core.FormationType.Line,
        1,
        century_count,
        20.0,
        15.0,
        core.Vec2(0.0, 0.0),
        0.0,
    )

    century_files = max(1, soldiers_per_century // 8)
    cohort_formation = world.unit(cohort).formation
    for century_index in range(century_count):
        century_anchor = cohort_formation.slot_world_position(0, century_index)
        century = world.add_unit(faction, core.Echelon.Century, cohort)
        for _ in range(soldiers_per_century):
            world.add_soldier(century, century_anchor, 0.0, soldier_class)
        world.set_formation(
            century, core.FormationType.Line, 8, century_files, 1.2, 1.0, century_anchor, 0.0
        )
        world.snap_to_formation_slots(century)

    return cohort


def main() -> None:
    world = core.World(seed=1)
    faction = world.add_faction()
    cohort = build_cohort(world, faction, century_count=4, soldiers_per_century=80)
    world.set_commanded_echelons([core.Echelon.Legion, core.Echelon.Cohort])

    out_dir = Path(__file__).resolve().parent.parent / "docs" / "demo_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    render_frame(world).save(out_dir / "marching_before.png")

    order = core.UnitOrder()
    order.type = core.OrderType.MoveTo
    order.target_position = core.Vec2(60.0, 20.0)
    order.target_facing = 0.3

    step_input = core.UnitStepInput()
    step_input.unit = cohort
    step_input.own_order = order

    for _ in range(200):
        world.step([step_input], 0.2)

    render_frame(world).save(out_dir / "marching_after.png")
    print(f"Wrote frames to {out_dir}")
    print(f"tick={world.tick}, soldiers={len(world.soldiers())}")


if __name__ == "__main__":
    main()
