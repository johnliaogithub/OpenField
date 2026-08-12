#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include "openfield/world.hpp"

using namespace openfield;
using Catch::Approx;

namespace {

UnitId buildSingleSoldierScenario(World& world, FactionId faction, uint16_t soldierClass) {
  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId century = world.addUnit(faction, Echelon::Century, cohort);
  world.addSoldier(century, Vec2{0.0f, 0.0f}, 0.0f, soldierClass);
  world.setFormation(century, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  return cohort;
}

}  // namespace

TEST_CASE("fatigue rises while a soldier marches continuously", "[world][fatigue]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});
  const UnitId cohort = buildSingleSoldierScenario(world, faction, soldierClass);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder order;
  order.type = OrderType::MoveTo;
  order.targetPosition = {10000.0f, 0.0f};  // far enough away to stay Advancing the whole test

  UnitStepInput input;
  input.unit = cohort;
  input.ownOrder = order;

  REQUIRE(world.soldier(0).fatigue == Approx(0.0f));

  for (int i = 0; i < 25; ++i) {
    world.step({input}, 0.2f);
  }
  CHECK(world.soldier(0).state == SoldierState::Advancing);
  const float fatigueAfterMarching = world.soldier(0).fatigue;
  CHECK(fatigueAfterMarching > 0.0f);

  for (int i = 0; i < 200; ++i) {
    world.step({input}, 0.2f);
  }
  CHECK(world.soldier(0).fatigue > fatigueAfterMarching);  // keeps climbing
  CHECK(world.soldier(0).fatigue <= 1.0f);                 // but never exceeds the cap
}

TEST_CASE("fatigue recovers once a soldier stops exerting", "[world][fatigue]") {
  World world(/*seed=*/1);
  const FactionId faction = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});
  const UnitId cohort = buildSingleSoldierScenario(world, faction, soldierClass);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  UnitOrder advance;
  advance.type = OrderType::MoveTo;
  advance.targetPosition = {10000.0f, 0.0f};
  UnitStepInput advanceInput;
  advanceInput.unit = cohort;
  advanceInput.ownOrder = advance;

  for (int i = 0; i < 100; ++i) {
    world.step({advanceInput}, 0.2f);
  }
  const float fatigueWhileMarching = world.soldier(0).fatigue;
  REQUIRE(fatigueWhileMarching > 0.0f);

  // Order it to hold exactly where it already is -- Forming immediately, no more exertion.
  UnitOrder hold;
  hold.type = OrderType::Hold;
  hold.targetPosition = world.soldier(0).position;
  UnitStepInput holdInput;
  holdInput.unit = cohort;
  holdInput.ownOrder = hold;

  for (int i = 0; i < 100; ++i) {
    world.step({holdInput}, 0.2f);
  }
  CHECK(world.soldier(0).state == SoldierState::Forming);
  CHECK(world.soldier(0).fatigue < fatigueWhileMarching);
}

TEST_CASE("a fatigued soldier moves slower than a fresh one over the same distance", "[world][fatigue]") {
  auto finalXAfterMarching = [](float startingFatigueBySeconds) {
    World world(/*seed=*/1);
    const FactionId faction = world.addFaction();
    const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{/*baseSpeed=*/2.0f, /*maxHp=*/100.0f});
    const UnitId cohort = buildSingleSoldierScenario(world, faction, soldierClass);
    world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

    UnitOrder advance;
    advance.type = OrderType::MoveTo;
    advance.targetPosition = {10000.0f, 0.0f};
    UnitStepInput input;
    input.unit = cohort;
    input.ownOrder = advance;

    // Pre-tire the soldier by marching it for a while before measuring.
    const int warmupTicks = static_cast<int>(startingFatigueBySeconds / 0.2f);
    for (int i = 0; i < warmupTicks; ++i) {
      world.step({input}, 0.2f);
    }
    const float positionBefore = world.soldier(0).position.x;
    world.step({input}, 0.2f);
    return world.soldier(0).position.x - positionBefore;
  };

  const float freshStepDistance = finalXAfterMarching(0.0f);
  const float tiredStepDistance = finalXAfterMarching(120.0f);  // long enough to approach full fatigue
  CHECK(tiredStepDistance < freshStepDistance);
}
