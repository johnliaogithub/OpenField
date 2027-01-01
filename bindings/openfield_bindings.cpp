#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <stdexcept>
#include <thread>

#include "openfield/thread_pool.hpp"
#include "openfield/version.hpp"
#include "openfield/world.hpp"

namespace py = pybind11;
using namespace openfield;

namespace {

// Shared across all step_batch calls rather than one pool per call, so
// worker threads are created once, not per RL step. Sized off the machine's
// hardware concurrency, which is a reasonable default for CPU-bound World
// stepping -- see docs/architecture.md.
ThreadPool& sharedThreadPool() {
  const unsigned hardwareThreads = std::thread::hardware_concurrency();
  static ThreadPool pool(hardwareThreads > 0 ? hardwareThreads : 4);
  return pool;
}

}  // namespace

// This file is the only place C++ and Python meet. It stays a thin,
// mechanical translation layer -- simulation logic lives in engine/, decision
// logic (heuristic or, later, learned) lives in openfield/policies/. Getters
// that return Unit/Soldier data return copies (pybind11's default policy for
// reference-returning functions), not live references into World's internal
// vectors -- those vectors can reallocate on the next add_unit/add_soldier
// call, and a live reference held on the Python side would dangle.
PYBIND11_MODULE(_openfield_core, m) {
  m.doc() = "OpenField C++ simulation core";
  m.def("version", &openfield::version, "Version string of the compiled simulation core");

  m.attr("INVALID_UNIT") = kInvalidUnit;
  m.attr("INVALID_SOLDIER") = kInvalidSoldier;
  m.attr("INVALID_FACTION") = kInvalidFaction;

  // Steps `worlds[i]` with `ordersBatch[i]` for every i, in parallel across
  // a shared thread pool, releasing the GIL once for the whole batch. Safe
  // because every World is fully self-contained (no globals, no shared
  // state) -- but it's a usage contract, not something pybind11 enforces:
  // callers must not pass the same World twice in one batch, and nothing on
  // the Python side may touch any of these Worlds until this call returns.
  m.def(
      "step_batch",
      [](std::vector<World*> worlds, const std::vector<std::vector<UnitStepInput>>& ordersBatch, float dt) {
        if (worlds.size() != ordersBatch.size()) {
          throw std::invalid_argument("worlds and orders_batch must have the same length");
        }
        py::gil_scoped_release release;
        sharedThreadPool().parallelFor(worlds.size(),
                                        [&](size_t i) { worlds[i]->step(ordersBatch[i], dt); });
      },
      py::arg("worlds"), py::arg("orders_batch"), py::arg("dt"));

  py::class_<Vec2>(m, "Vec2")
      .def(py::init<>())
      .def(py::init<float, float>(), py::arg("x"), py::arg("y"))
      .def_readwrite("x", &Vec2::x)
      .def_readwrite("y", &Vec2::y)
      .def("__repr__", [](const Vec2& v) { return "Vec2(" + std::to_string(v.x) + ", " + std::to_string(v.y) + ")"; });

  py::enum_<Echelon>(m, "Echelon")
      .value("Legion", Echelon::Legion)
      .value("Cohort", Echelon::Cohort)
      .value("Century", Echelon::Century);

  py::enum_<OrderType>(m, "OrderType")
      .value("Hold", OrderType::Hold)
      .value("MoveTo", OrderType::MoveTo)
      .value("ChangeFormation", OrderType::ChangeFormation)
      .value("Engage", OrderType::Engage)
      .value("Retreat", OrderType::Retreat)
      .value("Face", OrderType::Face);

  py::enum_<FormationType>(m, "FormationType")
      .value("Line", FormationType::Line)
      .value("Column", FormationType::Column)
      .value("Testudo", FormationType::Testudo);

  py::enum_<SoldierState>(m, "SoldierState")
      .value("Forming", SoldierState::Forming)
      .value("Advancing", SoldierState::Advancing)
      .value("Throwing", SoldierState::Throwing)
      .value("Melee", SoldierState::Melee)
      .value("Routing", SoldierState::Routing)
      .value("Dead", SoldierState::Dead);

  py::enum_<UnitState>(m, "UnitState")
      .value("Idle", UnitState::Idle)
      .value("MovingToPosition", UnitState::MovingToPosition)
      .value("Forming", UnitState::Forming)
      .value("Engaging", UnitState::Engaging)
      .value("Routing", UnitState::Routing)
      .value("Broken", UnitState::Broken);

  py::class_<UnitOrder>(m, "UnitOrder")
      .def(py::init<>())
      .def_readwrite("type", &UnitOrder::type)
      .def_readwrite("target_position", &UnitOrder::targetPosition)
      .def_readwrite("target_facing", &UnitOrder::targetFacing)
      .def_readwrite("formation_type", &UnitOrder::formationType)
      .def_readwrite("engage_target", &UnitOrder::engageTarget)
      .def_readwrite("aggression", &UnitOrder::aggression);

  py::class_<Formation>(m, "Formation")
      .def_readonly("type", &Formation::type)
      .def_readonly("ranks", &Formation::ranks)
      .def_readonly("files", &Formation::files)
      .def_readonly("rank_spacing", &Formation::rankSpacing)
      .def_readonly("file_spacing", &Formation::fileSpacing)
      .def_readonly("anchor", &Formation::anchor)
      .def_readonly("facing", &Formation::facing)
      .def("slot_world_position", &Formation::slotWorldPosition, py::arg("rank"), py::arg("file"))
      .def("integrity", &Formation::integrity);

  py::class_<Soldier>(m, "Soldier")
      .def_readonly("id", &Soldier::id)
      .def_readonly("parent_unit", &Soldier::parentUnit)
      .def_readonly("rank", &Soldier::rank)
      .def_readonly("file", &Soldier::file)
      .def_readonly("position", &Soldier::position)
      .def_readonly("facing", &Soldier::facing)
      .def_readonly("hp", &Soldier::hp)
      .def_readonly("max_hp", &Soldier::maxHp)
      .def_readonly("fatigue", &Soldier::fatigue)
      .def_readonly("morale", &Soldier::morale)
      .def_readonly("state", &Soldier::state)
      .def_readonly("target_id", &Soldier::targetId);

  py::class_<Unit>(m, "Unit")
      .def_readonly("id", &Unit::id)
      .def_readonly("faction_id", &Unit::factionId)
      .def_readonly("echelon", &Unit::echelon)
      .def_readonly("parent", &Unit::parent)
      .def_readonly("children", &Unit::children)
      .def_readonly("soldiers", &Unit::soldiers)
      .def_readonly("formation", &Unit::formation)
      .def_readonly("state", &Unit::state)
      .def_readonly("received_order", &Unit::receivedOrder)
      .def_readonly("current_order", &Unit::currentOrder);

  py::class_<Faction>(m, "Faction")
      .def_readonly("id", &Faction::id)
      .def_readonly("top_unit", &Faction::topUnit);

  m.attr("PURSUE_AGGRESSION") = kPursueAggression;

  py::class_<SoldierClass>(m, "SoldierClass")
      .def(py::init<>())
      .def_readwrite("base_speed", &SoldierClass::baseSpeed)
      .def_readwrite("max_hp", &SoldierClass::maxHp)
      .def_readwrite("melee_range", &SoldierClass::meleeRange)
      .def_readwrite("melee_damage", &SoldierClass::meleeDamage)
      .def_readwrite("melee_cooldown", &SoldierClass::meleeCooldown)
      .def_readwrite("has_missile", &SoldierClass::hasMissile)
      .def_readwrite("missile_range", &SoldierClass::missileRange)
      .def_readwrite("missile_damage", &SoldierClass::missileDamage)
      .def_readwrite("skill", &SoldierClass::skill)
      .def_readwrite("armor_reduction", &SoldierClass::armorReduction)
      .def_readwrite("shield_block", &SoldierClass::shieldBlock)
      .def_readwrite("morale_fragility", &SoldierClass::moraleFragility)
      .def_readwrite("charge_distance", &SoldierClass::chargeDistance)
      .def_readwrite("charge_speed", &SoldierClass::chargeSpeed)
      .def_readwrite("charge_impact", &SoldierClass::chargeImpact)
      .def_readwrite("loose_reach", &SoldierClass::looseReach);

  py::class_<CombatEvent>(m, "CombatEvent")
      .def_readonly("attacker", &CombatEvent::attacker)
      .def_readonly("defender", &CombatEvent::defender)
      .def_readonly("damage", &CombatEvent::damage)
      .def_readonly("was_kill", &CombatEvent::wasKill)
      .def_readonly("was_pilum", &CombatEvent::wasPilum)
      .def_readonly("was_flank", &CombatEvent::wasFlank);

  py::class_<UnitStepInput>(m, "UnitStepInput")
      .def(py::init<>())
      .def_readwrite("unit", &UnitStepInput::unit)
      .def_readwrite("own_order", &UnitStepInput::ownOrder)
      .def_readwrite("child_directives", &UnitStepInput::childDirectives);

  py::class_<World>(m, "World")
      .def(py::init<uint64_t>(), py::arg("seed"))
      .def("add_faction", &World::addFaction)
      .def("add_unit", &World::addUnit, py::arg("faction_id"), py::arg("echelon"), py::arg("parent"))
      .def("add_soldier", &World::addSoldier, py::arg("century_unit"), py::arg("position"), py::arg("facing"),
           py::arg("soldier_class_id") = 0)
      .def("register_soldier_class", &World::registerSoldierClass, py::arg("soldier_class"))
      .def("set_formation", &World::setFormation, py::arg("unit_id"), py::arg("type"), py::arg("ranks"),
           py::arg("files"), py::arg("rank_spacing"), py::arg("file_spacing"), py::arg("anchor"), py::arg("facing"))
      .def("snap_to_formation_slots", &World::snapToFormationSlots, py::arg("unit_id"))
      .def("set_commanded_echelons", &World::setCommandedEchelons, py::arg("echelons"))
      .def("is_commanded", &World::isCommanded, py::arg("echelon"))
      .def("step", &World::step, py::arg("inputs"), py::arg("dt"), py::call_guard<py::gil_scoped_release>())
      .def("unit", &World::unit, py::arg("id"))
      .def("soldier", &World::soldier, py::arg("id"))
      .def("units", &World::units)
      .def("soldiers", &World::soldiers)
      // Every soldier as one float32 row [x, y, state, morale, fatigue,
      // parent_unit, facing], indexed by soldier id. One bulk copy instead of a
      // pybind11 call per soldier per field, which is what dominated both
      // observation building and drawing.
      .def("soldier_table",
           [](const World& world) {
             const auto& soldiers = world.soldiers();
             py::array_t<float> table({static_cast<py::ssize_t>(soldiers.size()), static_cast<py::ssize_t>(8)});
             auto rows = table.mutable_unchecked<2>();
             for (py::ssize_t i = 0; i < rows.shape(0); ++i) {
               const Soldier& soldier = soldiers[static_cast<size_t>(i)];
               rows(i, 0) = soldier.position.x;
               rows(i, 1) = soldier.position.y;
               rows(i, 2) = static_cast<float>(soldier.state);
               rows(i, 3) = soldier.morale;
               rows(i, 4) = soldier.fatigue;
               rows(i, 5) = static_cast<float>(soldier.parentUnit);
               rows(i, 6) = soldier.facing;
               rows(i, 7) = soldier.rallyTime > 0.0f ? 1.0f : 0.0f;
             }
             return table;
           })
      .def("factions", &World::factions)
      .def("events", &World::events)
      .def_property_readonly("tick", &World::tick);
}
