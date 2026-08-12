#pragma once

#include "openfield/types.hpp"

namespace openfield {

// Emitted by combat resolution, cleared at the start of every tick. Pulled by
// the bindings layer for reward computation and battle logs -- see
// docs/architecture.md.
struct CombatEvent {
  SoldierId attacker = kInvalidSoldier;
  SoldierId defender = kInvalidSoldier;
  float damage = 0.0f;
  bool wasKill = false;
  bool wasPilum = false;
  bool wasFlank = false;
};

}  // namespace openfield
