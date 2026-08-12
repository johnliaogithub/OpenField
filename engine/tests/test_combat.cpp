#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include "openfield/combat.hpp"
#include "openfield/rng.hpp"

using namespace openfield;
using Catch::Approx;

namespace {

Soldier makeSoldier(Vec2 position, float facing) {
  Soldier s;
  s.position = position;
  s.facing = facing;
  s.hp = 100.0f;
  s.maxHp = 100.0f;
  return s;
}

}  // namespace

TEST_CASE("attacking from the rear lands more often than a frontal attack", "[combat]") {
  SoldierClass attackerClass;
  SoldierClass defenderClass;

  // Defender faces +x. An attacker positioned at +x relative to the defender
  // is face-to-face (frontal); at -x, behind the defender's back (rear).
  Soldier defender = makeSoldier({0.0f, 0.0f}, 0.0f);
  Soldier frontalAttacker = makeSoldier({1.0f, 0.0f}, 0.0f);
  Soldier rearAttacker = makeSoldier({-1.0f, 0.0f}, 0.0f);

  RNG rng(42);
  int frontalHits = 0;
  int rearHits = 0;
  constexpr int kTrials = 2000;
  for (int i = 0; i < kTrials; ++i) {
    if (resolveAttack(frontalAttacker, attackerClass, defender, defenderClass, FormationType::Line, false, 0, 0, rng)
            .hit) {
      ++frontalHits;
    }
    if (resolveAttack(rearAttacker, attackerClass, defender, defenderClass, FormationType::Line, false, 0, 0, rng)
            .hit) {
      ++rearHits;
    }
  }

  CHECK(rearHits > frontalHits);
}

TEST_CASE("testudo sharply reduces missile hit chance compared to Line", "[combat]") {
  SoldierClass attackerClass;
  SoldierClass defenderClass;
  Soldier defender = makeSoldier({0.0f, 0.0f}, 0.0f);
  Soldier attacker = makeSoldier({1.0f, 0.0f}, 0.0f);  // frontal

  RNG rng(7);
  int lineHits = 0;
  int testudoHits = 0;
  constexpr int kTrials = 2000;
  for (int i = 0; i < kTrials; ++i) {
    if (resolveAttack(attacker, attackerClass, defender, defenderClass, FormationType::Line, /*isMissile=*/true, 0, 0,
                       rng)
            .hit) {
      ++lineHits;
    }
    if (resolveAttack(attacker, attackerClass, defender, defenderClass, FormationType::Testudo, /*isMissile=*/true,
                       0, 0, rng)
            .hit) {
      ++testudoHits;
    }
  }

  CHECK(testudoHits < lineHits);
}

TEST_CASE("a landed hit's damage respects armor reduction and the roll range", "[combat]") {
  SoldierClass attackerClass;
  attackerClass.meleeDamage = 20.0f;
  attackerClass.skill = 0.5f;  // push hit chance high so a hit shows up quickly
  SoldierClass defenderClass;
  defenderClass.armorReduction = 0.5f;
  defenderClass.shieldBlock = 0.0f;

  Soldier defender = makeSoldier({0.0f, 0.0f}, 0.0f);
  Soldier attacker = makeSoldier({-1.0f, 0.0f}, 0.0f);  // rear, plus high skill: near-certain hit

  RNG rng(3);
  bool sawHit = false;
  for (int i = 0; i < 50 && !sawHit; ++i) {
    const AttackOutcome outcome =
        resolveAttack(attacker, attackerClass, defender, defenderClass, FormationType::Line, false, 0, 0, rng);
    if (outcome.hit) {
      sawHit = true;
      // damage = 20 * roll(0.7..1.3) * (1 - 0.5) -> in [7, 13]
      CHECK(outcome.damage >= 6.99f);
      CHECK(outcome.damage <= 13.01f);
    }
  }
  REQUIRE(sawHit);
}

TEST_CASE("local numbers advantage improves the attacker's hit chance", "[combat]") {
  SoldierClass attackerClass;
  SoldierClass defenderClass;
  Soldier defender = makeSoldier({0.0f, 0.0f}, 0.0f);
  Soldier attacker = makeSoldier({1.0f, 0.0f}, 0.0f);

  RNG rng(99);
  int outnumberedHits = 0;
  int evenHits = 0;
  constexpr int kTrials = 2000;
  for (int i = 0; i < kTrials; ++i) {
    if (resolveAttack(attacker, attackerClass, defender, defenderClass, FormationType::Line, false,
                       /*localAttackerAllies=*/6, /*localDefenderAllies=*/1, rng)
            .hit) {
      ++outnumberedHits;
    }
    if (resolveAttack(attacker, attackerClass, defender, defenderClass, FormationType::Line, false, 0, 0, rng).hit) {
      ++evenHits;
    }
  }

  CHECK(outnumberedHits > evenHits);
}
