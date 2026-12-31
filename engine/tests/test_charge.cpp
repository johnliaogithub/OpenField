// The run at the enemy, fighting loose, and what a man does after he stops fleeing.
#include <cmath>

#include <catch2/catch_test_macros.hpp>

#include "openfield/combat.hpp"
#include "openfield/morale.hpp"
#include "openfield/world.hpp"

using namespace openfield;

namespace {

constexpr float kDt = 0.2f;

struct Field {
  World world{1};
  UnitId attackers;
  UnitId defenders;
};

SoldierClass warrior() {
  SoldierClass soldierClass;
  soldierClass.hasMissile = false;
  soldierClass.chargeDistance = 20.0f;
  soldierClass.chargeSpeed = 3.5f;
  return soldierClass;
}

// One rank a side, facing each other `gap` meters apart along x.
Field lineUp(SoldierClass attackerClass, float gap, int attackerRanks = 1, int defenders = 6) {
  Field field;
  World& world = field.world;
  const uint16_t attacker = world.registerSoldierClass(attackerClass);
  SoldierClass still;
  still.hasMissile = false;
  still.maxHp = 100000.0f;
  const uint16_t defender = world.registerSoldierClass(still);
  const FactionId a = world.addFaction();
  const FactionId d = world.addFaction();
  field.attackers = world.addUnit(a, Echelon::Century, kInvalidUnit);
  field.defenders = world.addUnit(d, Echelon::Century, kInvalidUnit);
  for (int i = 0; i < 6 * attackerRanks; ++i) world.addSoldier(field.attackers, {}, 0.0f, attacker);
  for (int i = 0; i < defenders; ++i) world.addSoldier(field.defenders, {}, 3.14159f, defender);
  world.setFormation(field.attackers, FormationType::Line, attackerRanks, 6, 1.3f, 1.2f, {0.0f, 0.0f}, 0.0f);
  world.setFormation(field.defenders, FormationType::Line, 1, defenders, 1.3f, 1.2f, {gap, 0.0f}, 3.14159f);
  world.snapToFormationSlots(field.attackers);
  world.snapToFormationSlots(field.defenders);
  world.setCommandedEchelons({Echelon::Century});
  return field;
}

void order(Field& field, OrderType type, float x, float aggression, int ticks = 1) {
  UnitStepInput mine;
  mine.unit = field.attackers;
  mine.ownOrder = UnitOrder{type, {x, 0.0f}, 0.0f, FormationType::Line, kInvalidUnit, aggression};
  UnitStepInput theirs;
  theirs.unit = field.defenders;
  theirs.ownOrder = UnitOrder{};
  for (int i = 0; i < ticks; ++i) field.world.step({mine, theirs}, kDt);
}

float distanceCovered(float gap, OrderType type, float aggression) {
  Field field = lineUp(warrior(), gap);
  order(field, type, gap, aggression, 2);  // the first tick measures the gap
  const float before = field.world.soldiers()[0].position.x;
  order(field, type, gap, aggression, 5);
  return field.world.soldiers()[0].position.x - before;
}

}  // namespace

TEST_CASE("Attackers run the last stretch and only then", "[charge]") {
  const float walk = distanceCovered(60.0f, OrderType::Engage, 0.6f);
  const float run = distanceCovered(15.0f, OrderType::Engage, 0.6f);
  REQUIRE(walk < 1.6f);
  REQUIRE(run > 3.0f);
  REQUIRE(distanceCovered(15.0f, OrderType::MoveTo, 0.6f) < 1.6f);
  REQUIRE(distanceCovered(15.0f, OrderType::Engage, 0.0f) < 1.6f);
}

TEST_CASE("The first blow after a run hits harder", "[charge]") {
  SoldierClass striker = warrior();
  striker.chargeImpact = 1.0f;
  Soldier attacker, defender;
  attacker.position = {1.0f, 0.0f};
  const auto total = [&](float momentum) {
    RNG rng(5);
    attacker.momentum = momentum;
    float sum = 0.0f;
    for (int i = 0; i < 200; ++i) {
      sum += resolveAttack(attacker, striker, defender, SoldierClass{}, FormationType::Line, false, 0, 0, rng).damage;
    }
    return sum;
  };
  REQUIRE(total(1.0f) > 1.9f * total(0.0f));
}

TEST_CASE("Loose fighters get more men into the fight than ranks do", "[charge]") {
  const auto fighting = [](float looseReach) {
    SoldierClass soldierClass = warrior();
    soldierClass.looseReach = looseReach;
    // Three ranks against a longer line: the men behind can spread out along it.
    Field field = lineUp(soldierClass, 8.0f, 3, 16);
    order(field, OrderType::Engage, 8.0f, 0.6f, 60);
    int count = 0;
    for (const Soldier& soldier : field.world.soldiers()) {
      count += soldier.parentUnit == field.attackers && soldier.state == SoldierState::Melee;
    }
    return count;
  };
  REQUIRE(fighting(12.0f) > fighting(0.0f));
}

TEST_CASE("A man running for his life runs", "[charge]") {
  Field field = lineUp(warrior(), 200.0f);
  Soldier& man = const_cast<Soldier&>(field.world.soldiers()[0]);
  man.state = SoldierState::Routing;
  man.morale = 0.0f;
  man.fleeFromPosition = {man.position.x + 1.0f, man.position.y};
  const float from = man.position.x;
  order(field, OrderType::MoveTo, 0.0f, 0.6f, 5);
  REQUIRE(from - man.position.x > 2.6f);
}

TEST_CASE("A man who stops running gets his breath, then jogs back and slows down", "[charge]") {
  Field field = lineUp(warrior(), 200.0f);
  order(field, OrderType::MoveTo, 0.0f, 0.6f);
  // Put him where a rout would have left him, instead of fighting a battle for it.
  Soldier& man = const_cast<Soldier&>(field.world.soldiers()[0]);
  man.position.x -= 40.0f;
  man.state = SoldierState::Routing;
  man.morale = 0.5f;
  man.fleeFromPosition = {0.0f, man.position.y};
  order(field, OrderType::MoveTo, 0.0f, 0.6f);
  REQUIRE(man.rallyTime > 7.0f);

  const float stood = man.position.x;
  order(field, OrderType::MoveTo, 0.0f, 0.6f, 30);  // 6 s
  REQUIRE(std::abs(man.position.x - stood) < 0.2f);

  order(field, OrderType::MoveTo, 0.0f, 0.6f, 15);
  const float from = man.position.x;
  order(field, OrderType::MoveTo, 0.0f, 0.6f, 5);
  const float jog = man.position.x - from;
  REQUIRE(jog > 2.0f);

  while (man.position.x < -4.0f) order(field, OrderType::MoveTo, 0.0f, 0.6f);
  const float near = man.position.x;
  order(field, OrderType::MoveTo, 0.0f, 0.6f, 5);
  REQUIRE(man.position.x - near < 0.75f * jog);
}
