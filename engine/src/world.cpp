#include "openfield/world.hpp"

#include <algorithm>
#include <array>
#include <numbers>
#include <chrono>
#include <cmath>
#include <limits>
#include <iostream>

#include "openfield/combat.hpp"
#include "openfield/morale.hpp"

namespace openfield {

namespace {

// Within this distance a soldier is considered "in" its slot (Forming) rather
// than still closing on it (Advancing). Tunable -- see docs/combat_formulas.md.
constexpr float kFormingTolerance = 0.15f;
constexpr float kArrivalEpsilon = 1e-4f;
constexpr float kTurnRate = 4.0f;  // radians per second: about-face takes 0.8 s
// This close to his place a man steps sideways or back without turning.
constexpr float kShuffleDistance = 2.0f;

// Radius around a defender used to count nearby allies-of-attacker vs
// allies-of-defender for the local numbers-advantage combat term.
constexpr float kLocalSupportRadius = 5.0f;
// combatGrid_'s bucket size -- deliberately small and independent of any
// specific query's radius now that SpatialGrid::forEachNear scans however
// many cells a given call's radius actually needs. Coupling this to the
// largest radius any caller ever needed (missile range, ~15m) used to force
// *every* query -- including the far more frequent melee-range ones -- to
// scan a 45m-per-side neighborhood regardless of how far it actually needed
// to see. See docs/architecture.md.
constexpr float kCombatCellSize = 2.0f;

// Minimum center-to-center distance between two living soldiers. Below this,
// stepSeparation pushes them apart -- a lightweight boids-style repulsion,
// not rigid-body physics, but enough that soldiers can't stack on top of
// each other or walk straight through an opposing line without any gap.
// Comfortably smaller than typical file spacing (~1.0m) so soldiers holding
// formation don't constantly jostle against their own neighbors.
constexpr float kMinSoldierSeparation = 0.6f;

// How packed a man is by his own side: comrades of any unit within
// kCrushRadius. One is ordinary jostling, 1 + kCrushFullCount is a full crush.
// The radius is well inside formation spacing, so a tidy formation scores 0.
constexpr float kCrushRadius = 0.8f;
constexpr float kCrushFullCount = 3.0f;

// Comrades drift apart when closer than this, gently: enemy pressure or a rout
// can still force them together.
constexpr float kElbowRoom = 1.0f;
constexpr float kElbowRoomStrength = 0.15f;

// A marching man who finds another friendly Century in his way walks round it.
constexpr float kDetourRadius = 2.2f;
constexpr float kDetourConeCosine = 0.3f;
constexpr float kDetourFullCount = 2.0f;

// He waits rather than step closer than this to a fighting or waiting comrade.
// At least his formation's own rank spacing (and a little, to stop in time), or
// a block that halts to fight bunches up and out-supports one that stood still.
constexpr float kHoldDistance = 1.15f;
constexpr float kHoldRankSpacings = 1.05f;
constexpr float kHoldConeCosine = 0.7f;

// An attacking man leaves his place for an enemy this close, times his order's
// aggression (0 = never leave it, 0.6 = an ordinary attack: 3 m).
constexpr float kStepInReach = 5.0f;
// ...if no comrade already stands this close to the spot he'd fight from. Less
// than this and a second rank squeezes between the men of the first.
constexpr float kFightingRoom = 0.9f;

// Loose fighters look for an enemy with an open path to him this often, among
// this many of the nearest. Both only limit the work; staggered by id.
constexpr int kQuarryCheckTicks = 4;
constexpr std::size_t kQuarryCandidates = 8;

// A charge ends this long after it should have hit, and the next one needs the
// enemy to have been this much further off than the charge distance.
constexpr float kChargeOverrunSeconds = 3.0f;
constexpr float kChargeResetDistance = 15.0f;
constexpr float kMomentumSeconds = 1.5f;  // how long a man's run still tells

// Running for your life, and running after such a man, against a walk. Tiredness
// slows a desperate runner, or one sent in pursuit, only by kRunFatigueDrag.
constexpr float kFleeMultiplier = 2.1f;
constexpr float kPursuitMultiplier = 3.0f;
constexpr float kRunFatigueDrag = 0.25f;
constexpr float kPursuitReach = 25.0f;

// A man who stops running away stands this long, then jogs back to his place
// and slows to a walk over the last stretch.
constexpr float kRallySeconds = 8.0f;
constexpr float kJogMultiplier = 1.7f;
constexpr float kJogSlowsFrom = 15.0f;
constexpr float kJogEnds = 3.0f;
// An enemy this near ends his rest: he fights if his side has the numbers there,
// and runs again if not. He only stops running with nobody this far round him.
constexpr float kRallyAlarm = 10.0f;
constexpr float kRallySafe = 15.0f;
constexpr int kRallyCheckTicks = 2;
constexpr float kStartledSeconds = 5.0f;  // or he'd stop and start again every second

// Fatigue rises while actively exerting (marching, fighting, throwing,
// fleeing) and recovers while resting in formation (Forming). Recovery is
// deliberately slower than the rise -- a soldier tires out faster than it
// catches its breath. ~50s of continuous exertion reaches full fatigue;
// Dead soldiers are untouched. See docs/combat_formulas.md.
constexpr float kFatigueGainPerSecond = 0.02f;  // fighting, throwing or fleeing
constexpr float kFatigueGainMarchingPerSecond = 0.001f;
constexpr float kFatigueRecoveryPerSecond = 0.01f;

// A candidate enemy within melee range is not a valid target if a living
// ally of the attacker's own faction sits within this corridor half-width of
// the straight line between them -- roughly a soldier's shoulder width, see
// escapeBlockFraction and the occlusion check in stepCombat below.
constexpr float kBodyHalfWidth = 0.35f;
// How far from either endpoint of that line counts as "meaningfully
// between" the two, rather than someone standing right next to the attacker
// or defender.
constexpr float kOcclusionEndMargin = 0.15f;

// How far behind a soldier (roughly, in the direction it would flee) counts
// toward "boxed in" for escapeBlockFraction. Wide enough to reach 2 ranks
// behind even a Warband-style shallow, loosely-spaced formation (6 ranks at
// 1.6 m spacing, see tribal_warband.yaml) -- a tighter radius tuned only
// against a dense 8-rank Roman-style line barely ever saturated in practice
// against the faction that actually needs to rout, making the whole
// mechanism nearly invisible at real battle density. See
// docs/combat_formulas.md for the before/after measurement.
constexpr float kEscapeCheckRadius = 4.5f;
// cos of the half-angle of the cone behind a soldier that counts as
// "blocking its escape route" -- ~0.3 is roughly a 108-degree-wide cone.
constexpr float kEscapeConeCosine = 0.3f;
// This many living allies packed into that cone counts as fully cornered.
constexpr float kEscapeFullBlockCount = 3.0f;
// A fully cornered soldier needs this much less morale margin to rout --
// i.e. its effective rout threshold drops to (1 - this) of the normal one.
constexpr float kEscapeThresholdReduction = 0.75f;

// Surrounded men don't run: there's nowhere to go. A gap is a direction with
// no fighting enemy inside this distance and angle. The distance has to reach
// the ring from the middle of an encircled Century, not just its edge.
constexpr float kWayOutRadius = 15.0f;
constexpr float kWayOutHalfAngle = std::numbers::pi_v<float> / 6.0f;
constexpr int kWayOutDirections = 16;
// A cornered man fights at least this long before looking for a gap again, so
// he doesn't flicker between fighting and fleeing as the ring shifts.
constexpr float kCorneredSeconds = 3.0f;
// Men already running look ahead this often. Staggered by id.
constexpr int kWayOutCheckTicks = 3;

// Crowd drag: how far ahead of a moving soldier counts as "in the way".
constexpr float kCrowdCheckRadius = 1.5f;
// cos of the half-angle of the forward cone that counts as "in the way" --
// ~0.5 is roughly a 120-degree-wide cone, wide enough to catch someone just
// off to one side who'd still have to be shouldered past.
constexpr float kCrowdConeCosine = 0.5f;
// Fractional speed lost per living body found in that cone.
constexpr float kCrowdDragPerNeighbor = 0.15f;
// Even in a packed crowd, movement never fully stalls -- someone determined
// enough (a soldier fleeing for its life) always makes *some* headway
// squeezing through, just slowly, rather than the previous all-or-nothing
// behavior (full-speed attempt each tick, shoved back by stepSeparation)
// that could leave a soldier jammed in place for seconds at a time.
constexpr float kCrowdDragMinSpeedFraction = 0.15f;

// Minimum time between "an ally near me is routing" shocks to the same
// soldier -- see Soldier::routingShockCooldown and stepMorale.
constexpr float kRoutingShockCooldownSeconds = 2.5f;

bool isExertingState(SoldierState state) {
  return state == SoldierState::Advancing || state == SoldierState::Melee ||
         state == SoldierState::Throwing || state == SoldierState::Routing;
}

// Candidate target gathered by stepCombat's per-attacker search. Declared at
// namespace scope (not inside the loop body) purely so the vector that holds
// them can be hoisted out of World::stepCombat's per-soldier loop and reused
// tick to tick instead of heap-allocating a fresh one for every one of
// (soldiers x ticks) iterations -- see stepCombat.
struct Candidate {
  SoldierId id;
  float distance;
};

constexpr float kPi = 3.14159265358979323846f;

// A deterministic push direction for two soldiers found to be exactly
// coincident (delta has no direction to normalize). Both sides of the pair
// compute this from the same (min id, max id) hash, then the higher-id
// soldier flips it by pi -- so the pair always pushes apart along the same
// line rather than depending on iteration order or, worse, both ending up
// pushed the same way.
Vec2 coincidentSeparationDirection(SoldierId a, SoldierId b) {
  const SoldierId lo = std::min(a, b);
  const SoldierId hi = std::max(a, b);
  const uint32_t hash = (lo * 2654435761u) ^ (hi * 40503u);
  float angle = static_cast<float>(hash % 360u) * (kPi / 180.0f);
  if (a > b) angle += kPi;
  return {std::cos(angle), std::sin(angle)};
}

bool isPositional(OrderType type) {
  return type == OrderType::MoveTo || type == OrderType::Engage || type == OrderType::Retreat ||
         type == OrderType::Face;
}

float formationSpeedMultiplier(FormationType type) {
  switch (type) {
    case FormationType::Column:
      return 1.15f;  // marching order, faster
    case FormationType::Testudo:
      return 0.45f;  // tight and slow
    case FormationType::Line:
    default:
      return 1.0f;
  }
}

float fatiguePenalty(float fatigue) {
  return 1.0f - 0.5f * std::clamp(fatigue, 0.0f, 1.0f);  // up to 50% slower when exhausted
}

}  // namespace

World::World(uint64_t seed) : rng_(seed) {}

FactionId World::addFaction() {
  const FactionId id = static_cast<FactionId>(factions_.size());
  factions_.push_back(Faction{id, kInvalidUnit});
  return id;
}

UnitId World::addUnit(FactionId factionId, Echelon echelon, UnitId parent) {
  const UnitId id = static_cast<UnitId>(units_.size());
  Unit unit;
  unit.id = id;
  unit.factionId = factionId;
  unit.echelon = echelon;
  unit.parent = parent;
  units_.push_back(unit);

  if (parent == kInvalidUnit) {
    factions_.at(factionId).topUnit = id;
  } else {
    units_.at(parent).children.push_back(id);
  }
  return id;
}

SoldierId World::addSoldier(UnitId centuryUnit, Vec2 position, float facing, uint16_t soldierClassId) {
  const SoldierId id = static_cast<SoldierId>(soldiers_.size());
  const SoldierClass& soldierClass = soldierClasses_.at(soldierClassId);

  Soldier soldier;
  soldier.id = id;
  soldier.parentUnit = centuryUnit;
  soldier.soldierClassId = soldierClassId;
  soldier.position = position;
  soldier.facing = facing;
  soldier.hp = soldierClass.maxHp;
  soldier.maxHp = soldierClass.maxHp;
  soldiers_.push_back(soldier);

  units_.at(centuryUnit).soldiers.push_back(id);
  return id;
}

uint16_t World::registerSoldierClass(SoldierClass soldierClass) {
  soldierClasses_.push_back(soldierClass);
  return static_cast<uint16_t>(soldierClasses_.size() - 1);
}

void World::setFormation(UnitId unitId, FormationType type, int ranks, int files, float rankSpacing,
                          float fileSpacing, Vec2 anchor, float facing) {
  Unit& unit = units_.at(unitId);
  unit.formation.type = type;
  unit.formation.ranks = ranks;
  unit.formation.files = files;
  unit.formation.rankSpacing = rankSpacing;
  unit.formation.fileSpacing = fileSpacing;
  unit.formation.anchor = anchor;
  unit.formation.facing = facing;

  const std::size_t slotCount = static_cast<std::size_t>(ranks) * static_cast<std::size_t>(files);
  unit.formation.slotToSoldier.assign(slotCount, kInvalidSoldier);

  for (std::size_t i = 0; i < unit.soldiers.size() && i < slotCount; ++i) {
    const auto [rank, file] = rankFileForIndex(static_cast<int>(i), files);
    unit.formation.slotToSoldier[static_cast<std::size_t>(rank) * files + file] = unit.soldiers[i];
    Soldier& soldier = soldiers_.at(unit.soldiers[i]);
    soldier.rank = rank;
    soldier.file = file;
  }
}

void World::snapToFormationSlots(UnitId unitId) {
  Unit& unit = units_.at(unitId);
  for (SoldierId id : unit.soldiers) {
    Soldier& soldier = soldiers_.at(id);
    soldier.position = unit.formation.slotWorldPosition(soldier.rank, soldier.file);
    soldier.facing = unit.formation.facing;
  }
}

void World::collapseFileRankGap(UnitId unitId, int deadRank, int deadFile) {
  Formation& formation = units_.at(unitId).formation;
  const int ranks = formation.ranks;
  const int files = formation.files;
  if (formation.slotToSoldier.empty() || deadFile < 0 || deadFile >= files) return;

  // Shift every soldier behind the gap forward one rank within this file.
  // Relabeling only: soldier.position is never touched here, only the
  // formation-slot bookkeeping (soldier.rank + slotToSoldier) that
  // stepMovement consults when someone next heads back to its formation
  // slot -- see World::stepMovement and Formation::slotWorldPosition.
  for (int rank = deadRank; rank < ranks - 1; ++rank) {
    const std::size_t fromIdx = static_cast<std::size_t>(rank + 1) * files + deadFile;
    const std::size_t toIdx = static_cast<std::size_t>(rank) * files + deadFile;
    const SoldierId promoted = formation.slotToSoldier[fromIdx];
    formation.slotToSoldier[toIdx] = promoted;
    if (promoted != kInvalidSoldier) soldiers_.at(promoted).rank = rank;
  }
  formation.slotToSoldier[static_cast<std::size_t>(ranks - 1) * files + deadFile] = kInvalidSoldier;
}

void World::setCommandedEchelons(std::vector<Echelon> echelons) { commandedEchelons_ = std::move(echelons); }

bool World::isCommanded(Echelon echelon) const {
  return std::find(commandedEchelons_.begin(), commandedEchelons_.end(), echelon) != commandedEchelons_.end();
}

std::vector<bool> World::applyStepInputs(const std::vector<UnitStepInput>& inputs) {
  std::vector<bool> explicitlyAddressed(units_.size(), false);
  for (const UnitStepInput& input : inputs) {
    if (input.ownOrder.has_value()) {
      units_.at(input.unit).currentOrder = *input.ownOrder;
    }
    for (const auto& [childId, order] : input.childDirectives) {
      units_.at(childId).receivedOrder = order;
      explicitlyAddressed[childId] = true;
    }
  }
  return explicitlyAddressed;
}

void World::propagateOrders(const std::vector<bool>& explicitlyAddressed) {
  // Forward creation order is guaranteed parent-before-child (a unit cannot
  // be created before its parent exists), so by the time we reach a child
  // here, its parent's currentOrder for this tick is already final --
  // whether the parent is commanded (set by applyStepInputs above) or itself
  // derived earlier in this same loop.
  //
  // A unit explicitlyAddressed this tick (a commanded superior issued it a
  // childDirective) already has the precise receivedOrder that superior
  // intended -- skip re-deriving it here. Everyone else's receivedOrder is
  // derived from its parent, regardless of whether the unit itself is
  // commanded: a commanded unit sitting several non-commanded (pass-through)
  // layers below the nearest commanded ancestor -- e.g. Century under a
  // non-commanded Cohort under Legion -- still needs to see what its chain
  // of superiors is doing, and nothing else in the engine sets it in that
  // case. currentOrder is only derived (overwritten) for non-commanded
  // units; a commanded unit's currentOrder was already set correctly by
  // applyStepInputs from its own action.
  for (Unit& child : units_) {
    if (child.parent == kInvalidUnit) continue;  // Legion root: no superior in v1

    if (explicitlyAddressed[child.id]) {
      if (!isCommanded(child.echelon)) {
        child.currentOrder = child.receivedOrder;  // non-commanded: just adopt what it was precisely told
      }
      continue;
    }

    const Unit& parent = units_.at(child.parent);
    UnitOrder derived = parent.currentOrder;
    if (isPositional(parent.currentOrder.type)) {
      const auto it = std::find(parent.children.begin(), parent.children.end(), child.id);
      const int indexInParent = static_cast<int>(std::distance(parent.children.begin(), it));
      const auto [rank, file] = rankFileForIndex(indexInParent, std::max(1, parent.formation.files));
      const Vec2 offset = parent.formation.slotOffset(rank, file);
      derived.targetPosition = parent.currentOrder.targetPosition + rotate(offset, parent.currentOrder.targetFacing);
      derived.targetFacing = parent.currentOrder.targetFacing;
    }
    child.receivedOrder = derived;

    if (!isCommanded(child.echelon)) {
      child.currentOrder = derived;
    }
  }
}

void World::stepCombat(float dt) {
  tickEvents_.clear();

  // Apply rank collapses queued by *last* tick's deaths now, before this
  // tick's targeting runs -- see pendingRankCollapses_.
  for (const auto& [unitId, rank, file] : pendingRankCollapses_) {
    collapseFileRankGap(unitId, rank, file);
  }
  pendingRankCollapses_.clear();

  combatGrid_.rebuild(soldiers_, kCombatCellSize);

  // Reused every iteration (cleared, not reallocated) instead of a fresh
  // std::vector per soldier -- at large army sizes that was a heap
  // allocation for every one of (soldiers x ticks) iterations. See
  // docs/architecture.md.
  std::vector<Candidate> candidates;
  for (Soldier& attacker : soldiers_) {
    if (attacker.state == SoldierState::Dead) continue;
    if (attacker.attackCooldown > 0.0f) {
      attacker.attackCooldown = std::max(0.0f, attacker.attackCooldown - dt);
    }
    // Fleeing soldiers don't fight -- see stepMorale for the Routing transition
    // and stepMovement for the flee behavior.
    if (attacker.state == SoldierState::Routing) continue;

    const Unit& attackerCentury = units_.at(attacker.parentUnit);
    const bool ordersEngage = attackerCentury.currentOrder.type == OrderType::Engage;

    // Wavering (low morale, but not yet routing): won't start a *new*
    // engagement, but an attack already underway (already Melee/Throwing
    // going into this tick) is allowed to continue.
    const bool alreadyEngaged = attacker.state == SoldierState::Melee || attacker.state == SoldierState::Throwing;
    if (attacker.morale < kWaveringMoraleThreshold && !alreadyEngaged && attacker.corneredTime <= 0.0f) continue;

    const SoldierClass& attackerClass = soldierClasses_.at(attacker.soldierClassId);
    // Without an Engage order, a soldier still fights back in pure
    // self-defense if an enemy is already within melee reach -- being
    // marched straight through, or past, a point-blank enemy without
    // reacting isn't realistic. Deliberately narrower than a real Engage
    // order: capping the search to meleeRange means no missile use and no
    // closing distance toward anyone not already adjacent, so this stays a
    // reflex, not a substitute for actually being ordered to fight (the
    // distance cap alone keeps the classification below from ever landing
    // on Throwing in this case).
    const float searchRadius = ordersEngage
        ? std::max(attackerClass.meleeRange, attackerClass.hasMissile ? attackerClass.missileRange : 0.0f)
        : attackerClass.meleeRange;

    candidates.clear();
    combatGrid_.forEachNear(attacker.position, searchRadius, [&](SoldierId candidateId) {
      if (candidateId == attacker.id) return;
      const Soldier& candidate = soldiers_.at(candidateId);
      if (candidate.state == SoldierState::Dead) return;
      if (units_.at(candidate.parentUnit).factionId == attackerCentury.factionId) return;  // not an enemy
      // A routing (fleeing) enemy is only a valid *new* target if this
      // soldier was already fighting it -- lets an ongoing fight (or a
      // deliberate pursuit) finish, without letting some other, unrelated
      // fleeing soldier that happens to jostle past re-lock this soldier
      // into a fight it was never in, freezing it mid-advance. See
      // docs/architecture.md.
      // A Century ordered to pursue is there for exactly those men.
      if (candidate.state == SoldierState::Routing && candidateId != attacker.targetId &&
          !attackerCentury.currentOrder.isPursuit()) {
        return;
      }
      const float distance = (candidate.position - attacker.position).length();
      if (distance > searchRadius) return;
      candidates.push_back({candidateId, distance});
    });
    std::sort(candidates.begin(), candidates.end(),
              [](const Candidate& a, const Candidate& b) { return a.distance < b.distance; });

    SoldierId nearestEnemy = kInvalidSoldier;
    float nearestDistance = searchRadius;
    for (const Candidate& c : candidates) {
      const Soldier& candidate = soldiers_.at(c.id);
      if (c.distance <= attackerClass.meleeRange && comradeBetween(attacker, candidate)) continue;
      nearestEnemy = c.id;
      nearestDistance = c.distance;
      break;
    }

    attacker.targetId = nearestEnemy;
    if (nearestEnemy == kInvalidSoldier) {
      attacker.state = SoldierState::Advancing;  // nobody in range yet -- keep closing the distance
      continue;
    }

    // Classify state from actual current range every tick, independent of
    // cooldown, so a soldier who can't act *this* tick (still on cooldown)
    // stays correctly marked Melee/Throwing rather than snapping back to
    // Advancing -- see stepMovement, which only holds position for those two.
    if (nearestDistance <= attackerClass.meleeRange) {
      attacker.state = SoldierState::Melee;
    } else if (attackerClass.hasMissile && !attacker.pilumThrown && nearestDistance <= attackerClass.missileRange) {
      attacker.state = SoldierState::Throwing;
    } else {
      attacker.state = SoldierState::Advancing;  // found someone, but not yet close enough to act
      continue;
    }

    if (attacker.attackCooldown > 0.0f) continue;

    Soldier& defender = soldiers_.at(nearestEnemy);
    const Unit& defenderUnit = units_.at(defender.parentUnit);
    const SoldierClass& defenderClass = soldierClasses_.at(defender.soldierClassId);
    const bool isMissile = attacker.state == SoldierState::Throwing;

    int localAttackerAllies = 0;
    int localDefenderAllies = 0;
    combatGrid_.forEachNear(defender.position, kLocalSupportRadius, [&](SoldierId candidateId) {
      const Soldier& candidate = soldiers_.at(candidateId);
      if (candidate.state == SoldierState::Dead) return;
      if ((candidate.position - defender.position).length() > kLocalSupportRadius) return;
      // Only a man's own Century steadies him: strangers from another block
      // mixed into the same crowd don't cover each other.
      if (candidate.parentUnit == attacker.parentUnit) {
        ++localAttackerAllies;
      } else if (candidate.parentUnit == defender.parentUnit) {
        ++localDefenderAllies;
      }
    });

    const AttackOutcome outcome = resolveAttack(attacker, attackerClass, defender, defenderClass, defenderUnit.formation.type,
                                                 isMissile, localAttackerAllies, localDefenderAllies, rng_,
                                                 crushFraction(attacker), crushFraction(defender));

    if (isMissile) attacker.pilumThrown = true;
    else attacker.momentum = 0.0f;  // only the first blow has the charge behind it
    attacker.attackCooldown = attackerClass.meleeCooldown;

    if (outcome.hit) {
      CombatEvent event;
      event.attacker = attacker.id;
      event.defender = defender.id;
      event.damage = outcome.damage;
      event.wasPilum = isMissile;
      event.wasFlank = outcome.wasFlank;

      defender.hp -= outcome.damage;
      if (defender.hp <= 0.0f) {
        defender.hp = 0.0f;
        defender.state = SoldierState::Dead;
        event.wasKill = true;
        pendingRankCollapses_.push_back({defender.parentUnit, defender.rank, defender.file});
      }
      tickEvents_.push_back(event);
    }
  }
}

float World::crowdDragMultiplier(const Soldier& soldier, Vec2 moveDirection, bool excludeSameUnit) const {
  int blockers = 0;
  combatGrid_.forEachNear(soldier.position, kCrowdCheckRadius, [&](SoldierId id) {
    if (id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead) return;
    if (excludeSameUnit && other.parentUnit == soldier.parentUnit) return;
    const Vec2 offset = other.position - soldier.position;
    const float distance = offset.length();
    if (distance > kCrowdCheckRadius || distance < kArrivalEpsilon) return;
    if (offset.dot(moveDirection) / distance <= kCrowdConeCosine) return;  // not roughly ahead
    ++blockers;
  });
  return std::max(kCrowdDragMinSpeedFraction, 1.0f - kCrowdDragPerNeighbor * static_cast<float>(blockers));
}

float World::crushFraction(const Soldier& soldier) const {
  const FactionId faction = units_.at(soldier.parentUnit).factionId;
  int pressing = 0;
  combatGrid_.forEachNear(soldier.position, kCrushRadius, [&](SoldierId id) {
    if (id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || units_.at(other.parentUnit).factionId != faction) return;
    if ((other.position - soldier.position).length() <= kCrushRadius) ++pressing;
  });
  return std::clamp(static_cast<float>(pressing - 1) / kCrushFullCount, 0.0f, 1.0f);
}

// A living comrade in the way blocks a melee blow (a gladius can't reach past
// him; a thrown pilum arcs over) and a step towards that enemy. Purely
// geometric, not a rank number: a rank-7 man whose neighbours have fallen is as
// able to fight as anyone at the front.
bool World::comradeBetween(const Soldier& soldier, const Soldier& enemy) const {
  const Vec2 path = enemy.position - soldier.position;
  const float length = path.length();
  if (length < kArrivalEpsilon) return false;
  const Vec2 direction = path * (1.0f / length);
  const FactionId faction = units_.at(soldier.parentUnit).factionId;
  bool blocked = false;
  combatGrid_.forEachNear(soldier.position, length + kBodyHalfWidth, [&](SoldierId id) {
    if (blocked || id == soldier.id || id == enemy.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || units_.at(other.parentUnit).factionId != faction) return;
    const Vec2 offset = other.position - soldier.position;
    const float along = offset.dot(direction);
    if (along <= kOcclusionEndMargin || along >= length - kOcclusionEndMargin) return;
    blocked = (offset - direction * along).length() <= kBodyHalfWidth;
  });
  return blocked;
}

bool World::hasRoomToFight(const Soldier& soldier, const Soldier& enemy) const {
  const Vec2 path = enemy.position - soldier.position;
  const float length = path.length();
  const float reach = soldierClasses_.at(soldier.soldierClassId).meleeRange;
  const Vec2 spot = soldier.position + path * (std::max(0.0f, length - reach) / length);
  const FactionId faction = units_.at(soldier.parentUnit).factionId;
  bool room = true;
  combatGrid_.forEachNear(spot, kFightingRoom, [&](SoldierId id) {
    if (!room || id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || other.state == SoldierState::Routing) return;
    if (units_.at(other.parentUnit).factionId != faction) return;
    room = (other.position - spot).length() >= kFightingRoom;
  });
  return room;
}

SoldierId World::enemyToStepUpTo(const Soldier& soldier) const {
  const Unit& century = units_.at(soldier.parentUnit);
  if (century.currentOrder.type != OrderType::Engage || soldier.morale < kWaveringMoraleThreshold) {
    return kInvalidSoldier;
  }
  float nearest = kStepInReach * century.currentOrder.aggression;
  SoldierId found = kInvalidSoldier;
  combatGrid_.forEachNear(soldier.position, nearest, [&](SoldierId id) {
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || other.state == SoldierState::Routing) return;
    if (units_.at(other.parentUnit).factionId == century.factionId) return;
    const float distance = (other.position - soldier.position).length();
    if (distance >= nearest || distance < kArrivalEpsilon || comradeBetween(soldier, other)) return;
    if (!hasRoomToFight(soldier, other)) return;
    nearest = distance;
    found = id;
  });
  return found;
}

World::Threat World::threatNear(const Soldier& soldier, float radius) const {
  const FactionId faction = units_.at(soldier.parentUnit).factionId;
  Threat threat;
  float nearest = radius;
  int friends = 1;  // himself
  int enemies = 0;
  combatGrid_.forEachNear(soldier.position, radius, [&](SoldierId id) {
    if (id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || other.state == SoldierState::Routing) return;
    const float distance = (other.position - soldier.position).length();
    if (distance > radius) return;
    if (units_.at(other.parentUnit).factionId == faction) {
      ++friends;
      return;
    }
    ++enemies;
    if (distance <= nearest) {
      nearest = distance;
      threat.nearest = id;
    }
  });
  threat.outnumbered = enemies > friends;
  return threat;
}

SoldierId World::looseQuarry(const Soldier& soldier) const {
  const Unit& century = units_.at(soldier.parentUnit);
  if (century.currentOrder.type != OrderType::Engage || century.currentOrder.aggression <= 0.0f ||
      soldier.morale < kWaveringMoraleThreshold) {
    return kInvalidSoldier;
  }
  const bool pursuing = century.currentOrder.isPursuit();
  const float reach = std::max(soldierClasses_.at(soldier.soldierClassId).looseReach, pursuing ? kPursuitReach : 0.0f);
  std::vector<Candidate> seen;
  combatGrid_.forEachNear(soldier.position, reach, [&](SoldierId id) {
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || (other.state == SoldierState::Routing && !pursuing)) return;
    if (units_.at(other.parentUnit).factionId == century.factionId) return;
    const float distance = (other.position - soldier.position).length();
    if (distance < reach && distance > kArrivalEpsilon) seen.push_back({id, distance});
  });
  const std::size_t count = std::min(seen.size(), kQuarryCandidates);
  std::partial_sort(seen.begin(), seen.begin() + static_cast<std::ptrdiff_t>(count), seen.end(),
                    [](const Candidate& a, const Candidate& b) {
                      return a.distance != b.distance ? a.distance < b.distance : a.id < b.id;
                    });
  for (std::size_t i = 0; i < count; ++i) {
    const Soldier& enemy = soldiers_.at(seen[i].id);
    if (hasRoomToFight(soldier, enemy) && !comradeBetween(soldier, enemy)) return enemy.id;
  }
  return kInvalidSoldier;
}

bool World::mustWaitBehindComrade(const Soldier& soldier, Vec2 moveDirection) const {
  const float reach =
      std::max(kHoldDistance, kHoldRankSpacings * units_.at(soldier.parentUnit).formation.rankSpacing);
  bool wait = false;
  combatGrid_.forEachNear(soldier.position, reach, [&](SoldierId id) {
    if (wait || id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.parentUnit != soldier.parentUnit) return;
    const bool stopped = other.state == SoldierState::Melee || other.state == SoldierState::Throwing ||
                         (other.state == SoldierState::Advancing && wasHeld_[other.id]);
    if (!stopped) return;
    const Vec2 offset = other.position - soldier.position;
    const float distance = offset.length();
    if (distance > reach || distance < kArrivalEpsilon) return;
    wait = offset.dot(moveDirection) / distance > kHoldConeCosine;
  });
  return wait;
}

Vec2 World::detourAroundFriends(const Soldier& soldier, Vec2 moveDirection) const {
  const Unit& century = units_.at(soldier.parentUnit);
  int blockers = 0;
  float nearest = kDetourRadius;
  UnitId obstacle = kInvalidUnit;
  combatGrid_.forEachNear(soldier.position, kDetourRadius, [&](SoldierId id) {
    const Soldier& other = soldiers_.at(id);
    if (other.parentUnit == soldier.parentUnit) return;
    if (other.state == SoldierState::Dead || other.state == SoldierState::Routing) return;
    if (units_.at(other.parentUnit).factionId != century.factionId) return;
    const Vec2 offset = other.position - soldier.position;
    const float distance = offset.length();
    if (distance > kDetourRadius || distance < kArrivalEpsilon) return;
    if (offset.dot(moveDirection) / distance <= kDetourConeCosine) return;
    ++blockers;
    if (distance <= nearest) {
      nearest = distance;
      obstacle = other.parentUnit;
    }
  });
  if (blockers == 0) return moveDirection;

  // Everyone in a Century passes on the same side -- the one their own block
  // is already on -- so it bends round the obstacle instead of splitting.
  const Vec2 aside{-moveDirection.y, moveDirection.x};
  const Vec2 fromObstacle = century.formation.anchor - units_.at(obstacle).formation.anchor;
  const float side = fromObstacle.dot(aside) >= 0.0f ? 1.0f : -1.0f;
  const float blocked = std::min(1.0f, static_cast<float>(blockers) / kDetourFullCount);
  const Vec2 bent = moveDirection * (1.0f - blocked) + aside * (side * blocked);
  const float length = bent.length();
  return length > kArrivalEpsilon ? bent * (1.0f / length) : aside * side;
}

float World::escapeBlockFraction(const Soldier& soldier) const {
  // Approximate the direction the soldier would flee in: away from its
  // current combat target if it has one (the actual threat it's facing),
  // else straight behind its current facing.
  Vec2 threatDirection = rotate(Vec2{1.0f, 0.0f}, soldier.facing);
  if (soldier.targetId != kInvalidSoldier) {
    const Soldier& threat = soldiers_.at(soldier.targetId);
    if (threat.state != SoldierState::Dead) {
      const Vec2 toThreat = threat.position - soldier.position;
      if (toThreat.length() > kArrivalEpsilon) threatDirection = toThreat * (1.0f / toThreat.length());
    }
  }
  const Vec2 escapeDirection = threatDirection * -1.0f;

  const FactionId faction = units_.at(soldier.parentUnit).factionId;
  int blockers = 0;
  combatGrid_.forEachNear(soldier.position, kEscapeCheckRadius, [&](SoldierId id) {
    if (id == soldier.id) return;
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead) return;
    if (units_.at(other.parentUnit).factionId != faction) return;
    const Vec2 offset = other.position - soldier.position;
    const float distance = offset.length();
    if (distance > kEscapeCheckRadius || distance < kArrivalEpsilon) return;
    if (offset.dot(escapeDirection) / distance <= kEscapeConeCosine) return;  // not roughly behind
    ++blockers;
  });
  return std::min(1.0f, static_cast<float>(blockers) / kEscapeFullBlockCount);
}

bool World::findWayOut(Soldier& soldier) const {
  constexpr float kFullTurn = 2.0f * std::numbers::pi_v<float>;
  constexpr float kStep = kFullTurn / static_cast<float>(kWayOutDirections);
  const Vec2 away = soldier.position - soldier.fleeFromPosition;
  const float heading = std::atan2(away.y, away.x);
  const FactionId faction = units_.at(soldier.parentUnit).factionId;

  std::array<bool, kWayOutDirections> blocked{};  // [i] is i steps round from his heading
  combatGrid_.forEachNear(soldier.position, kWayOutRadius, [&](SoldierId id) {
    const Soldier& other = soldiers_.at(id);
    if (other.state == SoldierState::Dead || other.state == SoldierState::Routing) return;
    if (units_.at(other.parentUnit).factionId == faction) return;
    const Vec2 offset = other.position - soldier.position;
    if (offset.length() > kWayOutRadius) return;
    const float bearing = std::atan2(offset.y, offset.x) - heading;
    for (int i = 0; i < kWayOutDirections; ++i) {
      if (std::abs(std::remainder(bearing - kStep * static_cast<float>(i), kFullTurn)) < kWayOutHalfAngle) {
        blocked[i] = true;
      }
    }
  });
  if (!blocked[0]) return true;  // keep going: no needless zigzag
  for (int turn = 1; turn <= kWayOutDirections / 2; ++turn) {
    for (const int i : {turn, kWayOutDirections - turn}) {
      if (blocked[i]) continue;
      const float angle = heading + kStep * static_cast<float>(i);
      soldier.fleeFromPosition = soldier.position - Vec2{std::cos(angle), std::sin(angle)};
      return true;
    }
  }
  return false;
}

void World::stepMorale(float dt) {
  // 1. Passive regen for everyone alive who is out of the fight. In it, or
  //    queueing right behind it, nerves only fray -- otherwise a long, even
  //    fight never breaks anyone and runs to the last man.
  for (Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    const bool inTheFight =
        soldier.state == SoldierState::Melee || soldier.state == SoldierState::Throwing || soldier.held;
    if (!inTheFight) soldier.morale = std::clamp(soldier.morale + kMoraleRegenPerSecond * dt, 0.0f, 1.0f);
    if (soldier.routingShockCooldown > 0.0f) soldier.routingShockCooldown -= dt;
  }

  // 2. Event-driven shocks from this tick's fresh combat events: the
  //    defender feels the hit, and living allies near a kill feel the loss --
  //    but also, symmetrically, the attacker feels encouraged by landing it,
  //    and living allies of the *attacker* near a kill feel emboldened (see
  //    kMoraleBoostHitLanded/kMoraleBoostAllyKill in morale.hpp for why this
  //    side of the ledger matters). Reuses the same spatial grid combat just
  //    rebuilt this tick.
  //
  //    Ally-death/ally-kill shocks are applied at most once per soldier per
  //    tick (`allyDeathShocked`/`allyKillBoosted`), regardless of how many
  //    kills happen nearby in that same 0.2s tick: a dense formation puts
  //    dozens of soldiers within kMoraleShockRadius of any given kill, and
  //    summing one full shock per nearby kill let a handful of simultaneous
  //    deaths crash (or spike) the morale of everyone around them in a
  //    single tick -- not "witnessing a death shakes you," but "witnessing N
  //    deaths in the same instant shakes you N times as much," which doesn't
  //    hold up (fear -- or elation -- from nearby events saturates; it
  //    doesn't sum linearly with headcount). The hit-taken/hit-landed shocks
  //    aren't deduped the same way: each soldier can only be a defender or
  //    attacker (and hence only take or land a hit) at most once per tick
  //    already, from the combat loop itself, so no separate cap is needed.
  std::vector<bool> allyDeathShocked(soldiers_.size(), false);
  std::vector<bool> allyKillBoosted(soldiers_.size(), false);
  for (const CombatEvent& event : tickEvents_) {
    Soldier& defender = soldiers_.at(event.defender);
    if (defender.state != SoldierState::Dead) {
      const float fragility = soldierClasses_.at(defender.soldierClassId).moraleFragility;
      defender.morale = std::clamp(defender.morale - kMoraleShockHitTaken * fragility, 0.0f, 1.0f);
    }

    Soldier& attacker = soldiers_.at(event.attacker);
    if (attacker.state != SoldierState::Dead) {
      const float attackerFragility = soldierClasses_.at(attacker.soldierClassId).moraleFragility;
      attacker.morale = std::clamp(attacker.morale + kMoraleBoostHitLanded * attackerFragility, 0.0f, 1.0f);
    }

    if (!event.wasKill) continue;

    const Vec2 fallenPosition = defender.position;
    const FactionId fallenFaction = units_.at(defender.parentUnit).factionId;
    combatGrid_.forEachNear(fallenPosition, kMoraleShockRadius, [&](SoldierId id) {
      if (allyDeathShocked[id]) return;
      Soldier& nearby = soldiers_.at(id);
      if (nearby.state == SoldierState::Dead) return;
      if (units_.at(nearby.parentUnit).factionId != fallenFaction) return;  // only allies feel this
      if ((nearby.position - fallenPosition).length() > kMoraleShockRadius) return;
      allyDeathShocked[id] = true;
      const float fragility = soldierClasses_.at(nearby.soldierClassId).moraleFragility;
      nearby.morale = std::clamp(nearby.morale - kMoraleShockAllyDeath * fragility, 0.0f, 1.0f);
    });

    const FactionId attackerFaction = units_.at(attacker.parentUnit).factionId;
    combatGrid_.forEachNear(attacker.position, kMoraleShockRadius, [&](SoldierId id) {
      // The killer itself already got direct credit above (kMoraleBoostHitLanded,
      // unconditional on every landed hit) -- this loop is for the boost
      // *witnessing allies* feel, not a second helping for the killer.
      if (id == attacker.id || allyKillBoosted[id]) return;
      Soldier& nearby = soldiers_.at(id);
      if (nearby.state == SoldierState::Dead) return;
      if (units_.at(nearby.parentUnit).factionId != attackerFaction) return;  // only allies feel this
      if ((nearby.position - attacker.position).length() > kMoraleShockRadius) return;
      allyKillBoosted[id] = true;
      const float fragility = soldierClasses_.at(nearby.soldierClassId).moraleFragility;
      nearby.morale = std::clamp(nearby.morale + kMoraleBoostAllyKill * fragility, 0.0f, 1.0f);
    });
  }

  // 3. Panic spreads: soldiers already Routing as of the *start* of this
  //    tick (before step 4 updates anyone) shock nearby allies a little.
  //    Using last tick's Routing set rather than this tick's avoids a
  //    same-tick cascade -- panic visibly takes a beat to spread, which also
  //    keeps this an order-independent single pass. Same saturation fix as
  //    ally-death above, and for the same reason: in a packed formation a
  //    soldier can have a dozen already-routing neighbors within radius, and
  //    summing a shock per neighbor turned "a few people started fleeing"
  //    into "everyone within a few meters is instantly broken," collapsing
  //    an entire multi-hundred-soldier line within a couple of ticks of the
  //    first few routs rather than the gradual spread the mechanism intends.
  //
  //    Also gated by routingShockCooldown: without it, a soldier stuck near
  //    the *same* lingering routing ally (jammed in a crowd, see
  //    crowdDragMultiplier) took this shock every single tick for as long as
  //    proximity lasted -- a continuous drain, not "witnessing panic spread
  //    startles you." Real panic contagion is a discrete realization that
  //    doesn't re-strike every 0.2s from an unchanging situation.
  std::vector<bool> allyRoutingShocked(soldiers_.size(), false);
  for (const Soldier& routing : soldiers_) {
    if (routing.state != SoldierState::Routing) continue;
    const FactionId routingFaction = units_.at(routing.parentUnit).factionId;
    combatGrid_.forEachNear(routing.position, kMoraleShockRadius, [&](SoldierId id) {
      if (id == routing.id || allyRoutingShocked[id]) return;
      Soldier& nearby = soldiers_.at(id);
      if (nearby.state == SoldierState::Dead || nearby.state == SoldierState::Routing) return;
      if (nearby.routingShockCooldown > 0.0f) return;
      if (units_.at(nearby.parentUnit).factionId != routingFaction) return;
      if ((nearby.position - routing.position).length() > kMoraleShockRadius) return;
      allyRoutingShocked[id] = true;
      nearby.routingShockCooldown = kRoutingShockCooldownSeconds;
      const float fragility = soldierClasses_.at(nearby.soldierClassId).moraleFragility;
      nearby.morale = std::clamp(nearby.morale - kMoraleShockAllyRouting * fragility, 0.0f, 1.0f);
    });
  }

  // 4. Per-soldier threshold transitions. A soldier tightly boxed in by its
  //    own living allies in roughly the direction it would flee has nowhere
  //    to actually run, so it needs to be more broken before it starts --
  //    cornered troops keep fighting past the morale that would otherwise
  //    rout them, since flight isn't a real option (see escapeBlockFraction).
  //    Only gates the *transition into* Routing, not already-routing
  //    soldiers -- otherwise a soldier could flicker in and out of Routing
  //    as local crowd density shifts under it tick to tick.
  //    Enemies on every side are different: then he doesn't run at all, and
  //    if he was already running he turns and fights (see findWayOut).
  for (Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    if (soldier.corneredTime > 0.0f) {
      soldier.corneredTime -= dt;
      if (soldier.corneredTime > 0.0f) continue;
    }
    if (soldier.morale < kRoutMoraleThreshold) {
      const bool alreadyRouting = soldier.state == SoldierState::Routing;
      const float blockFraction = alreadyRouting ? 0.0f : escapeBlockFraction(soldier);
      const float effectiveThreshold = kRoutMoraleThreshold * (1.0f - kEscapeThresholdReduction * blockFraction);

      if (soldier.morale < effectiveThreshold) {
        if (!alreadyRouting) {
          // Just starting to flee: capture where the danger was right now,
          // once, rather than tracking it live for as long as the rout lasts.
          // Fallback (no live target): assume facing still points roughly
          // toward whatever spooked them, since they were likely just fighting.
          soldier.fleeFromPosition = soldier.position + rotate(Vec2{1.0f, 0.0f}, soldier.facing);
          if (soldier.targetId != kInvalidSoldier) {
            const Soldier& threat = soldiers_.at(soldier.targetId);
            if (threat.state != SoldierState::Dead) soldier.fleeFromPosition = threat.position;
          }
        }
        const bool looks = !alreadyRouting || (tick_ + soldier.id) % kWayOutCheckTicks == 0;
        if (looks && !findWayOut(soldier)) {
          soldier.corneredTime = kCorneredSeconds;
          if (alreadyRouting) soldier.state = SoldierState::Advancing;
        } else {
          soldier.state = SoldierState::Routing;
        }
      }
    } else if (soldier.state == SoldierState::Routing && soldier.morale > kRallyMoraleThreshold && soldier.startledTime <= 0.0f &&
               units_.at(soldier.parentUnit).state != UnitState::Broken) {
      const Threat threat = threatNear(soldier, kRallySafe);
      if (threat.nearest != kInvalidSoldier && threat.outnumbered) {
        soldier.fleeFromPosition = soldiers_.at(threat.nearest).position;
        findWayOut(soldier);
        continue;  // not here
      }
      soldier.state = SoldierState::Forming;
      soldier.rallyTime = kRallySeconds;
      soldier.returning = true;
    }
  }

  // 5. Bottom-up Broken computation (Century is the only echelon with real
  //    soldiers in v1) plus the extra morale penalty a Broken unit's
  //    remaining soldiers feel. Broken is sticky -- v1 has no un-breaking.
  for (Unit& unit : units_) {
    if (unit.soldiers.empty()) continue;

    if (unit.state != UnitState::Broken) {
      int living = 0;
      int routing = 0;
      for (SoldierId id : unit.soldiers) {
        const Soldier& soldier = soldiers_.at(id);
        if (soldier.state == SoldierState::Dead) continue;
        ++living;
        if (soldier.state == SoldierState::Routing) ++routing;
      }
      if (living > 0 && static_cast<float>(routing) / static_cast<float>(living) > kBrokenRoutingFraction) {
        unit.state = UnitState::Broken;
      }
    }

    if (unit.state == UnitState::Broken) {
      for (SoldierId id : unit.soldiers) {
        Soldier& soldier = soldiers_.at(id);
        if (soldier.state == SoldierState::Dead || soldier.state == SoldierState::Routing) continue;
        soldier.morale = std::clamp(soldier.morale - kBrokenMoralePenaltyPerSecond * dt, 0.0f, 1.0f);
      }
    }
  }
}

float World::chaseSpeed(const Soldier& soldier) const {
  const float walk = soldierClasses_.at(soldier.soldierClassId).baseSpeed;
  if (units_.at(soldier.parentUnit).currentOrder.isPursuit()) {
    return walk * kPursuitMultiplier * (1.0f - kRunFatigueDrag * soldier.fatigue);
  }
  return walk * kFleeMultiplier * fatiguePenalty(soldier.fatigue);
}

void World::turnToward(Soldier& soldier, float facing, float dt) const {
  const float gap = std::remainder(facing - soldier.facing, 2.0f * std::numbers::pi_v<float>);
  soldier.facing = std::remainder(soldier.facing + std::clamp(gap, -kTurnRate * dt, kTurnRate * dt),
                                  2.0f * std::numbers::pi_v<float>);
}

// Which Centuries are running at the enemy. Decided for the whole Century, so
// the ranks set off together.
void World::stepCharges(float dt) {
  const auto halfDepth = [](const Unit& unit) {
    return 0.5f * unit.formation.rankSpacing * static_cast<float>(std::max(0, unit.formation.ranks - 1));
  };
  for (Unit& unit : units_) {
    if (unit.soldiers.empty()) continue;
    const SoldierClass& soldierClass = soldierClasses_.at(soldiers_.at(unit.soldiers.front()).soldierClassId);
    if (soldierClass.chargeDistance <= 0.0f) continue;
    unit.chargeTime = std::max(0.0f, unit.chargeTime - dt);

    float gap = std::numeric_limits<float>::infinity();
    for (const Unit& other : units_) {
      if (other.soldiers.empty() || other.factionId == unit.factionId || other.state == UnitState::Broken) continue;
      const bool standing = std::any_of(other.soldiers.begin(), other.soldiers.end(), [&](SoldierId id) {
        const SoldierState state = soldiers_.at(id).state;
        return state != SoldierState::Dead && state != SoldierState::Routing;
      });
      if (!standing) continue;
      const float between = (other.formation.anchor - unit.formation.anchor).length();
      gap = std::min(gap, between - halfDepth(unit) - halfDepth(other));
    }
    if (gap > soldierClass.chargeDistance + kChargeResetDistance) unit.charged = false;
    const bool attacking = unit.currentOrder.type == OrderType::Engage && unit.currentOrder.aggression > 0.0f;
    if (!attacking) {
      unit.chargeTime = 0.0f;
    } else if (!unit.charged && gap <= soldierClass.chargeDistance) {
      unit.charged = true;
      unit.chargeTime = soldierClass.chargeDistance / soldierClass.chargeSpeed + kChargeOverrunSeconds;
    }
  }
}

void World::stepMovement(float dt) {
  // Last tick's answers, so the result doesn't depend on iteration order.
  wasHeld_.resize(soldiers_.size());
  for (const Soldier& soldier : soldiers_) wasHeld_[soldier.id] = soldier.held;

  for (Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    soldier.held = false;
    soldier.momentum = std::max(0.0f, soldier.momentum - dt);
    soldier.rallyTime = std::max(0.0f, soldier.rallyTime - dt);
    soldier.startledTime = std::max(0.0f, soldier.startledTime - dt);

    if (soldier.state == SoldierState::Melee && soldier.targetId != kInvalidSoldier &&
        soldiers_.at(soldier.targetId).state == SoldierState::Routing) {
      // A soldier whose melee target has broken and is trying to flee isn't
      // in a stable, mutual lock anymore -- it's a chase, and a real soldier
      // steps forward after a fleeing opponent rather than standing rooted
      // to the spot. Without this, a soldier stayed bit-for-bit frozen for
      // as long as its (actively fleeing, but crowd-jammed -- see
      // crowdDragMultiplier) target remained in range, which could be
      // several real seconds, reading as a soldier stuck in place while
      // enemies visibly ran past nearby. See docs/combat_formulas.md.
      const Vec2 toTarget = soldiers_.at(soldier.targetId).position - soldier.position;
      const float distance = toTarget.length();
      if (distance > kArrivalEpsilon) {
        const Vec2 moveDirection = toTarget * (1.0f / distance);
        const float speed = chaseSpeed(soldier) *
                             terrain_.at(soldier.position).moveCostMultiplier *
                             crowdDragMultiplier(soldier, moveDirection, /*excludeSameUnit=*/false);
        const float advance = std::min(speed * dt, distance);
        soldier.position = soldier.position + moveDirection * advance;
        turnToward(soldier, std::atan2(moveDirection.y, moveDirection.x), dt);
      }
      continue;
    }

    if (soldier.state == SoldierState::Melee || soldier.state == SoldierState::Throwing) {
      soldier.rallyTime = 0.0f;  // no time for that now
      if (soldier.targetId != kInvalidSoldier) {
        const Vec2 toTarget = soldiers_.at(soldier.targetId).position - soldier.position;
        if (toTarget.length() > kArrivalEpsilon) turnToward(soldier, std::atan2(toTarget.y, toTarget.x), dt);
      }
      continue;  // locked in combat range this tick -- hold ground rather than sliding toward the slot
    }

    if (soldier.state == SoldierState::Routing) {
      soldier.rallyTime = 0.0f;
      // Flee away from fleeFromPosition -- captured once, when the rout
      // began (see stepMorale), not re-derived from a live, possibly still-
      // moving threat every tick. The soldier's own position still moves
      // each tick, so the direction still self-corrects into a straight
      // line radiating away from that fixed point; it just doesn't jitter
      // with whatever the threat happens to be doing right now.
      Vec2 fleeDirection = rotate(Vec2{-1.0f, 0.0f}, units_.at(soldier.parentUnit).currentOrder.targetFacing);
      const Vec2 away = soldier.position - soldier.fleeFromPosition;
      if (away.length() > kArrivalEpsilon) fleeDirection = away * (1.0f / away.length());

      const SoldierClass& soldierClass = soldierClasses_.at(soldier.soldierClassId);
      const float speed = soldierClass.baseSpeed * kFleeMultiplier * (1.0f - kRunFatigueDrag * soldier.fatigue) * terrain_.at(soldier.position).moveCostMultiplier *
                           crowdDragMultiplier(soldier, fleeDirection, /*excludeSameUnit=*/false);
      soldier.position = soldier.position + fleeDirection * (speed * dt);
      turnToward(soldier, std::atan2(fleeDirection.y, fleeDirection.x), dt);
      continue;
    }

    const Unit& century = units_.at(soldier.parentUnit);
    if (soldier.rallyTime > 0.0f && (tick_ + soldier.id) % kRallyCheckTicks == 0) {
      // Only while he stands there, in two minds. Once he's on his way back to
      // the ranks he has decided, and an enemy nearby doesn't turn him.
      const Threat threat = threatNear(soldier, kRallyAlarm);
      if (threat.nearest != kInvalidSoldier) {
        const Soldier& enemy = soldiers_.at(threat.nearest);
        soldier.fleeFromPosition = enemy.position;
        if (threat.outnumbered && findWayOut(soldier)) {
          soldier.state = SoldierState::Routing;
          soldier.rallyTime = 0.0f;
          soldier.startledTime = kStartledSeconds;
          continue;
        }
        if (!comradeBetween(soldier, enemy)) {
          soldier.quarry = enemy.id;
          soldier.rallyTime = 0.0f;
          soldier.corneredTime = kCorneredSeconds;  // steadies him enough to strike
        }
      }
    }
    if (soldier.returning && soldier.corneredTime > 0.0f && soldier.quarry != kInvalidSoldier) {
      const Soldier& enemy = soldiers_.at(soldier.quarry);
      const Vec2 toEnemy = enemy.position - soldier.position;
      const float away = toEnemy.length();
      if (enemy.state != SoldierState::Dead && enemy.state != SoldierState::Routing && away > kArrivalEpsilon) {
        soldier.state = SoldierState::Advancing;
        const float speed = soldierClasses_.at(soldier.soldierClassId).baseSpeed * fatiguePenalty(soldier.fatigue) *
                            terrain_.at(soldier.position).moveCostMultiplier;
        soldier.position = soldier.position + toEnemy * (std::min(speed * dt, away) / away);
        turnToward(soldier, std::atan2(toEnemy.y, toEnemy.x), dt);
        continue;
      }
      soldier.quarry = kInvalidSoldier;
    }
    if (soldier.rallyTime > 0.0f) {
      // Getting his breath back, turned to face what he ran from.
      soldier.state = SoldierState::Forming;
      const Vec2 danger = soldier.fleeFromPosition - soldier.position;
      turnToward(soldier, std::atan2(danger.y, danger.x), dt);
      continue;
    }

    const SoldierClass& ownClass = soldierClasses_.at(soldier.soldierClassId);
    const bool charging = century.chargeTime > 0.0f && !soldier.returning;
    SoldierId enemy = enemyToStepUpTo(soldier);
    const bool pursuing = century.currentOrder.isPursuit() && !soldier.returning;
    if ((ownClass.looseReach > 0.0f || pursuing) && enemy == kInvalidSoldier) {
      const bool lost = soldier.quarry != kInvalidSoldier &&
                        (soldiers_.at(soldier.quarry).state == SoldierState::Dead ||
                         (soldiers_.at(soldier.quarry).state == SoldierState::Routing && !pursuing));
      if (lost || (tick_ + soldier.id) % kQuarryCheckTicks == 0) soldier.quarry = looseQuarry(soldier);
      if (century.currentOrder.type == OrderType::Engage) enemy = soldier.quarry;
    }
    if (enemy != kInvalidSoldier) {
      soldier.state = SoldierState::Advancing;
      const Vec2 toEnemy = soldiers_.at(enemy).position - soldier.position;
      const Vec2 direction = toEnemy * (1.0f / toEnemy.length());
      const bool fleeing = soldiers_.at(enemy).state == SoldierState::Routing;
      const float speed = (fleeing ? chaseSpeed(soldier)
                                   : (charging ? ownClass.chargeSpeed : ownClass.baseSpeed) *
                                         fatiguePenalty(soldier.fatigue)) *
                          terrain_.at(soldier.position).moveCostMultiplier;
      if (charging) soldier.momentum = kMomentumSeconds;
      soldier.position = soldier.position + direction * std::min(speed * dt, toEnemy.length());
      turnToward(soldier, std::atan2(direction.y, direction.x), dt);
      continue;
    }

    Vec2 target = soldier.position;
    if (isPositional(century.currentOrder.type)) {
      target = century.currentOrder.targetPosition +
               rotate(century.formation.slotOffset(soldier.rank, soldier.file), century.currentOrder.targetFacing);
    }

    const Vec2 toTarget = target - soldier.position;
    const float distance = toTarget.length();

    if (distance > kFormingTolerance) {
      soldier.state = SoldierState::Advancing;
      const Vec2 straight = toTarget * (1.0f / distance);
      turnToward(soldier,
                 distance > kShuffleDistance ? std::atan2(straight.y, straight.x) : century.currentOrder.targetFacing,
                 dt);
      if (mustWaitBehindComrade(soldier, straight)) {
        soldier.held = true;
        continue;
      }
      const Vec2 moveDirection = detourAroundFriends(soldier, straight);
      float pace = ownClass.baseSpeed * formationSpeedMultiplier(century.currentOrder.formationType);
      if (charging) {
        pace = ownClass.chargeSpeed;
        soldier.momentum = kMomentumSeconds;
      } else if (soldier.returning) {
        const float far = std::clamp((distance - kJogEnds) / (kJogSlowsFrom - kJogEnds), 0.0f, 1.0f);
        pace *= 1.0f + (kJogMultiplier - 1.0f) * far;
        if (distance <= kJogEnds) soldier.returning = false;
      }
      const float speed = (pursuing ? chaseSpeed(soldier) : pace * fatiguePenalty(soldier.fatigue)) *
                           terrain_.at(soldier.position).moveCostMultiplier *
                           crowdDragMultiplier(soldier, moveDirection, /*excludeSameUnit=*/true);
      const float advance = std::min(speed * dt, distance);
      soldier.position = soldier.position + moveDirection * advance;
    } else {
      soldier.state = SoldierState::Forming;
      soldier.returning = false;
      turnToward(soldier, century.currentOrder.targetFacing, dt);
    }
  }
}

void World::stepFatigue(float dt) {
  for (Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    float rate = -kFatigueRecoveryPerSecond;
    if (soldier.state == SoldierState::Advancing) {
      // Standing in the queue behind the fighting line tires nobody.
      const bool running = soldier.momentum > 0.0f || units_.at(soldier.parentUnit).currentOrder.isPursuit();
      rate = soldier.held ? 0.0f : running ? kFatigueGainPerSecond : kFatigueGainMarchingPerSecond;
    } else if (isExertingState(soldier.state)) {
      rate = kFatigueGainPerSecond;
    }
    soldier.fatigue = std::clamp(soldier.fatigue + rate * dt, 0.0f, 1.0f);
  }
}

void World::stepSeparation() {
  // Rebuilt on post-movement positions (stepMovement already ran this tick),
  // so pushes reflect where soldiers actually ended up, not where combat
  // found them at the start of the tick.
  separationGrid_.rebuild(soldiers_, kElbowRoom);

  // Computed into a separate buffer and applied after the scan completes, so
  // the result doesn't depend on soldier iteration order -- consistent with
  // every other tick phase's determinism guarantee.
  std::vector<Vec2> push(soldiers_.size());
  for (const Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    Vec2 accumulated{};
    separationGrid_.forEachNear(soldier.position, kElbowRoom, [&](SoldierId otherId) {
      if (otherId == soldier.id) return;
      const Soldier& other = soldiers_.at(otherId);
      if (other.state == SoldierState::Dead) return;
      const Vec2 delta = soldier.position - other.position;
      const float distance = delta.length();
      if (distance >= kMinSoldierSeparation) {
        const bool friends = units_.at(other.parentUnit).factionId == units_.at(soldier.parentUnit).factionId;
        if (friends && distance < kElbowRoom) {
          const float overlap = (kElbowRoom - distance) * kElbowRoomStrength;
          accumulated = accumulated + delta * (overlap / distance);
        }
        return;
      }

      Vec2 direction;
      if (distance > 1e-4f) {
        direction = delta * (1.0f / distance);
      } else {
        // Exactly coincident: delta carries no direction, so fall back to a
        // deterministic angle from the pair's ids rather than dividing by
        // zero -- both soldiers derive it from the same (min, max) pair, so
        // they push in exactly opposite directions instead of not moving at
        // all or (if each just used its own id) potentially the same way.
        direction = coincidentSeparationDirection(soldier.id, otherId);
      }
      const float overlap = kMinSoldierSeparation - distance;
      accumulated = accumulated + direction * (overlap * 0.5f);
    });
    push[soldier.id] = accumulated;
  }

  for (Soldier& soldier : soldiers_) {
    if (soldier.state == SoldierState::Dead) continue;
    soldier.position = soldier.position + push[soldier.id];
  }
}

void World::recomputeFormationAnchors() {
  // Century anchors first: the mean position of their living soldiers. Purely
  // a derived/cached value for observation and rendering -- movement chases
  // currentOrder directly and never reads this, so it can't introduce lag.
  for (Unit& unit : units_) {
    if (unit.soldiers.empty()) continue;
    Vec2 sum{};
    int count = 0;
    for (SoldierId id : unit.soldiers) {
      const Soldier& soldier = soldiers_.at(id);
      if (soldier.state == SoldierState::Dead) continue;
      sum = sum + soldier.position;
      ++count;
    }
    if (count > 0) {
      unit.formation.anchor = sum * (1.0f / static_cast<float>(count));
    }
    unit.formation.facing = unit.currentOrder.targetFacing;
  }

  // Cohort/Legion anchors: the mean of their children's anchors. Processed in
  // reverse creation order so every child (always created after its parent)
  // has its own anchor finalized first, however deep the tree gets later.
  for (auto it = units_.rbegin(); it != units_.rend(); ++it) {
    Unit& unit = *it;
    if (!unit.soldiers.empty() || unit.children.empty()) continue;
    Vec2 sum{};
    for (UnitId childId : unit.children) {
      sum = sum + units_.at(childId).formation.anchor;
    }
    unit.formation.anchor = sum * (1.0f / static_cast<float>(unit.children.size()));
    unit.formation.facing = unit.currentOrder.targetFacing;
  }
}

void World::step(const std::vector<UnitStepInput>& inputs, float dt) {
#ifdef OPENFIELD_PROFILE_STEP
  auto t0 = std::chrono::steady_clock::now();
#define OPENFIELD_LAP(name)                                                                         \
  {                                                                                                  \
    auto t1 = std::chrono::steady_clock::now();                                                     \
    std::cerr << name << ": " << std::chrono::duration<double, std::milli>(t1 - t0).count() << "ms\n"; \
    t0 = t1;                                                                                         \
  }
#else
#define OPENFIELD_LAP(name)
#endif
  const std::vector<bool> explicitlyAddressed = applyStepInputs(inputs);
  propagateOrders(explicitlyAddressed);
  OPENFIELD_LAP("applyStepInputs+propagateOrders")
  stepCombat(dt);
  OPENFIELD_LAP("stepCombat")
  stepMorale(dt);
  OPENFIELD_LAP("stepMorale")
  stepCharges(dt);
  stepMovement(dt);
  OPENFIELD_LAP("stepMovement")
  stepFatigue(dt);
  OPENFIELD_LAP("stepFatigue")
  stepSeparation();
  OPENFIELD_LAP("stepSeparation")
  recomputeFormationAnchors();
  OPENFIELD_LAP("recomputeFormationAnchors")
#undef OPENFIELD_LAP
  ++tick_;
}

}  // namespace openfield
