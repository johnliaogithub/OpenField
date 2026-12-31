#include <algorithm>
#include <cmath>
#include <vector>

#include <catch2/catch_test_macros.hpp>

#include "openfield/morale.hpp"
#include "openfield/world.hpp"

using namespace openfield;

namespace {

constexpr float kPi = 3.14159265358979323846f;

struct Sides {
  UnitId cohortDefender;
  UnitId cohortAttacker;
  UnitId centuryDefender;
  UnitId centuryAttacker;
};

// A small defending Century surrounded by a larger attacking one, all
// already within melee range (a generous meleeRange sidesteps precise
// geometry). Defenders get very high hp/armor so they survive long enough
// for morale, not death, to be what changes their state.
Sides buildLopsided(World& world, int defenderCount, int attackerCount) {
  SoldierClass defenderClass;
  defenderClass.maxHp = 5000.0f;
  defenderClass.armorReduction = 0.95f;
  defenderClass.hasMissile = false;

  SoldierClass attackerClass;
  attackerClass.hasMissile = false;
  attackerClass.meleeCooldown = 0.2f;  // attack every tick so morale shocks come quickly
  attackerClass.meleeRange = 3.0f;     // generous, so exact placement doesn't matter

  const uint16_t defenderClassId = world.registerSoldierClass(defenderClass);
  const uint16_t attackerClassId = world.registerSoldierClass(attackerClass);

  const FactionId factionDefender = world.addFaction();
  const FactionId factionAttacker = world.addFaction();

  const UnitId legionD = world.addUnit(factionDefender, Echelon::Legion, kInvalidUnit);
  const UnitId cohortD = world.addUnit(factionDefender, Echelon::Cohort, legionD);
  const UnitId centuryD = world.addUnit(factionDefender, Echelon::Century, cohortD);

  const UnitId legionA = world.addUnit(factionAttacker, Echelon::Legion, kInvalidUnit);
  const UnitId cohortA = world.addUnit(factionAttacker, Echelon::Cohort, legionA);
  const UnitId centuryA = world.addUnit(factionAttacker, Echelon::Century, cohortA);

  for (int i = 0; i < defenderCount; ++i) {
    world.addSoldier(centuryD, Vec2{0.0f, static_cast<float>(i) * 0.8f}, 0.0f, defenderClassId);
  }
  for (int i = 0; i < attackerCount; ++i) {
    const float spread = static_cast<float>(defenderCount) * 0.8f + 2.0f;
    const float y = -1.0f + spread * static_cast<float>(i) / static_cast<float>(attackerCount - 1);
    world.addSoldier(centuryA, Vec2{1.0f, y}, kPi, attackerClassId);
  }

  world.setFormation(centuryD, FormationType::Line, 1, defenderCount, 1.2f, 2.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryA, FormationType::Line, 1, attackerCount, 1.2f, 0.5f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortD, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);

  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});
  return {cohortD, cohortA, centuryD, centuryA};
}

void engage(World& world, UnitId cohortD, UnitId cohortA) {
  UnitOrder orderD;
  orderD.type = OrderType::Engage;
  orderD.targetPosition = {0.0f, 0.0f};

  UnitOrder orderA;
  orderA.type = OrderType::Engage;
  orderA.targetPosition = {1.0f, 0.0f};
  orderA.targetFacing = kPi;

  UnitStepInput inputD;
  inputD.unit = cohortD;
  inputD.ownOrder = orderD;

  UnitStepInput inputA;
  inputA.unit = cohortA;
  inputA.ownOrder = orderA;

  world.step({inputD, inputA}, 0.2f);
}

void hold(World& world, UnitId cohortD, UnitId cohortA) {
  UnitStepInput inputD;
  inputD.unit = cohortD;
  inputD.ownOrder = UnitOrder{};  // defaults to Hold

  UnitStepInput inputA;
  inputA.unit = cohortA;
  inputA.ownOrder = UnitOrder{};

  world.step({inputD, inputA}, 0.2f);
}

}  // namespace

TEST_CASE("sustained one-sided combat routs a soldier whose morale, not hp, gives out", "[world][morale]") {
  World world(/*seed=*/5);
  Sides sides = buildLopsided(world, /*defenderCount=*/1, /*attackerCount=*/6);

  bool routed = false;
  for (int i = 0; i < 200 && !routed; ++i) {
    engage(world, sides.cohortDefender, sides.cohortAttacker);
    if (world.soldier(0).state == SoldierState::Routing) routed = true;
  }

  CHECK(routed);
  CHECK(world.soldier(0).hp > 0.0f);  // it was morale that broke, not death
}

TEST_CASE("a routed soldier flees rather than holding its formation slot", "[world][morale]") {
  World world(/*seed=*/5);
  Sides sides = buildLopsided(world, /*defenderCount=*/1, /*attackerCount=*/6);

  for (int i = 0; i < 200 && world.soldier(0).state != SoldierState::Routing; ++i) {
    engage(world, sides.cohortDefender, sides.cohortAttacker);
  }
  REQUIRE(world.soldier(0).state == SoldierState::Routing);

  const Vec2 positionAtRoutStart = world.soldier(0).position;
  for (int i = 0; i < 10; ++i) engage(world, sides.cohortDefender, sides.cohortAttacker);

  // Attackers are at +x; fleeing from them should move the soldier toward -x.
  CHECK(world.soldier(0).position.x < positionAtRoutStart.x);
}

TEST_CASE(
    "a soldier packed in by its own allies needs lower morale to rout than one with open ground behind it",
    "[world][morale]") {
  // Two independent, geographically separate fights (far enough apart that
  // neither side's target search can see across), under identical pressure
  // (one instigator each, same stats) so their morale trajectories track
  // closely. Boxed has six stationary allies packed in behind it, in
  // roughly the direction it would flee; Free has open ground back there.
  // Both cross the *base* rout threshold at close to the same tick; only
  // Boxed should still be fighting when Free breaks.
  World world(/*seed=*/9);

  SoldierClass victimClass;
  victimClass.maxHp = 5000.0f;
  victimClass.armorReduction = 0.95f;
  victimClass.hasMissile = false;

  SoldierClass instigatorClass;
  instigatorClass.hasMissile = false;
  instigatorClass.meleeCooldown = 0.2f;
  instigatorClass.meleeRange = 3.0f;
  instigatorClass.skill = 10.0f;  // near-certain hit, keeps both trajectories tightly in step

  const uint16_t victimClassId = world.registerSoldierClass(victimClass);
  const uint16_t instigatorClassId = world.registerSoldierClass(instigatorClass);

  const FactionId factionBoxed = world.addFaction();
  const FactionId factionBoxedInstigator = world.addFaction();
  const FactionId factionFree = world.addFaction();
  const FactionId factionFreeInstigator = world.addFaction();

  const UnitId legionB = world.addUnit(factionBoxed, Echelon::Legion, kInvalidUnit);
  const UnitId cohortB = world.addUnit(factionBoxed, Echelon::Cohort, legionB);
  const UnitId centuryB = world.addUnit(factionBoxed, Echelon::Century, cohortB);

  // Boxed's cage: a *separate* Century (own Cohort), same faction, so it
  // never shares centuryB's own formation/slot-seeking math -- reusing
  // centuryB for both would reassign boxed's and the cage's rank/file via
  // setFormation's auto-layout, scrambling the deliberately hand-placed
  // geometry below. Its own formation slots are set up to exactly coincide
  // with the manual positions given to its soldiers, so cage-mates (which
  // are never in combat, hence never Melee-locked) don't drift off target.
  const UnitId legionC = world.addUnit(factionBoxed, Echelon::Legion, kInvalidUnit);
  const UnitId cohortC = world.addUnit(factionBoxed, Echelon::Cohort, legionC);
  const UnitId centuryC = world.addUnit(factionBoxed, Echelon::Century, cohortC);

  const UnitId legionBI = world.addUnit(factionBoxedInstigator, Echelon::Legion, kInvalidUnit);
  const UnitId cohortBI = world.addUnit(factionBoxedInstigator, Echelon::Cohort, legionBI);
  const UnitId centuryBI = world.addUnit(factionBoxedInstigator, Echelon::Century, cohortBI);

  const UnitId legionF = world.addUnit(factionFree, Echelon::Legion, kInvalidUnit);
  const UnitId cohortF = world.addUnit(factionFree, Echelon::Cohort, legionF);
  const UnitId centuryF = world.addUnit(factionFree, Echelon::Century, cohortF);

  const UnitId legionFI = world.addUnit(factionFreeInstigator, Echelon::Legion, kInvalidUnit);
  const UnitId cohortFI = world.addUnit(factionFreeInstigator, Echelon::Cohort, legionFI);
  const UnitId centuryFI = world.addUnit(factionFreeInstigator, Echelon::Century, cohortFI);

  // Boxed cluster, near the origin. Boxed itself at (0,0) facing its
  // instigator at (1,0); six cage-mates packed at x=-1 (behind, where Boxed
  // would flee to) are all well within kEscapeCheckRadius and the escape
  // cone regardless of their small y-spread.
  const SoldierId boxedId = world.addSoldier(centuryB, Vec2{0.0f, 0.0f}, 0.0f, victimClassId);
  for (int i = 0; i < 6; ++i) {
    const float y = -1.5f + static_cast<float>(i) * 0.6f;
    world.addSoldier(centuryC, Vec2{-1.0f, y}, 0.0f, victimClassId);
  }
  world.addSoldier(centuryBI, Vec2{1.0f, 0.0f}, kPi, instigatorClassId);

  // Free cluster, far away -- just the victim and its instigator, nothing else nearby.
  const SoldierId freeId = world.addSoldier(centuryF, Vec2{100.0f, 0.0f}, 0.0f, victimClassId);
  world.addSoldier(centuryFI, Vec2{101.0f, 0.0f}, kPi, instigatorClassId);

  world.setFormation(centuryB, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{0.0f, 0.0f}, 0.0f);
  // files=6, fileSpacing=0.6, anchor.y=0 reproduces exactly the y=-1.5..1.5
  // step-0.6 spread given above -- see slotOffset/slotWorldPosition.
  world.setFormation(centuryC, FormationType::Line, 1, 6, 1.2f, 0.6f, Vec2{-1.0f, 0.0f}, 0.0f);
  world.setFormation(centuryBI, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(centuryF, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{100.0f, 0.0f}, 0.0f);
  world.setFormation(centuryFI, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{101.0f, 0.0f}, kPi);
  world.setFormation(cohortB, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortC, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{-1.0f, 0.0f}, 0.0f);
  world.setFormation(cohortBI, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortF, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{100.0f, 0.0f}, 0.0f);
  world.setFormation(cohortFI, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{101.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  auto tick = [&]() {
    UnitOrder orderB;
    orderB.type = OrderType::Engage;
    orderB.targetPosition = Vec2{0.0f, 0.0f};
    UnitOrder orderC;
    orderC.type = OrderType::Engage;
    orderC.targetPosition = Vec2{-1.0f, 0.0f};
    UnitOrder orderBI;
    orderBI.type = OrderType::Engage;
    orderBI.targetPosition = Vec2{1.0f, 0.0f};
    orderBI.targetFacing = kPi;
    UnitOrder orderF;
    orderF.type = OrderType::Engage;
    orderF.targetPosition = Vec2{100.0f, 0.0f};
    UnitOrder orderFI;
    orderFI.type = OrderType::Engage;
    orderFI.targetPosition = Vec2{101.0f, 0.0f};
    orderFI.targetFacing = kPi;

    UnitStepInput inputB;
    inputB.unit = cohortB;
    inputB.ownOrder = orderB;
    UnitStepInput inputC;
    inputC.unit = cohortC;
    inputC.ownOrder = orderC;
    UnitStepInput inputBI;
    inputBI.unit = cohortBI;
    inputBI.ownOrder = orderBI;
    UnitStepInput inputF;
    inputF.unit = cohortF;
    inputF.ownOrder = orderF;
    UnitStepInput inputFI;
    inputFI.unit = cohortFI;
    inputFI.ownOrder = orderFI;

    world.step({inputB, inputC, inputBI, inputF, inputFI}, 0.2f);
  };

  // Track both fights in one pass. Free routing at all is a loose sanity
  // check that the base setup works (not timing-coupled to Boxed -- the two
  // fights draw from the same shared RNG stream in soldier-index order, so
  // their hit/miss sequences aren't correlated tick-for-tick). The precise,
  // non-racy check is Boxed's: at the exact tick its morale first dips below
  // the *base* rout threshold, it must still not be routing. That's
  // guaranteed by construction, not just likely -- a single instigator
  // lands at most one hit-taken shock per tick (kMoraleShockHitTaken =
  // 0.08), too small to carry morale across both the base threshold (0.15)
  // and Boxed's much lower effective one (0.15 * (1 - 0.65) = 0.0525) in
  // the same tick, so catching the first crossing of the base threshold is
  // enough to prove Boxed's effective threshold is genuinely lower.
  bool freeRouted = false;
  bool boxedCrossedBaseThreshold = false;
  bool boxedRoutedAtCrossing = false;
  for (int i = 0; i < 100 && !(freeRouted && boxedCrossedBaseThreshold); ++i) {
    tick();
    if (world.soldier(freeId).state == SoldierState::Routing) freeRouted = true;
    if (!boxedCrossedBaseThreshold && world.soldier(boxedId).morale < kRoutMoraleThreshold) {
      boxedCrossedBaseThreshold = true;
      boxedRoutedAtCrossing = world.soldier(boxedId).state == SoldierState::Routing;
    }
  }

  REQUIRE(freeRouted);
  REQUIRE(boxedCrossedBaseThreshold);
  CHECK_FALSE(boxedRoutedAtCrossing);
}

TEST_CASE("a routed soldier rallies once morale recovers away from combat", "[world][morale]") {
  // Needs more than one defender: with a single-soldier Century, that
  // soldier routing makes the Century instantly 100% routing -> Broken,
  // which by design blocks rallying (see the Broken test below). Use five
  // defenders, but only cluster attackers near defender 0 (default, tighter
  // meleeRange) so only it takes hits and the Century itself never breaks.
  World world(/*seed=*/5);
  SoldierClass defenderClass;
  defenderClass.maxHp = 5000.0f;
  defenderClass.armorReduction = 0.95f;
  defenderClass.hasMissile = false;

  SoldierClass attackerClass;
  attackerClass.hasMissile = false;
  attackerClass.meleeCooldown = 0.2f;

  const uint16_t defenderClassId = world.registerSoldierClass(defenderClass);
  const uint16_t attackerClassId = world.registerSoldierClass(attackerClass);

  const FactionId factionDefender = world.addFaction();
  const FactionId factionAttacker = world.addFaction();
  const UnitId legionD = world.addUnit(factionDefender, Echelon::Legion, kInvalidUnit);
  const UnitId cohortD = world.addUnit(factionDefender, Echelon::Cohort, legionD);
  const UnitId centuryD = world.addUnit(factionDefender, Echelon::Century, cohortD);
  const UnitId legionA = world.addUnit(factionAttacker, Echelon::Legion, kInvalidUnit);
  const UnitId cohortA = world.addUnit(factionAttacker, Echelon::Cohort, legionA);
  const UnitId centuryA = world.addUnit(factionAttacker, Echelon::Century, cohortA);

  // Defenders are spaced well beyond any span 6 mutually-separating attackers
  // could ever spread to (stepSeparation pushes soldiers apart with nothing
  // pulling melee-locked attackers back together, so a tightly-packed start
  // drifts wider over time) -- otherwise attacker drift could reach defender
  // 1 and rout it too, which would break the Century and permanently block
  // defender 0's rally below.
  constexpr int kDefenderCount = 5;
  constexpr float kDefenderSpacing = 12.0f;
  for (int i = 0; i < kDefenderCount; ++i) {
    world.addSoldier(centuryD, Vec2{0.0f, static_cast<float>(i) * kDefenderSpacing}, 0.0f, defenderClassId);
  }
  for (int i = 0; i < 6; ++i) {
    world.addSoldier(centuryA, Vec2{1.0f, -0.3f + 0.12f * static_cast<float>(i)}, kPi, attackerClassId);
  }
  world.setFormation(centuryD, FormationType::Line, 1, kDefenderCount, 1.2f, kDefenderSpacing, Vec2{0.0f, 0.0f},
                      0.0f);
  world.setFormation(centuryA, FormationType::Line, 1, 6, 1.2f, 0.12f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortD, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  for (int i = 0; i < 200 && world.soldier(0).state != SoldierState::Routing; ++i) {
    engage(world, cohortD, cohortA);
  }
  REQUIRE(world.soldier(0).state == SoldierState::Routing);
  REQUIRE(world.unit(centuryD).state != UnitState::Broken);  // only 1/5 routing -- the Century itself is fine

  for (int i = 0; i < 500; ++i) hold(world, cohortD, cohortA);

  CHECK(world.soldier(0).state == SoldierState::Forming);
  CHECK(world.soldier(0).morale > 0.3f);
}

TEST_CASE("higher moraleFragility routs a soldier faster under identical punishment", "[world][morale]") {
  // Two otherwise-identical single-soldier defending Centuries, one fragile
  // (e.g. a Warband-flavored config) and one steady (e.g. Roman), each hit
  // by their own copy of the same attacker Century. This is exactly the
  // mechanism M6's faction configs rely on to differ without any per-faction
  // branching in the engine -- see docs/combat_formulas.md.
  auto ticksToRout = [](float fragility) {
    World world(/*seed=*/9);
    SoldierClass defenderClass;
    defenderClass.maxHp = 5000.0f;
    defenderClass.armorReduction = 0.95f;
    defenderClass.hasMissile = false;
    defenderClass.moraleFragility = fragility;

    SoldierClass attackerClass;
    attackerClass.hasMissile = false;
    attackerClass.meleeCooldown = 0.2f;
    attackerClass.meleeRange = 3.0f;

    const uint16_t defenderClassId = world.registerSoldierClass(defenderClass);
    const uint16_t attackerClassId = world.registerSoldierClass(attackerClass);

    const FactionId factionD = world.addFaction();
    const FactionId factionA = world.addFaction();
    const UnitId legionD = world.addUnit(factionD, Echelon::Legion, kInvalidUnit);
    const UnitId cohortD = world.addUnit(factionD, Echelon::Cohort, legionD);
    const UnitId centuryD = world.addUnit(factionD, Echelon::Century, cohortD);
    const UnitId legionA = world.addUnit(factionA, Echelon::Legion, kInvalidUnit);
    const UnitId cohortA = world.addUnit(factionA, Echelon::Cohort, legionA);
    const UnitId centuryA = world.addUnit(factionA, Echelon::Century, cohortA);

    world.addSoldier(centuryD, Vec2{0.0f, 0.0f}, 0.0f, defenderClassId);
    for (int i = 0; i < 6; ++i) {
      world.addSoldier(centuryA, Vec2{1.0f, -0.5f + 0.2f * static_cast<float>(i)}, kPi, attackerClassId);
    }
    world.setFormation(centuryD, FormationType::Line, 1, 1, 1.2f, 2.0f, Vec2{0.0f, 0.0f}, 0.0f);
    world.setFormation(centuryA, FormationType::Line, 1, 6, 1.2f, 0.2f, Vec2{1.0f, 0.0f}, kPi);
    world.setFormation(cohortD, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
    world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
    world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

    for (int i = 0; i < 3000; ++i) {
      engage(world, cohortD, cohortA);
      if (world.soldier(0).state == SoldierState::Routing) return i;
    }
    return -1;
  };

  const int fragileTicks = ticksToRout(2.0f);
  const int steadyTicks = ticksToRout(0.3f);
  REQUIRE(fragileTicks >= 0);
  REQUIRE(steadyTicks >= 0);
  CHECK(fragileTicks < steadyTicks);
}

TEST_CASE(
    "a routing soldier's flee direction stays fixed even as its last combat target keeps moving",
    "[world][morale][movement]") {
  World world(/*seed=*/5);
  Sides sides = buildLopsided(world, /*defenderCount=*/1, /*attackerCount=*/6);

  for (int i = 0; i < 200 && world.soldier(0).state != SoldierState::Routing; ++i) {
    engage(world, sides.cohortDefender, sides.cohortAttacker);
  }
  REQUIRE(world.soldier(0).state == SoldierState::Routing);

  const Vec2 capturedAt = world.soldier(0).fleeFromPosition;

  // Attackers are still under an Engage order (they keep advancing/jostling
  // via separation) for several more ticks, so soldier(0)'s last combat
  // target is a genuinely moving reference point -- fleeFromPosition must
  // not follow it, or the flee direction zigzags every tick as the
  // reference wobbles (the exact bug this field was added to fix).
  for (int i = 0; i < 20 && world.soldier(0).state == SoldierState::Routing; ++i) {
    engage(world, sides.cohortDefender, sides.cohortAttacker);
    CHECK(world.soldier(0).fleeFromPosition.x == capturedAt.x);
    CHECK(world.soldier(0).fleeFromPosition.y == capturedAt.y);
  }
}

TEST_CASE(
    "simultaneous nearby deaths shock a bystander at most once per tick, not once per death",
    "[world][morale]") {
  // Two "sacrifice" defenders, each paired with its own attacker close
  // enough to be its nearest enemy but too far from the third ("canary")
  // defender to ever target it directly. High skill/low armor makes near-
  // certain, one-hit kills so both sacrifices very likely die in the same
  // tick; the canary sits within kMoraleShockRadius of both but is never
  // hit itself, so any morale it loses can only be from ally-death shocks.
  World world(/*seed=*/9);

  SoldierClass fragileDefender;
  fragileDefender.maxHp = 1.0f;
  fragileDefender.armorReduction = 0.0f;
  fragileDefender.hasMissile = false;

  SoldierClass lethalAttacker;
  lethalAttacker.hasMissile = false;
  lethalAttacker.meleeCooldown = 0.2f;
  lethalAttacker.meleeRange = 1.5f;
  lethalAttacker.meleeDamage = 50.0f;
  lethalAttacker.skill = 10.0f;  // saturates hit chance at the 0.95 cap

  const uint16_t defenderClassId = world.registerSoldierClass(fragileDefender);
  const uint16_t attackerClassId = world.registerSoldierClass(lethalAttacker);

  const FactionId factionDefender = world.addFaction();
  const FactionId factionAttacker = world.addFaction();

  const UnitId legionD = world.addUnit(factionDefender, Echelon::Legion, kInvalidUnit);
  const UnitId cohortD = world.addUnit(factionDefender, Echelon::Cohort, legionD);
  const UnitId centuryD = world.addUnit(factionDefender, Echelon::Century, cohortD);

  const UnitId legionA = world.addUnit(factionAttacker, Echelon::Legion, kInvalidUnit);
  const UnitId cohortA = world.addUnit(factionAttacker, Echelon::Cohort, legionA);
  const UnitId centuryA = world.addUnit(factionAttacker, Echelon::Century, cohortA);

  // id 0/1 = sacrifices, id 2 = canary -- all mutually within kMoraleShockRadius
  // (6m), but the canary (y=1.5) is 1.8m from each attacker, outside their 1.5m
  // melee range, so it's never a valid nearest-enemy target.
  world.addSoldier(centuryD, Vec2{0.0f, 0.0f}, 0.0f, defenderClassId);   // sacrifice 1 (id 0)
  world.addSoldier(centuryD, Vec2{0.0f, 3.0f}, 0.0f, defenderClassId);   // sacrifice 2 (id 1)
  world.addSoldier(centuryD, Vec2{0.0f, 1.5f}, 0.0f, defenderClassId);   // canary      (id 2)
  world.addSoldier(centuryA, Vec2{1.0f, 0.0f}, kPi, attackerClassId);
  world.addSoldier(centuryA, Vec2{1.0f, 3.0f}, kPi, attackerClassId);

  world.setFormation(centuryD, FormationType::Line, 1, 3, 1.5f, 1.5f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryA, FormationType::Line, 1, 2, 1.5f, 1.5f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortD, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  bool bothDiedSameTick = false;
  float canaryMoraleBeforeThatTick = 1.0f;
  for (int i = 0; i < 20 && !bothDiedSameTick; ++i) {
    const float canaryMoraleBefore = world.soldier(2).morale;
    engage(world, cohortD, cohortA);
    const bool sacrifice0Dead = world.soldier(0).state == SoldierState::Dead;
    const bool sacrifice1Dead = world.soldier(1).state == SoldierState::Dead;
    if (sacrifice0Dead && sacrifice1Dead && canaryMoraleBefore >= 0.999f) {
      bothDiedSameTick = true;
      canaryMoraleBeforeThatTick = canaryMoraleBefore;
    }
  }

  REQUIRE(bothDiedSameTick);
  const float canaryDrop = canaryMoraleBeforeThatTick - world.soldier(2).morale;
  // One ally-death shock (0.05, default fragility 1.0), plus at most one
  // tick's regen offsetting it slightly -- comfortably less than two shocks
  // (0.10) even accounting for that. Before the saturation fix this was ~2x
  // kMoraleShockAllyDeath since both simultaneous deaths applied separately.
  CHECK(canaryDrop < 1.5f * kMoraleShockAllyDeath);
}

TEST_CASE("a Century breaks once a majority of it is routing", "[world][morale]") {
  World world(/*seed=*/5);
  Sides sides = buildLopsided(world, /*defenderCount=*/2, /*attackerCount=*/8);

  bool broken = false;
  for (int i = 0; i < 500 && !broken; ++i) {
    engage(world, sides.cohortDefender, sides.cohortAttacker);
    if (world.unit(sides.centuryDefender).state == UnitState::Broken) broken = true;
  }

  CHECK(broken);
}

TEST_CASE(
    "the side actually winning a fight keeps its morale up, not just the side avoiding damage",
    "[world][morale]") {
  // A symmetric-count, asymmetric-*strength* duel (both sides can hit each
  // other, unlike buildLopsided's one-sided setup): Strong should land more
  // hits than it takes. Before kMoraleBoostHitLanded/kMoraleBoostAllyKill,
  // morale only ever had a downside for whoever was actually getting hit --
  // with nothing on the other side of the same exchange to offset it, two
  // otherwise-matched forces drifted toward routing together regardless of
  // which one was actually winning a given local fight. This is what that
  // mechanism is for: the side actually winning should end the fight with
  // visibly higher average morale than the side actually losing, not just a
  // symmetric mutual decline.
  World world(/*seed=*/17);

  SoldierClass strong;
  strong.skill = 0.3f;
  strong.armorReduction = 0.3f;
  strong.meleeDamage = 22.0f;
  strong.meleeCooldown = 0.6f;
  strong.hasMissile = false;

  SoldierClass weak;  // defaults
  weak.hasMissile = false;

  const uint16_t strongClassId = world.registerSoldierClass(strong);
  const uint16_t weakClassId = world.registerSoldierClass(weak);

  const FactionId factionStrong = world.addFaction();
  const FactionId factionWeak = world.addFaction();

  const UnitId legionS = world.addUnit(factionStrong, Echelon::Legion, kInvalidUnit);
  const UnitId cohortS = world.addUnit(factionStrong, Echelon::Cohort, legionS);
  const UnitId centuryS = world.addUnit(factionStrong, Echelon::Century, cohortS);

  const UnitId legionW = world.addUnit(factionWeak, Echelon::Legion, kInvalidUnit);
  const UnitId cohortW = world.addUnit(factionWeak, Echelon::Cohort, legionW);
  const UnitId centuryW = world.addUnit(factionWeak, Echelon::Century, cohortW);

  constexpr int kPerSide = 6;
  for (int i = 0; i < kPerSide; ++i) {
    world.addSoldier(centuryS, Vec2{0.0f, static_cast<float>(i)}, 0.0f, strongClassId);
    world.addSoldier(centuryW, Vec2{1.0f, static_cast<float>(i)}, kPi, weakClassId);
  }
  world.setFormation(centuryS, FormationType::Line, 1, kPerSide, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryW, FormationType::Line, 1, kPerSide, 1.2f, 1.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setFormation(cohortS, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortW, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{1.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});

  auto tick = [&]() {
    UnitOrder orderS;
    orderS.type = OrderType::Engage;
    orderS.targetPosition = Vec2{0.0f, 0.0f};
    UnitOrder orderW;
    orderW.type = OrderType::Engage;
    orderW.targetPosition = Vec2{1.0f, 0.0f};
    orderW.targetFacing = kPi;

    UnitStepInput inputS;
    inputS.unit = cohortS;
    inputS.ownOrder = orderS;
    UnitStepInput inputW;
    inputW.unit = cohortW;
    inputW.ownOrder = orderW;

    world.step({inputS, inputW}, 0.2f);
  };

  for (int i = 0; i < 200; ++i) tick();

  auto averageMorale = [&](UnitId centuryId) {
    float sum = 0.0f;
    int alive = 0;
    for (SoldierId id : world.unit(centuryId).soldiers) {
      const Soldier& soldier = world.soldier(id);
      if (soldier.state == SoldierState::Dead) continue;
      sum += soldier.morale;
      ++alive;
    }
    return alive > 0 ? sum / static_cast<float>(alive) : 0.0f;
  };

  CHECK(averageMorale(centuryS) > averageMorale(centuryW));
}

namespace {

// One badly shaken Century in the middle of a ring of enemies, `gapDegrees`
// of it left open toward -y. The ring is far enough out that nobody fights
// yet: whether men run is purely about whether there's somewhere to go.
struct Ring {
  UnitId cohortInside;
  UnitId cohortRing;
  std::vector<SoldierId> inside;
  std::vector<SoldierId> ring;
};

Ring buildRing(World& world, float gapDegrees) {
  SoldierClass shaken;
  shaken.hasMissile = false;
  shaken.moraleFragility = 40.0f;  // the first shock breaks him
  shaken.maxHp = 5000.0f;
  SoldierClass steady;
  steady.hasMissile = false;
  steady.maxHp = 5000.0f;
  steady.meleeRange = 2.0f;
  const uint16_t shakenId = world.registerSoldierClass(shaken);
  const uint16_t steadyId = world.registerSoldierClass(steady);

  UnitId cohorts[2];
  UnitId centuries[2];
  for (int side = 0; side < 2; ++side) {
    const FactionId faction = world.addFaction();
    const UnitId legion = world.addUnit(faction, Echelon::Legion, kInvalidUnit);
    cohorts[side] = world.addUnit(faction, Echelon::Cohort, legion);
    centuries[side] = world.addUnit(faction, Echelon::Century, cohorts[side]);
  }
  Ring result{cohorts[0], cohorts[1], {}, {}};
  for (int i = 0; i < 4; ++i) {
    const float angle = kPi / 2.0f * static_cast<float>(i);
    result.inside.push_back(world.addSoldier(centuries[0], Vec2{std::cos(angle), std::sin(angle)}, angle, shakenId));
  }
  for (int degrees = 0; degrees < 360; degrees += 10) {
    const float fromGap = std::abs(std::remainder(static_cast<float>(degrees) - 270.0f, 360.0f));
    if (fromGap < gapDegrees / 2.0f) continue;
    const float angle = static_cast<float>(degrees) * kPi / 180.0f;
    result.ring.push_back(
        world.addSoldier(centuries[1], Vec2{2.6f * std::cos(angle), 2.6f * std::sin(angle)}, angle + kPi, steadyId));
  }
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});
  return result;
}

int running(const World& world, const std::vector<SoldierId>& men) {
  int count = 0;
  for (SoldierId id : men) count += world.soldier(id).state == SoldierState::Routing;
  return count;
}

}  // namespace

TEST_CASE("surrounded men fight on instead of running into the enemy", "[world][morale][surrounded]") {
  World world(/*seed=*/3);
  const Ring ring = buildRing(world, /*gapDegrees=*/0.0f);

  bool broken = false;
  bool fought = false;
  for (int i = 0; i < 100; ++i) {
    engage(world, ring.cohortInside, ring.cohortRing);
    REQUIRE(running(world, ring.inside) == 0);
    for (SoldierId id : ring.inside) {
      const bool spent = world.soldier(id).morale < kRoutMoraleThreshold;
      broken = broken || spent;
      fought = fought || (spent && world.soldier(id).state == SoldierState::Melee);
    }
  }
  CHECK(broken);  // or this shows nothing
  CHECK(fought);
}

TEST_CASE("men with one way out take it", "[world][morale][surrounded]") {
  World world(/*seed=*/3);
  const Ring ring = buildRing(world, /*gapDegrees=*/140.0f);

  int fled = 0;
  for (int i = 0; i < 100; ++i) {
    engage(world, ring.cohortInside, ring.cohortRing);
    fled = std::max(fled, running(world, ring.inside));
  }
  CHECK(fled == static_cast<int>(ring.inside.size()));
  for (SoldierId id : ring.inside) CHECK(world.soldier(id).position.y < -3.0f);
}
