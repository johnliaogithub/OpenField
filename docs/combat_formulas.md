# Tunable constants

Defaults are reasonable placeholders, not historically calibrated -- expect a
tuning pass once heuristic-vs-heuristic battles are watchable (M5+). Each
section below is added as the milestone that introduces it lands.

## Movement (M1)

All defined in `engine/src/world.cpp` unless noted.

| Constant | Value | Meaning |
|---|---|---|
| `kFormingTolerance` | 0.15 m | Below this distance to target, a soldier is `Forming` (settled) rather than `Advancing`. |
| `formationSpeedMultiplier(Line)` | 1.0 | Baseline marching speed. |
| `formationSpeedMultiplier(Column)` | 1.15 | Marching order is faster than a fighting line. |
| `formationSpeedMultiplier(Testudo)` | 0.45 | Locked shields, slow and tight. |
| `fatiguePenalty(fatigue)` | `1 - 0.5*fatigue` | Up to 50% slower at full fatigue. |
| `kFatigueGainPerSecond` | 0.02 /s | Fatigue rises while `Melee`/`Throwing`/`Routing`. ~50s of fighting reaches full fatigue. |
| `kFatigueGainMarchingPerSecond` | 0.001 /s | Fatigue rises while `Advancing`; not at all while waiting behind a fighting comrade. |
| `kFatigueRecoveryPerSecond` | 0.01 /s | Fatigue falls while `Forming` (resting in formation) -- deliberately half the gain rate; tiring out is faster than catching your breath. |
| `SoldierClass.baseSpeed` | 1.4 m/s (default) | Roughly a marching pace; per-soldier-class, not global. Roman Legion 1.4 m/s, Tribal Warband 1.6 m/s (`config/factions/*.yaml`). |
| Internal tick | 0.2 s (5 Hz) | See `docs/architecture.md`. RL `step()` is a configurable multiple of this, decoupling agent decision frequency from movement/combat resolution frequency. |

**Max speed**, fresh (no fatigue), flat terrain, no crowding: `baseSpeed *
formationSpeedMultiplier`. A fresh Roman legionary in Column tops out at
`1.4 * 1.15` &asymp; 1.61 m/s (&asymp; 0.32 m per tick, &asymp; 3.2 m per 2 s RL
step); a fresh Warband skirmisher, `1.6 * 1.15` &asymp; 1.84 m/s. Testudo is
deliberately slow (Roman: `1.4 * 0.45` &asymp; 0.63 m/s). `Routing` (fleeing)
and pursuit movement (see below) don't get the formation multiplier at all
(chaotic, not a formal march) -- they run instead (see "Flight and
pursuit are run").

Terrain always multiplies into soldier speed via `TerrainGrid::at(pos)
.moveCostMultiplier`, even though v1's only terrain is flat (`1.0` everywhere)
-- see `engine/include/openfield/terrain.hpp`.

**Separation.** After movement resolves each tick, `World::stepSeparation`
pushes any two living soldiers closer than `kMinSoldierSeparation` (0.6m)
apart, using the same spatial-grid-bounded pattern as combat. This is a
lightweight boids-style repulsion, not rigid-body physics -- soldiers can
still be nudged through a tight spot over several ticks, but they can't
literally occupy the same point or walk straight through an opposing line
with zero separation. Two soldiers found exactly coincident (e.g. spawned on
top of each other) get pushed apart along a direction deterministically
derived from their id pair, so the outcome doesn't depend on tick-processing
order.

Comrades also drift apart, gently (`kElbowRoomStrength` 0.15), when closer than
`kElbowRoom` (1.0 m).

**Waiting.** An `Advancing` soldier with a fighting (or waiting) comrade of his
own Century just ahead (`kHoldDistance` 1.15 m) stops: `Soldier::held`. Without
this, rear ranks kept walking to their slots and crushed their own front rank.

**Detours.** An `Advancing` soldier who finds another friendly Century ahead
(`kDetourRadius` 2.2 m) turns aside. The whole Century passes on the side it is
already on, so two blocks sent to one spot end up beside each other.

**Crowd drag** (`World::crowdDragMultiplier`) scales a moving soldier's speed
down by how many living bodies (any faction) sit in a forward cone ahead of
it (`kCrowdCheckRadius` 1.5 m, `kCrowdConeCosine` 0.5 &asymp; a 120&deg;-wide
cone), `kCrowdDragPerNeighbor` (0.15) fractional speed lost per body found,
floored at `kCrowdDragMinSpeedFraction` (0.15) so a soldier squeezing through
a packed crowd always makes *some* headway, just slowly, rather than the
previous all-or-nothing behavior: a full-speed step attempted every tick,
shoved back by `stepSeparation` afterward, which could leave a soldier
making near-zero net progress -- functionally stuck -- for as long as the
crowd around it persisted. Applies to both `Routing` flight and ordinary
`Advancing` movement -- except a soldier's own Century doesn't count as
"crowd" while it's coordinated `Advancing` (`excludeSameUnit=true` for that
call site only): everyone marching together in the same formation toward the
same target isn't obstructing each other, and counting your own file-mate
one rank ahead as a "blocker" -- which every non-front rank always has,
purely by standing in formation -- dragged each rank progressively further
behind the one ahead of it the longer a march went on, stretching a tidy
rectangular formation into an ever-elongating teardrop with no bound. Front
rank has nothing ahead of it and was never dragged, so the front stayed
compact while the rear thinned out behind it. `Routing` and pursuit movement
still count every nearby body, including same-Century ones -- those aren't
moving in coordinated lockstep with you, so they're a real obstacle.

**Flight and pursuit are run** at `kFleeMultiplier` (2.1) times walking speed: 2.9 m/s
for Romans, 3.4 for the warband. Full tiredness costs a fleeing man a quarter of it.

**Ordered pursuit** is `Engage` with aggression 0.9 or more (`UnitOrder::isPursuit`).
Men then go for fleeing enemies within 25 m, which nobody otherwise does, at 3.0
times walking speed, and tire as fast as in a fight. A Century still stops for
enemies who stand within 20 m. Any blow at a fleeing man does double damage.

**Pursuit.** A soldier in `Melee` whose target has started `Routing` isn't in
a stable mutual lock anymore, so `stepMovement` lets it advance toward the
target's current position (subject to the same crowd drag) instead of
freezing in place the way a soldier `Melee`-locked against a still-fighting
opponent does. Without this, a soldier could stay bit-for-bit frozen at one
spot for as long as its target remained in range, however long that took
(often several real seconds once the target got crowd-jammed) -- which read
as a soldier stuck in place while enemies visibly routed past nearby, even
though the underlying state machine was working as designed.

## Combat (M2)

Defined in `engine/src/combat.cpp` unless noted. `SoldierClass` combat fields
(`engine/include/openfield/soldier.hpp`) are placeholders until M6's
data-driven faction configs.

```
P(hit) = clamp( 0.5                                   # kBaseHitChance
   + attacker.skill
   - shield_block(defender, isMissile, isFrontal)      # 0 unless attacked frontally
   - defender.armor_reduction * 0.5                    # armor also softens being hit, not just damage
   + flank_bonus                                       # 0 front / 0.15 side / 0.30 rear
   - fatigue_penalty(attacker.fatigue) + fatigue_penalty(defender.fatigue)   # up to +-0.15
   - 0.20 * crush(attacker) + 0.15 * crush(defender)    # 0 = room to fight, 1 = jammed
   + local_support_bonus                                # +-0.02 per net man, capped +-0.20
   , 0.05, 0.95)

damage = base_weapon_damage * uniform(0.7, 1.3) * (1 - defender.armor_reduction)
```

- **Frontal/side/rear** is the angle between the defender's facing and the
  direction the attack comes from: <=45 deg frontal, <=135 deg side, else rear.
  Shields (`shield_block`) only reduce hit chance against frontal attacks.
  Men turn at 4 rad/s: towards their opponent in a fight, towards where they're
  going on the march, and not at all when shuffling within 2 m of their place.
- **Leaving the ranks.** Under an Engage order a man steps out of his place to
  an enemy within `5 m x aggression` (3 m at the usual 0.6) if his nerve holds,
  no comrade is in between, and nobody stands within 0.9 m of the spot he'd
  fight from. At aggression 0 he never does: that's how a unit holds its ground.
- **Charging.** When an attacking Century's front is within `charge_distance` of
  the enemy's (Rome 12 m, warband 25 m), all of it runs at `charge_speed` (3.0 and
  3.4 m/s) until 3 s after it should have hit. Each man's first blow within 1.5 s of
  running does `charge_impact` more damage (+25%, +75%). Running tires like fighting.
  The next charge needs the enemy 15 m beyond charge distance again. Units that hold
  don't charge.
- **Fighting loose.** A class with `loose_reach` (warband 12 m) leaves its ranks for
  any enemy that near with a clear path and room to fight, looked up every 0.8 s
  among the 8 nearest. The share of warriors within 12 m of an enemy who are actually
  fighting rose from 16% to about 25%; Romans in ranks stay near 14%.
- **Waiting ranks** stop at 1.05x their rank spacing behind the men ahead. When
  they bunched closer, attackers got more local support than a standing line and
  landed twice the hits.
- **Testudo** multiplies `shield_block` by 2.5x against missiles only (frontal
  arc), modeling locked overhead/forward shields against thrown weapons --
  it does nothing extra against melee.
- **Crush** counts comrades of any unit within `kCrushRadius` (0.8 m): one is
  free, four or more is a full crush. Formation spacing is wider than that, so
  a tidy block, and the front rank of an ordinary fight, score 0.
- **Fatigue** had its signs swapped until 2026-12-30: tired men hit more often
  and were harder to hit.
- **Local support** counts only the attacker's own Century and the defender's own
  Century, so merging blocks gains nothing. It is counted once per attack from a single spatial-grid
  neighbor scan around the defender (living soldiers within 5 m,
  `kLocalSupportRadius`), classified ally-of-attacker vs ally-of-defender --
  not a separate O(n) pass.
- A soldier only proactively searches for a target -- closing distance,
  using a missile weapon -- while its Century's order is `Engage`. Without
  an `Engage` order, it still fights back in pure self-defense if an enemy
  is *already within melee range* (the search radius itself is capped to
  `meleeRange` in that case, so this can never escalate into a new
  `Throwing` engagement): being marched straight through, or past, a
  point-blank enemy without reacting isn't realistic, and armies large
  enough to have units still converging on each other (or executing some
  other order) while others are already in contact need this to avoid
  soldiers visibly walking past each other unharmed. This is deliberately
  narrower than a real `Engage` order -- no pursuit, no missile use, no
  acquiring anyone not already adjacent -- so it stays a reflex, not a
  substitute for actually being ordered to fight.
- `armorReduction` does double duty (a stand-in for both "hard to hit" and
  "hits don't hurt as much") until real stat tables replace these defaults.

## Morale and rout (M3)

Defined in `engine/include/openfield/morale.hpp`. Morale is simulated ground
truth on each soldier (bottoms-up: individual fear, nearby casualties,
fatigue), not a value any commander sets -- see `docs/architecture.md`.

| Constant | Value | Meaning |
|---|---|---|
| `kMoraleRegenPerSecond` | 0.02 | Passive recovery while alive and out of the fight. Fighting men, and those waiting right behind them, don't recover, or an even fight runs to the last man. |
| `kMoraleShockHitTaken` | 0.08 | Morale lost by the soldier who was just hit. |
| `kMoraleShockAllyDeath` | 0.05 | Morale lost by living allies within `kMoraleShockRadius` (6 m) of a fresh kill. |
| `kMoraleShockAllyRouting` | 0.03 | Morale lost by living, non-routing allies within range of a soldier who was *already* Routing at the start of the tick. |
| `kMoraleBoostHitLanded` | 0.04 | Morale *gained* by a soldier for landing a hit -- see below. |
| `kMoraleBoostAllyKill` | 0.03 | Morale *gained* by living allies of the killer (not the killer itself, which already got credit above) within `kMoraleShockRadius` of a fresh kill. |
| `kWaveringMoraleThreshold` | 0.35 | Below this: `kWaveringHitChancePenalty` (0.10) hit-chance penalty when attacking, and won't start a *new* engagement (an attack already underway continues). |
| `kRoutMoraleThreshold` | 0.15 | Below this: `SoldierState::Routing` -- flees, ignores formation slot, doesn't fight. |
| `kRallyMoraleThreshold` | 0.30 | Above this while Routing (and the Century isn't Broken): returns to `Forming`. Deliberately above the rout line to avoid flip-flopping right at the threshold. |
| `kBrokenRoutingFraction` | 0.5 | Fraction of a Century's living soldiers currently Routing before the Century itself becomes `UnitState::Broken`. |
| `kBrokenMoralePenaltyPerSecond` | 0.10 | Extra morale drain applied to a Broken Century's remaining non-routing soldiers each tick, so the rest tend to follow. |

**Rallying.** A man who stops running stands for 8 s (`kRallySeconds`) facing what he
ran from, then jogs back at 1.7 times his walk, slowing over the last 15 m. He only
stops where the enemy doesn't outnumber his side within 15 m. If an enemy comes
within 10 m while he rests, he goes for him, however shaken, unless
his side is outnumbered there: then he runs again for at least 5 s (`World::threatNear`).
Once he's jogging back he has decided: he only fights what gets within reach.

Notes on the mechanism, not just the numbers:

- Ally-death and ally-routing shocks reuse `World`'s spatial grid (already
  rebuilt for combat that tick) rather than a separate O(n) scan.
- The ally-routing shock uses soldiers who were routing *at the start of the
  tick*, not soldiers who just started routing this tick -- this keeps the
  cascade an order-independent single pass and makes panic visibly take a
  tick or two to spread, rather than an instant same-tick chain reaction.
- Each soldier can only take an ally-routing shock once every
  `kRoutingShockCooldownSeconds` (2.5s, `Soldier::routingShockCooldown`).
  Without this, a soldier stuck near the *same* lingering routing ally (e.g.
  crowd-jammed, unable to actually get away -- see `crowdDragMultiplier`)
  took the shock every single 0.2s tick for as long as proximity lasted: a
  continuous drain, not "witnessing panic spread startles you" (a discrete
  realization that doesn't re-strike every tick from an unchanging
  situation). This was the dominant driver of an unrealistically fast whole-
  army rout: soldiers who were never even hit were routing within seconds of
  first contact purely from proximity to one routing neighbor. Measured on
  `scripts/run_battle.py`'s scenario (seed 1): before this fix, ~95% of the
  losing side was routing within 20-26s of first contact, with only ~12-15%
  casualties taken by that point. After, sustained real fighting (melee
  peaking near 100 simultaneous engagements) continues for roughly 80s
  before routing becomes dominant, and morale measurably recovers afterward
  as combat tapers off. Total losing-side casualties by battle's end also
  rose as a result (to roughly 55-60% in that same scenario) -- higher than
  the historical reference below, since more actual fighting now happens
  before routing takes over rather than most losses coming from being cut
  down mid-flight; a further calibration pass (e.g. narrowing the
  `moraleFragility` gap between factions) would be the next lever if that
  needs tightening further.
- `Broken` is sticky in v1: once triggered there's no code path back to a
  non-Broken state for that Century. A real historical unit essentially never
  reconstitutes mid-battle once it's gone, so this is a reasonable simplification, not
  an oversight -- revisit if that turns out to feel wrong once battles are watchable.
- Rally is blocked while the soldier's own Century is Broken, even if that
  soldier's individual morale recovers -- consistent with "the unit is gone,"
  not "this one soldier feels braver."
- **Morale isn't only ever drained.** `kMoraleBoostHitLanded` fires for
  every soldier who lands a hit (every `CombatEvent` is already a landed
  hit; nothing needed for misses), and `kMoraleBoostAllyKill` for living
  allies of the killer near a fresh kill (same once-per-tick saturation cap
  as the negative ally shocks, and excludes the killer itself, which already
  got direct credit). Before these existed, morale had a downside for
  whoever was taking damage but nothing on the other side of the same
  exchange to offset it -- in a fight between two evenly matched forces,
  *both* sides only ever trended toward routing, regardless of which one was
  actually winning a given local exchange, which is why identical forces
  along a long symmetric front (e.g. two full Legions facing off) routed
  everywhere roughly together rather than the side actually losing a local
  fight breaking while the side actually winning it held its ground.
  Verified two ways: a C++ regression test (`test_morale.cpp`) confirms a
  decisively stronger side ends a fight with higher average morale than the
  weaker side, not just a symmetric mutual decline; and on a real
  Roman-vs-Warband battle (`scripts/run_battle.py`'s scenario, seed 1) the
  winning (Roman) side's average morale now stays at ~0.99-1.00 for the
  *entire* battle, including while heavily engaged, rather than drifting
  down like the losing side's does.
- **This is the engine's ground truth; it isn't the only morale a policy
  ever sees.** `OpenFieldParallelEnv(shared_century_morale=True)` (the
  default) reports a Century's `avg_morale` as a single tactical value --
  nearby enemy/friendly troop density, not this event-driven psychological
  simulation -- instead, everywhere a Century's morale appears in
  observations. The engine itself, and everything in this section, is
  unaffected either way; see `docs/architecture.md`.

`SoldierClass.moraleFragility` (default 1.0) multiplies every shock magnitude
above (not regen) for that soldier. This is the mechanism M6's per-faction
configs use to make e.g. a Warband break faster than a Roman legionary under
identical punishment -- a data difference, not a branch in the engine.

**Surrounded men don't run.** A man about to flee looks for a gap: a direction
with no fighting enemy within `kWayOutRadius` (15 m) and 30&deg; either side. He
takes the one nearest to straight away from the threat, and men already running
steer the same way. With no gap he stays and fights, whatever his morale, for at
least `kCorneredSeconds` (3 s) before looking again (`World::findWayOut`). So
closing a ring makes the enemy fight to the end, and leaving a gap lets them run.
In 8 sample battles, 0.2% of the time men spent running was with enemies all round.

**Escape-blocked routing.** A soldier packed in by its own living allies in
roughly the direction it would flee needs *more* than the ordinary morale
loss to actually start routing -- cornered troops keep fighting because
flight isn't a real option, not because they're braver. Purely geometric
(`World::escapeBlockFraction`): counts living allies within
`kEscapeCheckRadius` (4.5 m) inside a cone roughly behind the soldier
(`kEscapeConeCosine` = 0.3, ~108&deg; wide), saturating at `kEscapeFullBlockCount`
(3) allies. That fraction scales down the *effective* rout threshold by up to
`kEscapeThresholdReduction` (0.75, i.e. a fully boxed-in soldier needs morale
under 0.0375, not 0.15). Only gates the transition *into* Routing -- an
already-routing soldier isn't forced back by local crowding, which would
flicker it in and out of Routing as the crowd around it shifts tick to tick.

The radius/count were originally tuned tighter (3 m / 5 allies) and, while
individually unit-tested to prove the mechanism worked, turned out to have
almost no visible effect in real battles: a Roman-style 8-rank, 1.2 m-spaced
line saturates it easily, but Tribal Warband -- the faction whose whole
`moraleFragility` premise is that it breaks and routs, i.e. the one this
mechanism actually needs to matter for -- is deliberately shallower and
looser (6 ranks at 1.6 m spacing, see `tribal_warband.yaml`), so a typical
Warband soldier rarely had 5 living allies within 3 m behind it. A/B measured
on a real battle (`scripts/run_battle.py`'s scenario, seed 1): with the
original tuning, isolating just this mechanism moved the tick the whole
Warband force finished routing by about 1 RL step (~2s) versus having it
disabled entirely -- real, but not something a person watching would notice.
The current, wider tuning moves it by roughly 2 steps (~4s) instead. Neither
is a huge swing; this mechanism measurably slows the *edge* of a rout
cascade, not the outcome, which is expected since actual living-ally density
around any one soldier changes constantly as a formation is mid-collapse.

## Target acquisition and occlusion (M2, revisited)

`World::stepCombat`'s nearest-enemy search (`engine/src/world.cpp`) has two
refinements beyond plain nearest-distance:

- **Routing enemies aren't valid *new* targets.** A soldier already fighting
  someone who starts routing keeps fighting them (or a Century under Engage
  keeps closing on one it's deliberately pursuing) -- but a soldier isn't
  auto-locked onto a *different*, unrelated routing enemy that happens to
  jostle within range. Before this, a fleeing soldier squeezing through a
  packed formation (see Separation below) could freeze bystanders in `Melee`
  for several real seconds just by lingering nearby.
- **A living ally standing between attacker and a melee-range candidate
  blocks that specific engagement** (`kBodyHalfWidth` = 0.35 m corridor
  around the straight line between them, `kOcclusionEndMargin` = 0.15 m
  ignored near either end). This only applies within `meleeRange` -- a
  missile throw is allowed to arc over a shorter ally in front, a gladius
  thrust is not. Deliberately geometric, not rank-based: a soldier whose
  actual neighbors are dead or gapped can fight from any nominal rank: see
  the rank-collapse note below.

**Rank collapse on death.** When a soldier dies, every soldier behind it in
the same file shifts one rank forward in `Formation::slotToSoldier`
(`World::collapseFileRankGap`) -- bookkeeping only, so the *next* time any of
them heads back to a formation slot (rallying, reforming) it walks to the
now-one-closer slot instead of the stale pre-casualty one. This never moves
anyone directly and is never used to gate combat (occlusion above is purely
positional). It's deliberately deferred one tick
(`World::pendingRankCollapses_`), applied at the very start of the *next*
tick's `stepCombat` rather than immediately: applying it mid-tick would let
that same tick's `stepMovement` react to the newly-promoted soldier's now-
different slot before combat gets a chance to re-lock it into `Melee` (if a
target is now reachable), which would visibly nudge the soldier a step
forward the instant an ally in front died -- the deferral means the promoted
soldier's own next `stepCombat` call re-acquires a target and locks movement
before `stepMovement` ever sees the change.

## Faction configs (M6)

Roman Legion and Tribal Warband are both expressed as `SoldierClass` +
formation-spacing + heuristic-policy data, loaded from
`openfield/config/factions/*.yaml` (`openfield/factions.py`). Nothing about
the engine or the heuristic policy classes branches on which faction it is --
see `docs/architecture.md`. The two v1 profiles:

| | Roman Legion | Tribal Warband |
|---|---|---|
| `has_missile` | true (pilum) | false |
| `shield_block` | 0.20 | 0.15 |
| `armor_reduction` | 0.20 | 0.05 |
| `morale_fragility` | 0.85 (steadier) | 1.05 (breaks a little sooner) |
| `skill` | 0.05 | 0.03 |
| charge | 12 m, +25% | 25 m, +75% |
| `loose_reach` | 0 (keeps ranks) | 12 m |
| policy `loyalty` | 0.85 | 0.5 |
| policy `aggression` | 0.6 | 0.85 |

Not historically calibrated -- a first data-driven pass meant to make
heuristic-vs-heuristic battles between the two feel qualitatively different,
per the same "reasonable defaults" caveat as the rest of this document.

