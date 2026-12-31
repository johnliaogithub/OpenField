#include <algorithm>
#include <catch2/catch_test_macros.hpp>

#include "openfield/combat.hpp"
#include "openfield/world.hpp"

using namespace openfield;

namespace {

int hitsFromTheFront(float attackerFatigue, float defenderFatigue, float attackerCrush, float defenderCrush) {
  RNG rng(11);
  Soldier attacker, defender;
  attacker.position = {1.0f, 0.0f};  // the defender faces +x, so this is his front
  attacker.fatigue = attackerFatigue;
  defender.fatigue = defenderFatigue;
  const SoldierClass soldierClass;
  int hits = 0;
  for (int i = 0; i < 5000; ++i) {
    hits += resolveAttack(attacker, soldierClass, defender, soldierClass, FormationType::Line, false, 0, 0, rng,
                          attackerCrush, defenderCrush)
                .hit;
  }
  return hits;
}

struct Army {
  UnitId cohort;
  UnitId century;
};

Army addBlock(World& world, FactionId faction, uint16_t soldierClass, Vec2 centre, float facing, int ranks, int files,
              float spacing) {
  const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
  const UnitId cohort = world.addUnit(faction, Echelon::Cohort, legion);
  const UnitId century = world.addUnit(faction, Echelon::Century, cohort);
  for (int i = 0; i < ranks * files; ++i) world.addSoldier(century, centre, facing, soldierClass);
  world.setFormation(century, FormationType::Line, ranks, files, spacing, spacing, centre, facing);
  world.snapToFormationSlots(century);
  return {cohort, century};
}

UnitStepInput order(UnitId unit, OrderType type, Vec2 target, float facing) {
  UnitStepInput input;
  input.unit = unit;
  UnitOrder own;
  own.type = type;
  own.targetPosition = target;
  own.targetFacing = facing;
  input.ownOrder = own;
  return input;
}

float distance(Vec2 a, Vec2 b) { return (a - b).length(); }

}  // namespace

TEST_CASE("tired men fight worse and are easier to hit", "[combat][fatigue]") {
  const int fresh = hitsFromTheFront(0.0f, 0.0f, 0.0f, 0.0f);
  CHECK(hitsFromTheFront(1.0f, 0.0f, 0.0f, 0.0f) < fresh - 300);
  CHECK(hitsFromTheFront(0.0f, 1.0f, 0.0f, 0.0f) > fresh + 300);
}

TEST_CASE("crushed men fight worse and are easier to hit", "[combat][crowding]") {
  const int roomy = hitsFromTheFront(0.0f, 0.0f, 0.0f, 0.0f);
  CHECK(hitsFromTheFront(0.0f, 0.0f, 1.0f, 0.0f) < roomy - 500);
  CHECK(hitsFromTheFront(0.0f, 0.0f, 0.0f, 1.0f) > roomy + 300);
}

TEST_CASE("rear ranks wait behind a fight instead of pressing into it", "[world][crowding]") {
  World world(3);
  SoldierClass soldierClass;
  soldierClass.hasMissile = false;
  soldierClass.meleeDamage = 0.0f;  // nobody falls, so nobody steps up into a gap
  const uint16_t type = world.registerSoldierClass(soldierClass);
  const Army us = addBlock(world, world.addFaction(), type, {0.0f, 0.0f}, 0.0f, 6, 6, 1.2f);
  const Army them = addBlock(world, world.addFaction(), type, {14.0f, 0.0f}, 3.14159f, 6, 6, 1.2f);
  world.setCommandedEchelons({Echelon::Cohort});
  for (int tick = 0; tick < 150; ++tick) {
    world.step({order(us.cohort, OrderType::Engage, {14.0f, 0.0f}, 0.0f),
                order(them.cohort, OrderType::Hold, {14.0f, 0.0f}, 3.14159f)},
               0.2f);
  }
  int crushed = 0, fighting = 0;
  for (int i = 0; i < 36; ++i) {
    int near = 0;
    for (int j = 0; j < 36; ++j) {
      near += i != j && distance(world.soldier(i).position, world.soldier(j).position) < 0.8f;
    }
    crushed += near >= 2;
    fighting += world.soldier(i).state == SoldierState::Melee;
  }
  CHECK(fighting >= 4);
  CHECK(crushed <= 4);
}

TEST_CASE("a Century walks round a friendly one standing in its way", "[world][crowding]") {
  World world(4);
  const uint16_t type = world.registerSoldierClass(SoldierClass{});
  const FactionId faction = world.addFaction();
  const Army standing = addBlock(world, faction, type, {20.0f, 0.0f}, 0.0f, 5, 6, 1.2f);
  const Army marching = addBlock(world, faction, type, {0.0f, 1.0f}, 0.0f, 5, 6, 1.2f);
  world.setCommandedEchelons({Echelon::Cohort});
  int worstMixed = 0;
  for (int tick = 0; tick < 250; ++tick) {
    world.step({order(standing.cohort, OrderType::MoveTo, {20.0f, 0.0f}, 0.0f),
                order(marching.cohort, OrderType::MoveTo, {40.0f, 1.0f}, 0.0f)},
               0.2f);
    int mixed = 0;
    for (int i = 30; i < 60; ++i) {
      for (int j = 0; j < 30; ++j) {
        if (distance(world.soldier(i).position, world.soldier(j).position) < 0.8f) {
          ++mixed;
          break;
        }
      }
    }
    worstMixed = std::max(worstMixed, mixed);
  }
  CHECK(worstMixed <= 5);  // brushes past, doesn't march through
  int arrived = 0;
  for (int i = 30; i < 60; ++i) arrived += world.soldier(i).position.x > 33.0f;
  CHECK(arrived == 30);
}

TEST_CASE("men in a fight turn to face the enemy", "[world][facing]") {
  World world(3);
  SoldierClass soldierClass;
  soldierClass.hasMissile = false;
  soldierClass.meleeDamage = 0.0f;
  const uint16_t type = world.registerSoldierClass(soldierClass);
  // Both start with their backs to each other.
  addBlock(world, world.addFaction(), type, {0.0f, 0.0f}, 3.14f, 1, 1, 1.0f);
  addBlock(world, world.addFaction(), type, {1.0f, 0.0f}, 0.0f, 1, 1, 1.0f);
  for (int i = 0; i < 15; ++i) world.step({}, 0.1f);
  CHECK(std::abs(world.soldiers()[0].facing) < 0.3f);
  CHECK(std::abs(world.soldiers()[1].facing) > 2.8f);
}

TEST_CASE("a man stepping back to his place doesn't turn round", "[world][facing]") {
  World world(3);
  SoldierClass soldierClass;
  soldierClass.hasMissile = false;
  soldierClass.meleeDamage = 0.0f;
  const uint16_t type = world.registerSoldierClass(soldierClass);
  const Army army = addBlock(world, world.addFaction(), type, {0.0f, 0.0f}, 0.0f, 1, 1, 1.0f);
  world.setCommandedEchelons({Echelon::Cohort});
  const UnitStepInput stepBack = order(army.cohort, OrderType::MoveTo, {-1.5f, 0.0f}, 0.0f);
  for (int i = 0; i < 20; ++i) {
    world.step({stepBack}, 0.1f);
    CHECK(std::abs(world.soldiers()[0].facing) < 0.1f);
  }
  CHECK(world.soldiers()[0].position.x < -1.0f);
}

namespace {

// A lone man 2.5 m from an enemy: too far to strike, near enough to step up.
float gapAfterThreeSeconds(OrderType type, float aggression, bool comradesFighting) {
  World world(5);
  SoldierClass soldierClass;
  soldierClass.hasMissile = false;
  soldierClass.meleeDamage = 0.0f;
  const uint16_t kind = world.registerSoldierClass(soldierClass);
  const FactionId us = world.addFaction();
  const Army man = addBlock(world, us, kind, {0.0f, 0.0f}, 0.0f, 1, 1, 1.0f);
  addBlock(world, world.addFaction(), kind, {2.5f, 0.0f}, 3.14159f, 1, 1, 1.0f);
  if (comradesFighting) addBlock(world, us, kind, {1.2f, 0.0f}, 0.0f, 1, 2, 1.2f);  // 0.6 m to either side
  world.setCommandedEchelons({Echelon::Cohort});
  UnitStepInput input = order(man.cohort, type, {0.0f, 0.0f}, 0.0f);  // his place is where he stands
  input.ownOrder->aggression = aggression;
  for (int i = 0; i < 30; ++i) world.step({input}, 0.1f);
  return distance(world.soldiers()[0].position, world.soldiers()[1].position);
}

}  // namespace

TEST_CASE("an attacking man steps up to a nearby enemy", "[world][stepin]") {
  CHECK(gapAfterThreeSeconds(OrderType::Engage, 0.6f, false) <= 1.55f);
}

TEST_CASE("a man told to stand fast keeps his place", "[world][stepin]") {
  CHECK(gapAfterThreeSeconds(OrderType::Engage, 0.0f, false) > 2.4f);
  CHECK(gapAfterThreeSeconds(OrderType::Hold, 0.6f, false) > 2.4f);
}

TEST_CASE("nobody squeezes in between comrades who are fighting", "[world][stepin]") {
  CHECK(gapAfterThreeSeconds(OrderType::Engage, 0.6f, true) > 2.0f);
}
