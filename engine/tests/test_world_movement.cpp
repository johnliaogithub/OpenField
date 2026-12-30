#include <algorithm>

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include "openfield/world.hpp"

using namespace openfield;
using Catch::Approx;

namespace {

constexpr float kPi = 3.14159265358979323846f;

// One Legion -> one Cohort -> `centuryCount` Centuries -> `soldiersPerCentury`
// soldiers each, all starting at the origin.
UnitId buildOneCohortScenario(World& world, FactionId faction, int centuryCount, int soldiersPerCentury) {
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});

  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort = world.addUnit(faction, Echelon::Cohort, legion);
  world.setFormation(cohort, FormationType::Line, /*ranks=*/1, /*files=*/centuryCount, /*rankSpacing=*/20.0f,
                      /*fileSpacing=*/15.0f, Vec2{0.0f, 0.0f}, 0.0f);

  const int centuryFiles = std::max(1, soldiersPerCentury / 8);
  for (int c = 0; c < centuryCount; ++c) {
    const UnitId century = world.addUnit(faction, Echelon::Century, cohort);
    for (int s = 0; s < soldiersPerCentury; ++s) {
      world.addSoldier(century, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);
    }
    world.setFormation(century, FormationType::Line, /*ranks=*/8, centuryFiles, /*rankSpacing=*/1.2f,
                        /*fileSpacing=*/1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  }
  return cohort;
}

}  // namespace

TEST_CASE("soldiers converge on their formation slot and settle", "[world][movement]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const UnitId cohort = buildOneCohortScenario(world, faction, /*centuryCount=*/2, /*soldiersPerCentury=*/8);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder advance;
  advance.type = OrderType::MoveTo;
  advance.targetPosition = {20.0f, 0.0f};

  UnitStepInput input;
  input.unit = cohort;
  input.ownOrder = advance;

  for (int i = 0; i < 150; ++i) {
    world.step({input}, 0.2f);
  }

  for (const Soldier& soldier : world.soldiers()) {
    const Unit& century = world.unit(soldier.parentUnit);
    const Vec2 expected = century.currentOrder.targetPosition + rotate(century.formation.slotOffset(soldier.rank, soldier.file),
                                                                         century.currentOrder.targetFacing);
    CHECK((soldier.position - expected).length() < 0.2f);
    CHECK(soldier.state == SoldierState::Forming);
  }
}

TEST_CASE("a soldier covers exactly speed*dt toward a distant target in one tick", "[world][movement]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  // A single soldier: with more than one, all starting coincident (as
  // buildOneCohortScenario does), stepSeparation would also nudge them this
  // same tick, which is correct behavior but not what this test measures.
  const UnitId cohort = buildOneCohortScenario(world, faction, /*centuryCount=*/1, /*soldiersPerCentury=*/1);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder advance;
  advance.type = OrderType::MoveTo;
  advance.targetPosition = {1000.0f, 0.0f};

  UnitStepInput input;
  input.unit = cohort;
  input.ownOrder = advance;

  world.step({input}, 0.2f);

  const Soldier& soldier = world.soldiers().front();
  const float expectedSpeed = 2.0f /*baseSpeed*/ * 1.0f /*Line multiplier*/ * 1.0f /*fresh*/ * 1.0f /*terrain*/;
  CHECK(soldier.position.length() == Approx(expectedSpeed * 0.2f).margin(1e-4f));
  CHECK(soldier.state == SoldierState::Advancing);
}

TEST_CASE(
    "a coordinated formation stays cohesive while marching, not stretching into a teardrop",
    "[world][movement]") {
  // A single 8-deep, 1-file column (soldiersPerCentury=8 -> centuryFiles=1
  // in buildOneCohortScenario) marching a long, uninterrupted distance.
  // Front (rank 0) has essentially nothing ahead of it and always moved at
  // full speed; before excluding a soldier's own Century from
  // crowdDragMultiplier, every rank behind it counted its own file-mate one
  // rank ahead as a "blocker" purely by standing in formation, dragging
  // every rank progressively further behind the one in front of it as the
  // whole column marched -- a real, measured, unbounded stretch, not a
  // one-off jostle.
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const UnitId cohort = buildOneCohortScenario(world, faction, /*centuryCount=*/1, /*soldiersPerCentury=*/8);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder advance;
  advance.type = OrderType::MoveTo;
  advance.targetPosition = {200.0f, 0.0f};  // far enough to still be marching after many ticks, not settled

  UnitStepInput input;
  input.unit = cohort;
  input.ownOrder = advance;

  const Soldier& front = world.soldier(0);  // rank 0, file 0
  const Soldier& rear = world.soldier(7);   // rank 7, same file

  for (int i = 0; i < 60; ++i) {
    world.step({input}, 0.2f);
  }

  // Nominal formation depth is 7 ranks * 1.2m rank spacing = 8.4m -- the gap
  // should stay close to that, not keep growing the longer the march goes on.
  const float gap = front.position.x - rear.position.x;
  CHECK(gap < 10.0f);
}

TEST_CASE("a non-commanded Century's order is derived from its Cohort, not identical to it", "[world][propagation]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const UnitId cohort = buildOneCohortScenario(world, faction, /*centuryCount=*/2, /*soldiersPerCentury=*/8);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder advance;
  advance.type = OrderType::MoveTo;
  advance.targetPosition = {50.0f, 0.0f};

  UnitStepInput input;
  input.unit = cohort;
  input.ownOrder = advance;
  world.step({input}, 0.1f);

  const auto& children = world.unit(cohort).children;
  REQUIRE(children.size() == 2);

  const Unit& centuryA = world.unit(children[0]);
  const Unit& centuryB = world.unit(children[1]);
  CHECK(centuryA.currentOrder.type == OrderType::MoveTo);
  CHECK(centuryB.currentOrder.type == OrderType::MoveTo);
  // Laid out side by side within the cohort's Line formation, so their
  // derived targets differ laterally even though they share one order.
  CHECK(centuryA.currentOrder.targetPosition.y != Approx(centuryB.currentOrder.targetPosition.y));
}

TEST_CASE("multiple commanded Cohorts under one Legion act independently", "[world][command][multi-cohort]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});

  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort1 = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId cohort2 = world.addUnit(faction, Echelon::Cohort, legion);
  world.setFormation(cohort1, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohort2, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);

  const UnitId century1 = world.addUnit(faction, Echelon::Century, cohort1);
  const UnitId century2 = world.addUnit(faction, Echelon::Century, cohort2);
  world.addSoldier(century1, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);
  world.addSoldier(century2, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);
  world.setFormation(century1, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(century2, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);

  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder order1;
  order1.type = OrderType::MoveTo;
  order1.targetPosition = {10.0f, 0.0f};

  UnitOrder order2;
  order2.type = OrderType::MoveTo;
  order2.targetPosition = {-10.0f, 0.0f};

  UnitStepInput input1;
  input1.unit = cohort1;
  input1.ownOrder = order1;

  UnitStepInput input2;
  input2.unit = cohort2;
  input2.ownOrder = order2;

  for (int i = 0; i < 50; ++i) {
    world.step({input1, input2}, 0.2f);
  }

  CHECK(world.soldier(0).position.x > 0.0f);
  CHECK(world.soldier(1).position.x < 0.0f);
}

TEST_CASE("a Cohort can disobey a directive from its General", "[world][command]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const UnitId cohort = buildOneCohortScenario(world, faction, /*centuryCount=*/1, /*soldiersPerCentury=*/8);
  const UnitId legion = world.unit(cohort).parent;
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder generalWantsEngage;
  generalWantsEngage.type = OrderType::Engage;
  generalWantsEngage.targetPosition = {200.0f, 0.0f};

  UnitOrder cohortActuallyDoes;
  cohortActuallyDoes.type = OrderType::Retreat;
  cohortActuallyDoes.targetPosition = {-50.0f, 0.0f};

  UnitStepInput legionInput;
  legionInput.unit = legion;
  legionInput.childDirectives.push_back({cohort, generalWantsEngage});

  UnitStepInput cohortInput;
  cohortInput.unit = cohort;
  cohortInput.ownOrder = cohortActuallyDoes;

  world.step({legionInput, cohortInput}, 0.1f);

  const Unit& cohortUnit = world.unit(cohort);
  CHECK(cohortUnit.receivedOrder.type == OrderType::Engage);  // what it was told
  CHECK(cohortUnit.currentOrder.type == OrderType::Retreat);  // what it actually did

  // The Century beneath it follows the cohort's real decision, not the General's wish.
  const UnitId century = cohortUnit.children.front();
  CHECK(world.unit(century).currentOrder.type == OrderType::Retreat);
}

TEST_CASE("soldiers spawned on top of each other get pushed apart", "[world][separation]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/1.4f, /*maxHp=*/100.0f});

  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId century = world.addUnit(faction, Echelon::Century, cohort);
  for (int i = 0; i < 6; ++i) {
    world.addSoldier(century, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);  // all six at the exact same point
  }
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  // Hold: nobody has anywhere to be, so any spreading apart is purely separation.
  for (int i = 0; i < 30; ++i) {
    world.step({}, 0.2f);
  }

  const auto& soldiers = world.soldiers();
  for (size_t i = 0; i < soldiers.size(); ++i) {
    for (size_t j = i + 1; j < soldiers.size(); ++j) {
      const float distance = (soldiers[i].position - soldiers[j].position).length();
      CHECK(distance > 0.3f);  // comfortably separated, not still coincident
    }
  }
}

TEST_CASE("separation keeps two head-on converging soldiers from ending up coincident", "[world][separation]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});
  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);

  // Two independent single-soldier Centuries, each a 1x1 formation, ordered
  // to the exact same target from opposite directions -- a genuine collision
  // course, not soldiers that would naturally diverge via formation slots.
  const UnitId cohortA = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId centuryA = world.addUnit(faction, Echelon::Century, cohortA);
  world.addSoldier(centuryA, Vec2{-5.0f, 0.0f}, 0.0f, soldierClass);
  world.setFormation(centuryA, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{-5.0f, 0.0f}, 0.0f);

  const UnitId cohortB = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId centuryB = world.addUnit(faction, Echelon::Century, cohortB);
  world.addSoldier(centuryB, Vec2{5.0f, 0.0f}, kPi, soldierClass);
  world.setFormation(centuryB, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{5.0f, 0.0f}, kPi);

  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder orderA;
  orderA.type = OrderType::MoveTo;
  orderA.targetPosition = {0.0f, 0.0f};
  UnitOrder orderB;
  orderB.type = OrderType::MoveTo;
  orderB.targetPosition = {0.0f, 0.0f};

  UnitStepInput inputA;
  inputA.unit = cohortA;
  inputA.ownOrder = orderA;
  UnitStepInput inputB;
  inputB.unit = cohortB;
  inputB.ownOrder = orderB;

  for (int i = 0; i < 40; ++i) {
    world.step({inputA, inputB}, 0.2f);
  }

  const float finalDistance = (world.soldiers()[0].position - world.soldiers()[1].position).length();
  CHECK(finalDistance > 0.3f);
}

TEST_CASE("a commanded unit below a non-commanded pass-through parent still gets a derived receivedOrder",
          "[world][command][propagation]") {
  // Legion (commanded) -> Cohort (NOT commanded, pure pass-through) ->
  // Century (commanded). Nobody ever explicitly addresses the Century --
  // its receivedOrder must come from auto-derivation through the
  // non-commanded Cohort, which is the mechanism the General/Centurion
  // language-order architecture relies on (see docs/architecture.md).
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{});

  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId century = world.addUnit(faction, Echelon::Century, cohort);
  world.addSoldier(century, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);
  world.setFormation(legion, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohort, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(century, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);

  // Only Legion and Century are commanded -- Cohort is the pass-through.
  world.setCommandedEchelons({Echelon::Legion, Echelon::Century});

  UnitOrder legionOrder;
  legionOrder.type = OrderType::MoveTo;
  legionOrder.targetPosition = {42.0f, 7.0f};

  UnitStepInput legionInput;
  legionInput.unit = legion;
  legionInput.ownOrder = legionOrder;

  // The Century issues its own, different, order -- proving currentOrder
  // still reflects its own decision even while receivedOrder reflects what
  // was relayed down through Cohort.
  UnitOrder centuryOrder;
  centuryOrder.type = OrderType::Hold;
  UnitStepInput centuryInput;
  centuryInput.unit = century;
  centuryInput.ownOrder = centuryOrder;

  world.step({legionInput, centuryInput}, 0.1f);

  const Unit& cohortUnit = world.unit(cohort);
  CHECK(cohortUnit.receivedOrder.type == OrderType::MoveTo);
  CHECK(cohortUnit.currentOrder.type == OrderType::MoveTo);  // non-commanded: adopts the derived order

  const Unit& centuryUnit = world.unit(century);
  CHECK(centuryUnit.receivedOrder.type == OrderType::MoveTo);   // relayed through the pass-through Cohort
  CHECK(centuryUnit.currentOrder.type == OrderType::Hold);      // but its own action is what it actually does
}
