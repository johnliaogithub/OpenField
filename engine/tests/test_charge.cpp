// The run at the enemy, fighting loose, and what a man does after he stops fleeing.
#include <cmath>
#include <utility>
#include <vector>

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

TEST_CASE("Fleeing men are only run down when pursuit is ordered", "[charge]") {
  const auto killed = [](float aggression) {
    Field field = lineUp(warrior(), 4.0f);
    auto& all = const_cast<std::vector<Soldier>&>(field.world.soldiers());
    for (Soldier& man : all) {
      if (man.parentUnit != field.defenders) continue;
      man.hp = 30.0f;
      man.state = SoldierState::Routing;
      man.morale = 0.0f;
      man.fleeFromPosition = {0.0f, man.position.y};
    }
    order(field, OrderType::Engage, 60.0f, aggression, 200);
    int dead = 0;
    for (const Soldier& man : all) dead += man.state == SoldierState::Dead;
    return dead;
  };
  REQUIRE(killed(0.6f) == 0);
  REQUIRE(killed(1.0f) >= 4);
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

TEST_CASE("An enemy coming near ends a man's rest", "[charge]") {
  // One man rallying 40 m from his Century, and enemies walking past him.
  const auto afterwards = [](int enemies) {
    Field field = lineUp(warrior(), 200.0f, 1, enemies);
    order(field, OrderType::MoveTo, 0.0f, 0.6f);
    auto& all = const_cast<std::vector<Soldier>&>(field.world.soldiers());
    Soldier& man = all[0];
    man.position = {-40.0f, 0.0f};
    man.fleeFromPosition = {0.0f, 0.0f};
    man.rallyTime = 8.0f;
    man.returning = true;
    man.morale = 0.32f;  // too shaken to pick a fight on an ordinary day
    for (Soldier& other : all) {
      if (other.parentUnit == field.defenders) other.position = {-33.0f, static_cast<float>(other.file)};
    }
    order(field, OrderType::MoveTo, 0.0f, 0.6f, 2);
    const float start = man.position.x;
    bool struck = false;
    for (int i = 0; i < 40; ++i) {
      order(field, OrderType::MoveTo, 0.0f, 0.6f);
      struck = struck || man.state == SoldierState::Melee;
    }
    return std::pair{struck, start - man.position.x};
  };
  REQUIRE(afterwards(1).first);  // one against one: he fights
  const auto [struck, ran] = afterwards(5);
  REQUIRE_FALSE(struck);
  REQUIRE(ran > 4.0f);  // away from them, until he's safe
}

TEST_CASE("A man jogging back to the ranks isn't turned by enemies he passes", "[charge]") {
  Field field = lineUp(warrior(), 200.0f, 1, 5);
  order(field, OrderType::MoveTo, 0.0f, 0.6f);
  auto& all = const_cast<std::vector<Soldier>&>(field.world.soldiers());
  Soldier& man = all[0];
  man.position = {-40.0f, 0.0f};
  man.returning = true;
  for (Soldier& other : all) {
    if (other.parentUnit == field.defenders) other.position = {-32.0f, 6.0f + static_cast<float>(other.file)};
  }
  for (int i = 0; i < 50; ++i) {
    order(field, OrderType::MoveTo, 0.0f, 0.6f);
    REQUIRE(man.state == SoldierState::Advancing);
  }
  REQUIRE(man.position.x > -22.0f);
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
