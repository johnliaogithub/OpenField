#pragma once

#include <cstdint>

#include "openfield/types.hpp"

namespace openfield {

enum class SoldierState : uint8_t {
  Forming = 0,    // holding/settling into formation slot
  Advancing = 1,  // moving toward formation slot
  Throwing = 2,   // pilum-throw phase, wired in M2
  Melee = 3,      // melee combat, wired in M2
  Routing = 4,    // fleeing, wired in M3
  Dead = 5,
};

// A soldier class's baseline stats, shared across all soldiers of that class
// via Soldier::soldierClassId rather than duplicated per-soldier. Real
// historical stat tables (Roman legionary, Warband skirmisher, ...) are
// data-driven from YAML in M6 -- these are just the fields the combat model
// reads, with reasonable placeholder defaults. See docs/combat_formulas.md.
struct SoldierClass {
  float baseSpeed = 1.4f;  // m/s, roughly a marching pace
  float maxHp = 100.0f;

  float meleeRange = 1.5f;     // gladius-ish reach, meters
  float meleeDamage = 18.0f;
  float meleeCooldown = 1.0f;  // seconds between actions, melee or missile

  bool hasMissile = true;  // whether this class throws before closing to melee
  float missileRange = 15.0f;
  float missileDamage = 25.0f;

  float skill = 0.0f;            // additive hit-chance modifier
  float armorReduction = 0.15f;  // fraction of landed damage absorbed; also softens being hit
  float shieldBlock = 0.15f;     // additive hit-chance reduction against frontal attacks

  // Multiplies morale shock magnitude in World::stepMorale (regen is
  // unscaled). >1 breaks faster under pressure, <1 is steadier -- this is
  // how a faction's discipline profile (e.g. drilled legionary vs warband
  // skirmisher) differs without any per-faction branching in the engine.
  float moraleFragility = 1.0f;

  // The last stretch of an attack is run, and the first blow after it hits
  // harder. A distance of 0 means this class never charges.
  float chargeDistance = 0.0f;  // between the two front ranks, meters
  float chargeSpeed = 3.0f;     // m/s
  float chargeImpact = 0.0f;    // extra damage of that first blow: 0.5 = half as much again

  // How far a man leaves the ranks for an enemy when attacking, whatever his
  // order's aggression. 0 = he keeps formation (see kStepInReach).
  float looseReach = 0.0f;
};

struct Soldier {
  SoldierId id = kInvalidSoldier;
  UnitId parentUnit = kInvalidUnit;  // the Century this soldier belongs to
  int rank = 0;
  int file = 0;
  uint16_t soldierClassId = 0;

  Vec2 position{};
  float facing = 0.0f;

  float hp = 100.0f;
  float maxHp = 100.0f;
  float fatigue = 0.0f;  // 0 = fresh, 1 = exhausted; accumulates from exertion, penalizes speed/combat
  float morale = 1.0f;   // 1 = steady, 0 = broken; ground-truth state, see docs/combat_formulas.md

  SoldierState state = SoldierState::Forming;

  bool pilumThrown = false;

  // Waiting his turn behind a comrade who is fighting (or himself waiting),
  // instead of pressing into his back. Set each tick by World::stepMovement.
  bool held = false;
  SoldierId targetId = kInvalidSoldier;
  float attackCooldown = 0.0f;

  // Seconds until this soldier can take another "an ally near me is
  // routing" morale shock (see World::stepMorale). Panic contagion from
  // proximity is a discrete realization, not a field that keeps draining
  // morale every tick for as long as a routing ally happens to still be
  // nearby -- without this, a soldier stuck next to one lingering,
  // crowd-jammed routing comrade for several seconds took that shock every
  // single tick, which was the dominant driver of soldiers who were never
  // even hit routing within seconds of first contact.
  float routingShockCooldown = 0.0f;

  // Captured once, the tick a soldier starts Routing (see World::stepMorale)
  // -- the position it was fleeing from at that moment. stepMovement flees
  // away from this fixed point rather than continuously re-aiming at
  // whatever soldier.targetId's *current* position is: the threat is very
  // often still moving (fighting elsewhere, jostled by separation), and
  // re-deriving a direction from a moving reference every tick produced a
  // real zigzag as that reference wobbled, not a deliberate escape route.
  Vec2 fleeFromPosition{};

  // Seconds left of fighting on because there was no way out, however low his
  // morale. See World::findWayOut.
  float corneredTime = 0.0f;

  // Seconds left of standing to get his breath after he stopped running away,
  // and whether he's still on his way back to the ranks after that.
  float rallyTime = 0.0f;
  bool returning = false;
  float startledTime = 0.0f;  // seconds he keeps running after an enemy ended his rest

  // Seconds left in which his first blow still carries the weight of a charge.
  float momentum = 0.0f;

  // The enemy he has left the ranks for (pursuing, or a class with looseReach), or turned on
  // while rallying.
  SoldierId quarry = kInvalidSoldier;
};

}  // namespace openfield
