#pragma once

#include "openfield/order.hpp"
#include "openfield/rng.hpp"
#include "openfield/soldier.hpp"

namespace openfield {

struct AttackOutcome {
  bool hit = false;
  bool wasFlank = false;
  float damage = 0.0f;
};

// Pure combat math, independent of World/SpatialGrid so it is directly
// unit-testable with a controlled RNG. `localAttackerAllies` /
// `localDefenderAllies` are precomputed by the caller (World::stepCombat)
// from a single spatial-grid neighbor scan around the defender -- see
// docs/combat_formulas.md for the formula and the reasoning behind each term.
AttackOutcome resolveAttack(const Soldier& attacker, const SoldierClass& attackerClass, const Soldier& defender,
                             const SoldierClass& defenderClass, FormationType defenderFormationType, bool isMissile,
                             int localAttackerAllies, int localDefenderAllies, RNG& rng, float attackerCrush = 0.0f,
                             float defenderCrush = 0.0f);

}  // namespace openfield
