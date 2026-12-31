#pragma once

#include <vector>

#include "openfield/echelon.hpp"
#include "openfield/formation.hpp"
#include "openfield/order.hpp"
#include "openfield/types.hpp"

namespace openfield {

enum class UnitState : uint8_t {
  Idle = 0,
  MovingToPosition = 1,
  Forming = 2,
  Engaging = 3,  // wired in M2
  Routing = 4,   // wired in M3
  Broken = 5,    // wired in M3
};

// Generic recursive command-tree node. Legion, Cohort and Century are all
// Units distinguished only by `echelon` -- there is no separate C++ type per
// echelon. Which echelons currently have an external command agent is
// World::isCommanded(echelon), a config, not a property of Unit itself. This
// is what lets a Century-level (or finer) command agent be added later as a
// config + policy change rather than a data-model rewrite.
struct Unit {
  UnitId id = kInvalidUnit;
  FactionId factionId = kInvalidFaction;
  Echelon echelon = Echelon::Century;
  UnitId parent = kInvalidUnit;     // kInvalidUnit for the Legion root
  std::vector<UnitId> children;     // empty at the lowest organizational echelon (Century)
  std::vector<SoldierId> soldiers;  // populated only at Century in v1

  Formation formation;
  UnitState state = UnitState::Idle;

  // What a superior most recently asked this unit to do. Purely informational
  // -- the simulation never acts on it directly. Surfaced to this unit's own
  // policy via observations (M4+) so a subordinate can choose to comply,
  // delay, or ignore it -- see docs/architecture.md on command compliance.
  UnitOrder receivedOrder;

  // What this unit is actually doing right now. For a commanded echelon this
  // is set directly by that unit's own agent (heuristic or, later, learned);
  // for a non-commanded echelon it is derived each tick from the parent's
  // currentOrder by World::propagateOrders(). This is the only order field
  // movement/combat ever reads.
  UnitOrder currentOrder;

  // Centuries only: seconds of charging left. `charged` until the enemy is far
  // enough away again for another run-up. See World::stepCharges.
  float chargeTime = 0.0f;
  bool charged = false;
};

struct Faction {
  FactionId id = kInvalidFaction;
  UnitId topUnit = kInvalidUnit;  // the Legion-echelon root for this faction
};

}  // namespace openfield
