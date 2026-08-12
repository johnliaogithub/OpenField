"""Smoke tests for the pybind11 boundary itself (M1). Engine correctness
(formation math, order propagation, movement) is covered by the C++ Catch2
suite in engine/tests/ -- these just confirm nothing gets lost in translation
across the binding layer.
"""

from __future__ import annotations

from openfield import _openfield_core as core


def _build_single_soldier_cohort(world: core.World) -> tuple[int, int]:
    faction = world.add_faction()
    soldier_class_stats = core.SoldierClass()
    soldier_class_stats.base_speed = 2.0
    soldier_class_stats.max_hp = 100.0
    soldier_class = world.register_soldier_class(soldier_class_stats)

    legion = world.add_unit(faction, core.Echelon.Legion, core.INVALID_UNIT)
    cohort = world.add_unit(faction, core.Echelon.Cohort, legion)
    world.set_formation(cohort, core.FormationType.Line, 1, 1, 20.0, 15.0, core.Vec2(0.0, 0.0), 0.0)

    century = world.add_unit(faction, core.Echelon.Century, cohort)
    world.add_soldier(century, core.Vec2(0.0, 0.0), 0.0, soldier_class)
    world.set_formation(century, core.FormationType.Line, 1, 1, 1.2, 1.0, core.Vec2(0.0, 0.0), 0.0)

    return cohort, century


def test_world_reports_tick_count() -> None:
    world = core.World(seed=1)
    _build_single_soldier_cohort(world)
    assert world.tick == 0
    world.step([], 0.2)
    assert world.tick == 1


def test_cohort_move_order_advances_its_soldier() -> None:
    world = core.World(seed=1)
    cohort, _century = _build_single_soldier_cohort(world)
    world.set_commanded_echelons([core.Echelon.Legion, core.Echelon.Cohort])

    order = core.UnitOrder()
    order.type = core.OrderType.MoveTo
    order.target_position = core.Vec2(50.0, 0.0)

    step_input = core.UnitStepInput()
    step_input.unit = cohort
    step_input.own_order = order

    for _ in range(100):
        world.step([step_input], 0.2)

    soldier = world.soldiers()[0]
    assert soldier.position.x > 0.0
    assert soldier.state in (core.SoldierState.Advancing, core.SoldierState.Forming)


def test_received_order_can_differ_from_current_order() -> None:
    world = core.World(seed=1)
    cohort, _century = _build_single_soldier_cohort(world)
    legion = world.unit(cohort).parent
    world.set_commanded_echelons([core.Echelon.Legion, core.Echelon.Cohort])

    directive = core.UnitOrder()
    directive.type = core.OrderType.Engage

    disobedience = core.UnitOrder()
    disobedience.type = core.OrderType.Retreat

    legion_input = core.UnitStepInput()
    legion_input.unit = legion
    legion_input.child_directives = [(cohort, directive)]

    cohort_input = core.UnitStepInput()
    cohort_input.unit = cohort
    cohort_input.own_order = disobedience

    world.step([legion_input, cohort_input], 0.1)

    updated = world.unit(cohort)
    assert updated.received_order.type == core.OrderType.Engage
    assert updated.current_order.type == core.OrderType.Retreat
