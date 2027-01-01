#pragma once

#include <optional>
#include <tuple>
#include <utility>
#include <vector>

#include "openfield/echelon.hpp"
#include "openfield/events.hpp"
#include "openfield/rng.hpp"
#include "openfield/soldier.hpp"
#include "openfield/spatial_grid.hpp"
#include "openfield/terrain.hpp"
#include "openfield/types.hpp"
#include "openfield/unit.hpp"

namespace openfield {

// One tick's worth of decisions submitted by a single commanded unit.
//
// A unit with commanded children (Legion, in v1) fills childDirectives, one
// entry per child it is actively addressing this step. These become the
// named children's receivedOrder -- informational input to that child's own
// policy, not a direct override of what it does.
//
// A unit with no commanded children (Cohort, in v1) fills ownOrder, which
// becomes its own currentOrder directly. A future echelon that is both
// commanded and has commanded children could fill both.
struct UnitStepInput {
  UnitId unit = kInvalidUnit;
  std::optional<UnitOrder> ownOrder;
  std::vector<std::pair<UnitId, UnitOrder>> childDirectives;
};

// A single self-contained battle instance. Every World owns all of its own
// state -- no globals, no shared mutable state between instances -- so many
// can be stepped independently, in parallel, with per-instance seeded RNG.
class World {
 public:
  explicit World(uint64_t seed);

  FactionId addFaction();
  UnitId addUnit(FactionId factionId, Echelon echelon, UnitId parent);
  SoldierId addSoldier(UnitId centuryUnit, Vec2 position, float facing, uint16_t soldierClassId = 0);
  uint16_t registerSoldierClass(SoldierClass soldierClass);

  void setFormation(UnitId unitId, FormationType type, int ranks, int files, float rankSpacing,
                     float fileSpacing, Vec2 anchor, float facing);

  // Moves every soldier in `unitId` directly to its assigned formation slot
  // (and facing). setFormation deliberately never does this itself -- tests
  // and hand-built scenarios often position soldiers explicitly before
  // configuring a formation and rely on setFormation leaving position alone.
  // Scenario builders that want soldiers to start already formed up (rather
  // than all spawned at one point and marching into place) call this once,
  // right after setFormation.
  void snapToFormationSlots(UnitId unitId);

  void setCommandedEchelons(std::vector<Echelon> echelons);
  bool isCommanded(Echelon echelon) const;

  void step(const std::vector<UnitStepInput>& inputs, float dt);

  const Unit& unit(UnitId id) const { return units_.at(id); }
  const Soldier& soldier(SoldierId id) const { return soldiers_.at(id); }
  const std::vector<Unit>& units() const { return units_; }
  const std::vector<Soldier>& soldiers() const { return soldiers_; }
  const std::vector<Faction>& factions() const { return factions_; }
  const std::vector<SoldierClass>& soldierClasses() const { return soldierClasses_; }
  const std::vector<CombatEvent>& events() const { return tickEvents_; }

  uint64_t tick() const { return tick_; }
  RNG& rng() { return rng_; }

 private:
  // Returns, per unit id, whether that unit was the explicit target of a
  // childDirective this tick -- propagateOrders needs this to know which
  // units already have a precisely-addressed receivedOrder it must not
  // overwrite with a generic offset-derived one.
  std::vector<bool> applyStepInputs(const std::vector<UnitStepInput>& inputs);
  void propagateOrders(const std::vector<bool>& explicitlyAddressed);
  void stepCombat(float dt);
  void stepMorale(float dt);
  void stepCharges(float dt);
  void stepMovement(float dt);
  void stepFatigue(float dt);
  void stepSeparation();
  void recomputeFormationAnchors();

  // Fraction (0..1) of how boxed-in `soldier` is by living allies in roughly
  // the direction it would flee -- see stepMorale. Purely geometric: reads
  // local crowd density around the soldier's actual position, not any
  // authored "can't retreat" rule.
  float escapeBlockFraction(const Soldier& soldier) const;

  // Whether a fleeing man has anywhere to run. If enemies block the way he's
  // heading, turns him toward the nearest gap; false if there isn't one.
  bool findWayOut(Soldier& soldier) const;

  // For a man out of the ranks, rallying or on his way back: the nearest enemy
  // within `radius`, and whether his side has at least as many men there.
  struct Threat {
    SoldierId nearest = kInvalidSoldier;
    bool outnumbered = false;
  };
  Threat threatNear(const Soldier& soldier, float radius) const;

  // 0 = room to fight, 1 = jammed against his own side. See docs/combat_formulas.md.
  float crushFraction(const Soldier& soldier) const;
  bool comradeBetween(const Soldier& soldier, const Soldier& enemy) const;
  bool hasRoomToFight(const Soldier& soldier, const Soldier& enemy) const;
  // The nearest enemy an attacking man should leave his place to fight, if any.
  SoldierId enemyToStepUpTo(const Soldier& soldier) const;
  // The same for a class with looseReach, which looks much further, and for men
  // pursuing, who go for fleeing enemies too.
  SoldierId looseQuarry(const Soldier& soldier) const;
  bool mustWaitBehindComrade(const Soldier& soldier, Vec2 moveDirection) const;
  float chaseSpeed(const Soldier& soldier) const;
  void turnToward(Soldier& soldier, float facing, float dt) const;
  Vec2 detourAroundFriends(const Soldier& soldier, Vec2 moveDirection) const;

  // Speed multiplier (0..1) from how many living bodies are in a forward
  // cone ahead of `soldier` along `moveDirection` (a unit vector), within a
  // short radius. Used by stepMovement so pushing through a packed crowd
  // (routing through a dense formation, chasing a target, advancing into a
  // contested space) costs speed instead of the previous all-or-nothing
  // behavior: a full-speed step attempted every tick, then shoved back by
  // stepSeparation, which could leave a soldier making near-zero net
  // progress -- functionally stuck -- for as long as the crowd around it
  // persisted. See docs/combat_formulas.md.
  //
  // `excludeSameUnit`: a soldier's own Century marching in coordinated
  // lockstep isn't a crowd to push through -- everyone is moving the same
  // way at the same time, nobody is actually in anyone's way. Without this,
  // ordinary formation marching counted every rank ahead of you (your own
  // file-mates, always present by construction) as "blockers", so rear
  // ranks were perpetually dragged behind the front rank and a formation
  // stretched into a teardrop the longer it marched. Pass true only for
  // ordinary formation-slot-seeking Advancing; Routing and pursuit movement
  // are not coordinated with anyone, so every nearby body -- including same
  // Century soldiers who are themselves scattered, fighting, or otherwise
  // not moving with you -- is a genuine obstacle there.
  float crowdDragMultiplier(const Soldier& soldier, Vec2 moveDirection, bool excludeSameUnit) const;

  // Formation-slot bookkeeping only (never touches soldier.position): when a
  // soldier dies, every soldier behind it in the same file shifts one rank
  // forward in `unitId`'s formation, so the next time any of them reforms
  // (rallies, returns to slot) it walks to the correct, now-one-closer slot
  // instead of the stale pre-casualty one. See setFormation/stepMovement.
  void collapseFileRankGap(UnitId unitId, int deadRank, int deadFile);

  TerrainGrid terrain_;
  std::vector<Faction> factions_;
  std::vector<Unit> units_;
  std::vector<Soldier> soldiers_;
  // Rank collapses queued by this tick's deaths, applied at the start of
  // *next* tick's stepCombat rather than immediately. Applying immediately
  // would let this same tick's stepMovement react to the newly-promoted
  // rank's now-different slot before combat gets a chance to re-lock the
  // soldier into Melee (if a target is reachable) -- i.e. a soldier would
  // visibly take one step toward the new slot the instant an ally in front
  // died, contradicting collapseFileRankGap's contract that the relabeling
  // has no physical effect of its own. Deferring one tick means the newly
  // reachable target (if any) gets acquired at the top of that tick's
  // stepCombat, locking movement, before stepMovement ever sees the change.
  std::vector<std::tuple<UnitId, int, int>> pendingRankCollapses_;
  std::vector<SoldierClass> soldierClasses_;
  std::vector<CombatEvent> tickEvents_;
  SpatialGrid combatGrid_;
  SpatialGrid separationGrid_;
  std::vector<char> wasHeld_;  // each soldier's `held` as of last tick
  RNG rng_;
  uint64_t tick_ = 0;
  std::vector<Echelon> commandedEchelons_;
};

}  // namespace openfield
