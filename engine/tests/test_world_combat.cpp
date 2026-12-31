#include <catch2/catch_test_macros.hpp>

#include "openfield/morale.hpp"
#include "openfield/world.hpp"

using namespace openfield;

namespace {

constexpr float kPi = 3.14159265358979323846f;

struct Duelists {
  UnitId cohortA;
  UnitId cohortB;
  UnitId centuryA;
  UnitId centuryB;
};

// Two opposing 1-century cohorts facing each other, `separation` meters
// apart -- close enough to be in melee range immediately, no marching needed.
Duelists buildDuel(World& world, int soldiersPerSide, float separation, uint16_t classA, uint16_t classB) {
  const FactionId factionA = world.addFaction();
  const FactionId factionB = world.addFaction();

  const UnitId legionA = world.addUnit(factionA, Echelon::Legion, kInvalidUnit);
  const UnitId cohortA = world.addUnit(factionA, Echelon::Cohort, legionA);
  const UnitId centuryA = world.addUnit(factionA, Echelon::Century, cohortA);

  const UnitId legionB = world.addUnit(factionB, Echelon::Legion, kInvalidUnit);
  const UnitId cohortB = world.addUnit(factionB, Echelon::Cohort, legionB);
  const UnitId centuryB = world.addUnit(factionB, Echelon::Century, cohortB);

  for (int i = 0; i < soldiersPerSide; ++i) {
    world.addSoldier(centuryA, Vec2{0.0f, static_cast<float>(i)}, 0.0f, classA);
    world.addSoldier(centuryB, Vec2{separation, static_cast<float>(i)}, kPi, classB);
  }
  world.setFormation(centuryA, FormationType::Line, 1, soldiersPerSide, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryB, FormationType::Line, 1, soldiersPerSide, 1.2f, 1.0f, Vec2{separation, 0.0f}, kPi);
  world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortB, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{separation, 0.0f}, kPi);

  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});
  return {cohortA, cohortB, centuryA, centuryB};
}

void engageBothSides(World& world, UnitId cohortA, UnitId cohortB, Vec2 posA, Vec2 posB) {
  UnitOrder orderA;
  orderA.type = OrderType::Engage;
  orderA.targetPosition = posA;

  UnitOrder orderB;
  orderB.type = OrderType::Engage;
  orderB.targetPosition = posB;
  orderB.targetFacing = kPi;

  UnitStepInput inputA;
  inputA.unit = cohortA;
  inputA.ownOrder = orderA;

  UnitStepInput inputB;
  inputB.unit = cohortB;
  inputB.ownOrder = orderB;

  world.step({inputA, inputB}, 0.2f);
}

void holdBothSides(World& world, UnitId cohortA, UnitId cohortB, Vec2 posA, Vec2 posB) {
  UnitOrder orderA;
  orderA.type = OrderType::Hold;
  orderA.targetPosition = posA;

  UnitOrder orderB;
  orderB.type = OrderType::Hold;
  orderB.targetPosition = posB;
  orderB.targetFacing = kPi;

  UnitStepInput inputA;
  inputA.unit = cohortA;
  inputA.ownOrder = orderA;

  UnitStepInput inputB;
  inputB.unit = cohortB;
  inputB.ownOrder = orderB;

  world.step({inputA, inputB}, 0.2f);
}

int aliveCount(const World& world, UnitId centuryId) {
  int count = 0;
  for (SoldierId id : world.unit(centuryId).soldiers) {
    if (world.soldier(id).state != SoldierState::Dead) ++count;
  }
  return count;
}

}  // namespace

TEST_CASE("soldiers within melee range actually fight and inflict casualties", "[world][combat]") {
  World world(/*seed=*/11);
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{});
  Duelists duel = buildDuel(world, /*soldiersPerSide=*/5, /*separation=*/1.0f, soldierClass, soldierClass);

  int totalEvents = 0;
  for (int i = 0; i < 300; ++i) {
    engageBothSides(world, duel.cohortA, duel.cohortB, Vec2{0.0f, 0.0f}, Vec2{1.0f, 0.0f});
    totalEvents += static_cast<int>(world.events().size());
  }

  CHECK(totalEvents > 0);
  const int survivorsA = aliveCount(world, duel.centuryA);
  const int survivorsB = aliveCount(world, duel.centuryB);
  CHECK((survivorsA < 5 || survivorsB < 5));
}

TEST_CASE(
    "soldiers within melee range fight back in self-defense even without an Engage order",
    "[world][combat]") {
  World world(/*seed=*/13);
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{});
  // Adjacent (separation 1.0 < default meleeRange 1.5) -- point-blank.
  Duelists duel = buildDuel(world, /*soldiersPerSide=*/5, /*separation=*/1.0f, soldierClass, soldierClass);

  int totalEvents = 0;
  for (int i = 0; i < 300; ++i) {
    holdBothSides(world, duel.cohortA, duel.cohortB, Vec2{0.0f, 0.0f}, Vec2{1.0f, 0.0f});
    totalEvents += static_cast<int>(world.events().size());
  }

  CHECK(totalEvents > 0);
}

TEST_CASE(
    "soldiers beyond melee range do not proactively engage or use missiles without an Engage order",
    "[world][combat]") {
  World world(/*seed=*/13);
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{});  // hasMissile default true
  // Beyond meleeRange (1.5) but within missileRange (15.0) -- self-defense
  // is deliberately melee-only, so this must produce zero combat events.
  Duelists duel = buildDuel(world, /*soldiersPerSide=*/5, /*separation=*/10.0f, soldierClass, soldierClass);

  int totalEvents = 0;
  for (int i = 0; i < 50; ++i) {
    holdBothSides(world, duel.cohortA, duel.cohortB, Vec2{0.0f, 0.0f}, Vec2{10.0f, 0.0f});
    totalEvents += static_cast<int>(world.events().size());
  }

  CHECK(totalEvents == 0);
  CHECK(aliveCount(world, duel.centuryA) == 5);
  CHECK(aliveCount(world, duel.centuryB) == 5);
}

TEST_CASE(
    "an unrelated routing enemy passing through melee range doesn't freeze an otherwise-idle soldier",
    "[world][combat]") {
  // Instigators grind a lone Victim's morale down until it routs (same
  // pattern as test_morale.cpp's buildLopsided). Victim, once routing,
  // flees away from the instigators -- right past a stationary
  // Observer (same faction as the instigators, so Victim reads as a valid
  // enemy to it) that Observer was never fighting. Before the fix, Victim
  // wandering within Observer's melee range was enough to lock Observer
  // into Melee and freeze it in place; now a soldier isn't a valid *new*
  // target while routing unless this soldier was already engaging it.
  World world(/*seed=*/5);

  SoldierClass victimClass;
  victimClass.maxHp = 5000.0f;
  victimClass.armorReduction = 0.95f;
  victimClass.hasMissile = false;

  SoldierClass instigatorClass;
  instigatorClass.hasMissile = false;
  instigatorClass.meleeCooldown = 0.2f;
  instigatorClass.meleeRange = 3.0f;

  SoldierClass observerClass;  // defaults: meleeRange 1.5

  const uint16_t victimClassId = world.registerSoldierClass(victimClass);
  const uint16_t instigatorClassId = world.registerSoldierClass(instigatorClass);
  const uint16_t observerClassId = world.registerSoldierClass(observerClass);

  const FactionId factionVictim = world.addFaction();
  const FactionId factionOthers = world.addFaction();

  const UnitId legionV = world.addUnit(factionVictim, Echelon::Legion, kInvalidUnit);
  const UnitId cohortV = world.addUnit(factionVictim, Echelon::Cohort, legionV);
  const UnitId centuryV = world.addUnit(factionVictim, Echelon::Century, cohortV);

  const UnitId legionI = world.addUnit(factionOthers, Echelon::Legion, kInvalidUnit);
  const UnitId cohortI = world.addUnit(factionOthers, Echelon::Cohort, legionI);
  const UnitId centuryI = world.addUnit(factionOthers, Echelon::Century, cohortI);

  const UnitId legionO = world.addUnit(factionOthers, Echelon::Legion, kInvalidUnit);
  const UnitId cohortO = world.addUnit(factionOthers, Echelon::Cohort, legionO);
  const UnitId centuryO = world.addUnit(factionOthers, Echelon::Century, cohortO);

  // Victim at x=0 facing instigators at x=1 -- once routing, it flees toward
  // -x (see fleeFromPosition, world.cpp). Observer stands just beside that
  // line: Victim passes within its melee range, but isn't running at it, which
  // would make him turn aside (see World::findWayOut).
  const SoldierId victimId = world.addSoldier(centuryV, Vec2{0.0f, 0.0f}, 0.0f, victimClassId);
  for (int i = 0; i < 6; ++i) {
    const float y = -2.0f + static_cast<float>(i) * 0.8f;
    world.addSoldier(centuryI, Vec2{1.0f, y}, kPi, instigatorClassId);
  }
  const SoldierId observerId = world.addSoldier(centuryO, Vec2{-1.8f, 1.3f}, 0.0f, observerClassId);

  world.setFormation(centuryV, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryI, FormationType::Line, 1, 6, 1.2f, 0.5f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(centuryO, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{-1.8f, 1.3f}, 0.0f);
  world.setFormation(cohortV, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortI, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortO, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{-1.8f, 1.3f}, 0.0f);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  auto tick = [&]() {
    UnitOrder orderV;
    orderV.type = OrderType::Engage;
    orderV.targetPosition = Vec2{1.0f, 0.0f};

    UnitOrder orderI;
    orderI.type = OrderType::Engage;
    orderI.targetPosition = Vec2{0.0f, 0.0f};
    orderI.targetFacing = kPi;

    UnitOrder orderO;  // Observer holds his post: under Engage he'd step up and join the fight.
    orderO.type = OrderType::MoveTo;
    orderO.targetPosition = Vec2{-1.8f, 1.3f};

    UnitStepInput inputV;
    inputV.unit = cohortV;
    inputV.ownOrder = orderV;
    UnitStepInput inputI;
    inputI.unit = cohortI;
    inputI.ownOrder = orderI;
    UnitStepInput inputO;
    inputO.unit = cohortO;
    inputO.ownOrder = orderO;

    world.step({inputV, inputI, inputO}, 0.2f);
  };

  for (int i = 0; i < 200 && world.soldier(victimId).state != SoldierState::Routing; ++i) tick();
  REQUIRE(world.soldier(victimId).state == SoldierState::Routing);

  bool observerReachedByVictim = false;
  bool observerEverFroze = false;
  for (int i = 0; i < 200 && !observerReachedByVictim; ++i) {
    tick();
    const float distance = (world.soldier(victimId).position - world.soldier(observerId).position).length();
    if (distance <= 1.5f) {
      observerReachedByVictim = true;
      if (world.soldier(observerId).state == SoldierState::Melee) observerEverFroze = true;
    }
  }

  REQUIRE(observerReachedByVictim);  // the scenario actually exercises the bug's precondition
  CHECK_FALSE(observerEverFroze);
}

TEST_CASE(
    "a rear-rank soldier can't reach past a living front-rank ally, but can once it dies",
    "[world][combat]") {
  // Front (rank 0) and Rear (rank 1) stand in the same file, both within
  // melee range of a lone Enemy -- but Enemy's own range is short enough
  // that it can only ever reach Front. Front is deliberately harmless (near-
  // zero hit chance, 1 damage) so it doesn't kill Enemy first; Enemy is
  // deliberately lethal against Front's 1 hp. Rear is a hard-hitting class,
  // so if it ever lands a hit, that's real proof it engaged, not proximity.
  World world(/*seed=*/3);

  SoldierClass frontClass;
  frontClass.maxHp = 1.0f;
  frontClass.meleeRange = 3.0f;
  frontClass.meleeDamage = 1.0f;
  frontClass.meleeCooldown = 1.0f;
  frontClass.skill = -10.0f;  // clamps to the 0.05 hit-chance floor
  frontClass.hasMissile = false;

  SoldierClass rearClass;
  rearClass.maxHp = 100.0f;
  rearClass.meleeRange = 3.0f;
  rearClass.meleeDamage = 50.0f;
  rearClass.meleeCooldown = 0.2f;
  rearClass.skill = 10.0f;  // clamps to the 0.95 hit-chance cap
  rearClass.hasMissile = false;

  SoldierClass enemyClass;
  enemyClass.maxHp = 50.0f;
  enemyClass.meleeRange = 1.2f;  // reaches Front (1.0m away) but not Rear (2.0m away)
  enemyClass.meleeDamage = 50.0f;
  enemyClass.meleeCooldown = 0.2f;
  enemyClass.skill = 10.0f;
  enemyClass.hasMissile = false;

  const uint16_t frontClassId = world.registerSoldierClass(frontClass);
  const uint16_t rearClassId = world.registerSoldierClass(rearClass);
  const uint16_t enemyClassId = world.registerSoldierClass(enemyClass);

  const FactionId factionLine = world.addFaction();
  const FactionId factionEnemy = world.addFaction();

  const UnitId legionL = world.addUnit(factionLine, Echelon::Legion, kInvalidUnit);
  const UnitId cohortL = world.addUnit(factionLine, Echelon::Cohort, legionL);
  const UnitId centuryL = world.addUnit(factionLine, Echelon::Century, cohortL);

  const UnitId legionE = world.addUnit(factionEnemy, Echelon::Legion, kInvalidUnit);
  const UnitId cohortE = world.addUnit(factionEnemy, Echelon::Cohort, legionE);
  const UnitId centuryE = world.addUnit(factionEnemy, Echelon::Century, cohortE);

  const SoldierId frontId = world.addSoldier(centuryL, Vec2{0.0f, 0.0f}, 0.0f, frontClassId);
  const SoldierId rearId = world.addSoldier(centuryL, Vec2{-1.0f, 0.0f}, 0.0f, rearClassId);
  const SoldierId enemyId = world.addSoldier(centuryE, Vec2{1.0f, 0.0f}, kPi, enemyClassId);

  world.setFormation(centuryL, FormationType::Line, 2, 1, 1.0f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryE, FormationType::Line, 1, 1, 1.2f, 1.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortL, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortE, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  REQUIRE(world.unit(centuryL).formation.slotToSoldier[0] == frontId);
  REQUIRE(world.unit(centuryL).formation.slotToSoldier[1] == rearId);

  auto tick = [&]() {
    UnitOrder orderL;
    orderL.type = OrderType::Engage;
    orderL.targetPosition = Vec2{0.0f, 0.0f};

    UnitOrder orderE;
    orderE.type = OrderType::Engage;
    orderE.targetPosition = Vec2{1.0f, 0.0f};
    orderE.targetFacing = kPi;

    UnitStepInput inputL;
    inputL.unit = cohortL;
    inputL.ownOrder = orderL;
    UnitStepInput inputE;
    inputE.unit = cohortE;
    inputE.ownOrder = orderE;

    world.step({inputL, inputE}, 0.2f);
  };

  bool rearHitWhileFrontAlive = false;
  for (int i = 0; i < 30 && world.soldier(frontId).state != SoldierState::Dead; ++i) {
    tick();
    for (const CombatEvent& event : world.events()) {
      if (event.attacker == rearId) rearHitWhileFrontAlive = true;
    }
  }
  REQUIRE(world.soldier(frontId).state == SoldierState::Dead);
  CHECK_FALSE(rearHitWhileFrontAlive);

  // The collapse applies at the start of the *next* tick's combat (see
  // pendingRankCollapses_), specifically so Rear can re-acquire and lock
  // onto Enemy in that same tick, before movement ever runs with the new
  // rank -- the relabeling itself should never visibly move anyone.
  const Vec2 positionBeforeCollapseTick = world.soldier(rearId).position;
  tick();
  CHECK(world.unit(centuryL).formation.slotToSoldier[0] == rearId);
  CHECK(world.soldier(rearId).rank == 0);
  CHECK(world.soldier(rearId).position.x == positionBeforeCollapseTick.x);
  CHECK(world.soldier(rearId).position.y == positionBeforeCollapseTick.y);

  bool rearLandedAHit = false;
  for (int i = 0; i < 20 && !rearLandedAHit; ++i) {
    tick();
    for (const CombatEvent& event : world.events()) {
      if (event.attacker == rearId) rearLandedAHit = true;
    }
  }
  CHECK(rearLandedAHit);
}

TEST_CASE("a decisively stronger side wins the majority of seeded duels", "[world][combat][statistical]") {
  SoldierClass strong;
  strong.skill = 0.3f;
  strong.armorReduction = 0.4f;
  strong.meleeDamage = 25.0f;

  SoldierClass weak;  // defaults

  int strongSideWins = 0;
  constexpr int kSeeds = 25;
  for (uint64_t seed = 0; seed < kSeeds; ++seed) {
    World world(seed);
    const uint16_t strongClass = world.registerSoldierClass(strong);
    const uint16_t weakClass = world.registerSoldierClass(weak);
    Duelists duel = buildDuel(world, /*soldiersPerSide=*/6, /*separation=*/1.0f, strongClass, weakClass);

    for (int tick = 0; tick < 400; ++tick) {
      engageBothSides(world, duel.cohortA, duel.cohortB, Vec2{0.0f, 0.0f}, Vec2{1.0f, 0.0f});
    }

    if (aliveCount(world, duel.centuryA) >= aliveCount(world, duel.centuryB)) ++strongSideWins;
  }

  CHECK(strongSideWins >= 18);  // expect the stronger side to win clearly more than half of 25 seeds
}
