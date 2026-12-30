# Architecture

OpenField simulates tactical-level medieval battles (Roman legion first) as a
foundation for training small Vision-Language Models (VLMs) as battlefield
Generals and Vision-Language-Code Models (VLCs) as unit commanders. v1 has no
learned agents anywhere — both sides are heuristic — because the goal was to
get the simulation and command hierarchy right before training touches it.
Combat/morale formulas and their tunable constants live in
`docs/combat_formulas.md`, and the playable command game in
`docs/command.md`; this document is about structure, not numbers.

## Repo layout

```
engine/       C++ simulation core. No Python awareness.
bindings/     pybind11 module (_openfield_core). The only place C++ and Python meet.
openfield/    Python package: env.py (agent-facing API), scenario.py + factions.py
              (world construction), policies/ (heuristic now, learned later),
              rendering/ (debug visualization only).
tests/        Python tests (pytest). C++ tests live in engine/tests/ (Catch2).
scripts/      run_battle.py (watch a heuristic battle, GIF or --live), bench_step_throughput.py.
docs/         this file, combat_formulas.md, roadmap.md.
```

## The command tree: `Unit` and `Echelon`

Legion → Cohort → Century → (soldiers) is one recursive `Unit` type
(`engine/include/openfield/unit.hpp`) distinguished only by an `Echelon`
enum, not separate C++ types per level. **Which echelons currently have an
external command agent is a `World`-level config
(`World::isCommanded(echelon)`), not a property of `Unit` itself.** v1 commands
`{Legion, Century}` — the General and the Centurion. Cohort exists in the tree
purely as an organizational pass-through with no agent of its own, the same
role Century played in the original two-level design. Moving the commanded
boundary is a config change plus a policy to train, not a data-model rewrite:
the tree's depth and which level holds real soldiers is entirely a property
of how a scenario is *built* (`openfield/scenario.py`), never hardcoded in
the engine.

Soldiers are always heuristic executors, never their own learned agent —
individual-soldier realism (casualties, formation integrity, morale) without
needing per-soldier policy inference, which wouldn't be tractable at legion
scale.

## Two roles, two action shapes: General (VLM) vs Centurion (VLC)

- **General (Legion)** emits free text (`spaces.Text`, `general_action_space`
  in `spaces.py`) — the VLM layer. It communicates *intent*, not mechanics.
- **Centurion (Century)** emits the precise, structured order
  (`unit_order_space`) — the VLC layer, and the only action shape the
  engine's movement/combat code ever actually consumes.

The engine still only understands numeric `UnitOrder`s, so something has to
turn the General's text into geometry. `OpenFieldParallelEnv
._translate_general_message` is that bridge: deliberately dumb keyword
matching ("retreat" / "hold" / else-advance), not a policy — its only job is
giving `World::propagateOrders` a coarse structured order to spread down
through the non-commanded Cohort layer to each Century, so there's *something*
numeric for a Century to react to before its own policy runs. The real
tactical judgment happens at the Centurion, whose observation carries both
that coarse derived position (`received_order`) and the General's raw text
(`general_message`) untouched — see `policies/heuristic/century_fsm.py`.
Swapping the keyword bridge for something smarter (or training the General to
emit text a *smarter* bridge parses) doesn't require touching the engine or
the Century's action shape at all.

## Command compliance: `receivedOrder` vs `currentOrder`

Every `Unit` has two order fields:

- **`receivedOrder`** — what a superior most recently asked for. Purely
  informational; the simulation never acts on it. Derived every tick by
  `World::propagateOrders` for *every* unit with a parent, regardless of
  whether the unit itself is commanded — a commanded unit sitting below a
  non-commanded pass-through (Century below Cohort below Legion, in v1)
  still needs to see what its chain of superiors intends, and nothing else
  sets it in that case. A unit that was the explicit target of a
  `childDirective` this tick (a mechanism the engine still supports for a
  future echelon with commanded children of its own) keeps that precise
  value instead of getting a generic derived one.
- **`currentOrder`** — what the unit is actually doing. For a commanded
  echelon (Legion, Century), its own agent sets this directly. For a
  non-commanded echelon (Cohort, in v1), it's derived each tick from the
  parent's `currentOrder`, re-anchored to that child's slot in the parent's
  formation layout.

The gap between `receivedOrder` and `currentOrder` is disobedience — a
Centurion choosing not to advance when the General said to, for instance
(`century_fsm.py`'s `loyalty` parameter). This isn't a special-cased
mechanic: `World::step` executes whatever `currentOrder` ends up being,
indifferent to whether it matches a superior's wish.

## Simulation tick

One internal tick is 0.2s (5Hz): `applyStepInputs → propagateOrders →
stepCombat → stepMorale → stepMovement → stepSeparation →
recomputeFormationAnchors`. An RL `step()` (`openfield/env.py`) advances 10
internal ticks (2.0s) before returning an observation — decoupling agent
decision frequency from combat/movement resolution frequency, so a policy
doesn't need to reissue orders every 0.2s. The chosen action is applied once,
on the first internal tick; it persists as `currentOrder` for the rest.

Combat and movement are ordered deliberately: `stepCombat` resolves attacks
first (using positions from the end of the previous tick), classifying each
engaging soldier's state (`Melee`/`Throwing`/`Advancing`) from actual current
range; `stepMovement` then only moves soldiers *not* locked in combat that
tick. `stepMorale` runs between them so a soldier who just broke (`Routing`)
is excluded from that tick's attacking, and flees instead of advancing,
without either step needing to special-case the other. `stepSeparation` runs
last, after movement, pushing any two living soldiers closer than
`kMinSoldierSeparation` apart — a lightweight boids-style repulsion (not
rigid-body physics) that keeps soldiers from stacking on each other or
walking straight through a line with zero gap. See `docs/combat_formulas.md`.

A soldier's flee direction while `Routing` is computed away from
`Soldier::fleeFromPosition` (`soldier.hpp`), a reference point captured once,
in `stepMorale`, at the tick a soldier starts routing — not re-derived every
tick from its last combat target's live position. The target is very often
still moving (fighting elsewhere, jostled by `stepSeparation`), so deriving
flee direction from it continuously produced a visible zigzag as that
reference wobbled; freezing it once gives a straight escape line instead. See
`scripts/validate_combat.py` and `engine/tests/test_morale.cpp`.

## Agent-facing API

`openfield/env.py::OpenFieldParallelEnv` follows the PettingZoo `ParallelEnv`
shape. Agent ids are generated from `commanded_echelons`
(`openfield/agents.py`), not hardcoded — `legion_roman_0`, `century_roman_0`,
etc. Every agent, on both sides, goes through the identical `env.step(actions)`
regardless of whether its policy is heuristic (all of v1,
`openfield/policies/heuristic/`) or, later, learned — that interchangeability
is the entire reason this API exists before any training happens. A future
`TorchVLMPolicy`/`TorchVLCPolicy` implements the same `Policy` protocol
(`openfield/policies/base.py`) and plugs in with zero environment changes.

Observations are agent-scoped aggregates (self/child/friendly/enemy unit
rows, recent events) — never a raw per-soldier array; a commander doesn't
perceive individual soldiers, and it would blow the observation budget at
hundreds-of-soldiers scale. v1 uses full/perfect information (no fog-of-war);
`schematic_renderer.render_frame`'s `view_filter` param is the extension
point a future limited-FOV observation would reuse — see `docs/roadmap.md`.

`child_units`/`friendly_units`/`enemy_units` are each capped at
`MAX_CHILDREN`/`MAX_VISIBLE` (8) rows (`openfield/spaces.py`) — necessary at
any scale (an observation can't grow with army size), but the rows shown are
the `MAX_VISIBLE` *nearest* by formation-anchor distance (`env.py::_unit_rows`),
not the first `MAX_VISIBLE` by construction order. That distinction is
invisible at small scale (a handful of Centuries per side all fit under the
cap regardless of order) but matters a great deal at large scale: with more
than 8 enemy Centuries per side — routine once a battle has more than one or
two Cohorts — naive list-order truncation showed *every* Century in the army
the same fixed handful of "visible" enemies near one edge of the deployment,
so a Century standing right next to its actual opposite number couldn't see
it at all. First surfaced simulating two full Legions per side (120
Centuries/side): the whole engagement collapsed to two contact points near
either flank instead of a broad-front clash, and total casualties (~1%) gave
it away immediately — real battles at that scale should see substantially
more of the line in contact.

**Shared Century morale** (`OpenFieldParallelEnv(shared_century_morale=True)`,
the default): what a Century reports as its own `avg_morale` -- in its
`self_unit`, and in any `child_units`/`friendly_units`/`enemy_units` row that
happens to be a Century -- can be either the plain average of its own
soldiers' individual ground-truth morale (the engine's real, event-driven
simulation, unaffected by this switch either way -- see
`docs/combat_formulas.md`), or a single value shared by the whole unit,
computed by `env.py::_compute_shared_century_morale`: pressured down by
living enemy soldiers in nearby Centuries, propped up by living friendly
soldiers in nearby Centuries (support at half the pressure rate -- the same
asymmetry as the engine's own morale shocks/boosts). This only changes what
a Centurion agent *perceives* (and, downstream, what a policy that reads
`avg_morale` decides, e.g. `CenturionPolicy`'s retreat threshold) -- routing,
hit-chance penalties, and every other combat mechanic still runs off the
engine's real per-soldier simulation regardless of this setting. O(Centuries²)
per step, computed once and cached alongside the other unit stats, not
per observing agent -- centuries in the hundreds even at the largest scale
this project runs at, negligible next to the O(soldiers) work elsewhere.

Rewards (`OpenFieldParallelEnv._compute_rewards`) are a stubbed-but-real
signal — kills/damage attributed up each soldier's `Unit` ancestor chain. A
General has no soldiers of its own to fight with, so its reward is entirely a
small weighted share of its faction's Centurion agents' own rewards, found by
faction membership rather than tree adjacency (Legion's direct children are
the non-agent Cohorts). Order-progress and wipeout terms are deferred to
whenever real training starts and reward shaping matters; nothing here is
exercised by a trainer yet, but it's unit-tested so the contract doesn't
silently rot.

## Rendering

Two renderers, both reading `World` only through the pybind11 accessors,
never anything C++-internal:

- `rendering/schematic_renderer.py` — static PIL images (`run_battle.py`'s
  default GIF/PNG output). Colors by soldier *state*.
- `rendering/live_viewer.py::LiveViewer` — an interactive pygame window
  (`run_battle.py --live`): scroll to zoom, click-drag to pan. Colors by
  *faction* first (a ring overlay marks Melee/Routing) since telling the two
  sides apart at a glance matters more when watching live than a single
  static frame does.

Neither is on the training critical path; both would be far too slow inside
a vectorized training loop — see `docs/roadmap.md` on batched rendering.

## Vectorization

Every `World` owns all of its own state — no globals, no shared mutable
state — so many can be stepped in parallel. `bindings::step_batch` releases
the GIL once and dispatches across a small persistent `ThreadPool`
(`engine/include/openfield/thread_pool.hpp`); `openfield/vector_env.py`
wraps this as `VectorOpenFieldEnv`, reusing `OpenFieldParallelEnv`'s
per-instance logic (action translation, observation building, rewards)
rather than duplicating it — only the actual `world.step()` call is batched.

**Original measured finding (M7, `scripts/bench_step_throughput.py`):** at v1
scale (~1920 soldiers/side), vectorizing across N=8/16/32 instances showed
almost no throughput gain (~1.0-1.2x over a single instance, not the
near-linear scaling parallelizing across cores would suggest). The bottleneck
was Python-side per-instance observation building doing O(soldiers) work
*per observing unit* — see below, since this is now fixed at the source
rather than something vectorization needs to route around. Since
re-measured at 3.3x to 3.9x; see `docs/roadmap.md`.

## Performance at large scale

First stress-tested simulating two full Legions per side (~19,200 soldiers
total, `scripts/run_battle.py --cohorts-per-faction 20
--centuries-per-cohort 6 --faction-names roman_legion roman_legion`), which
surfaced two real, previously-invisible-at-small-scale costs:

1. **`OpenFieldParallelEnv._build_observation` recomputed every unit's
   strength/morale/fatigue aggregate from scratch, per observing agent, by
   rescanning that unit's raw soldier list.** At small scale (a handful of
   Centuries per side) this is cheap. At large scale, many agents' nearest-K
   visible-unit lists overlap heavily (see the nearest-K note above), so the
   *same* Century's stats were being rescanned from its 80 soldiers
   redundantly, up to hundreds of times per step. Fixed by
   `env.py::_compute_unit_stats`: one bottom-up O(total soldiers) pass per
   step (Century sums its own soldiers; Cohort/Legion sum already-computed
   child stats, not soldiers directly, walking `world.units()` in reverse id
   order since a unit's id is always assigned after its parent's), cached
   for that step's observation-building rather than recomputed per unit-row.
   Also: `_unit_rows`' nearest-K sort key used to re-read
   `unit.formation.anchor.x`/`.y` (a pybind11 struct-copy on each access,
   not a free reference read) inside the sort comparator; fetched once per
   candidate up front instead.
2. **`SpatialGrid::forEachNear` always scanned a fixed 3x3 cell neighborhood,
   so the grid's cell size had to be large enough to correctly cover
   whichever caller needed the *largest* query radius** — missile range
   (~15m), even though the overwhelming majority of calls (melee search,
   ally-occlusion, crowd drag, escape-block, local support, morale shocks)
   only needed ~1.5-6m. Every one of those far more frequent small-radius
   queries was paying for a 45m-per-side scan it didn't need. Fixed by
   making `forEachNear` take an explicit radius and scan however many cells
   of a small, fixed bucket size (`kCombatCellSize` = 2m) that radius
   actually requires — small queries now scan a handful of small cells
   instead of a fixed-huge neighborhood; only the rare missile-range search
   pays for a wider scan, and even that scans less total area than before
   since bucket occupancy is much lower per cell.

Combined effect, measured on the same 2-Legions-per-side scenario: a 10-step
profile's Python-side observation-building cost dropped from ~6.2s to
~0.3s (~20x); `stepCombat`/`stepMovement` (the two dominant per-tick C++
costs) each dropped roughly 4-5x. See `docs/combat_formulas.md` for the
per-tick C++ breakdown and full-battle wall-clock numbers.

**Third pass**: `stepCombat`'s per-attacker candidate search allocated a
fresh `std::vector<Candidate>` on every one of (soldiers x ticks)
iterations. Hoisted to a single reused buffer (`.clear()`'d, not
reallocated, each iteration) declared once outside the per-soldier loop --
real heap-allocator pressure at 19,200 soldiers x 10 ticks, worth ~15-20%
more on top of the above. The same struct-copy-in-a-loop mistake from #1
above got reintroduced once already, in `_compute_shared_century_morale`'s
O(centuries^2) pairwise scan (see below) -- worth remembering as a pattern
to watch for specifically in this codebase: pybind11 property access always
looks free from the call site, so nothing about the code *looks* wrong
until you profile it.

**Fourth pass**: `World.soldier_table()` returns every soldier as one numpy
array, and unit totals are computed from it with `np.bincount`. Observations
are built only through `OpenFieldParallelEnv.observe_all()`, which takes the
step's snapshot first. Before that, `VectorOpenFieldEnv` built observations
without refreshing the cached totals, so strength and morale never changed
from their starting values.

## Risks worth attention

1. **The measured M7 bottleneck above** — the actual next performance task,
   not per-soldier engine compute (which the spatial-grid-bounded combat/
   morale/separation scans already keep cheap).
2. **The General's text→order bridge is a placeholder, not a policy.**
   Simple keyword matching works for "advance"/"hold"/"retreat" from a
   heuristic that only ever says those things; it will need to get more
   capable (or get replaced by something that reads the General's actual
   reasoning) once a real VLM produces open-ended text. It's Python-side and
   isolated (`_translate_general_message`), so this is a contained swap.
3. **GIL/threading correctness in `step_batch`.** Safe only because `engine/`
   never calls back into Python and no thread touches a `World` mid-batch —
   a usage contract, not something pybind11 enforces.
4. **Heuristic-vs-learned boundary leakage is the most important long-term
   invariant.** `engine/` encodes only *how* an order executes, never *why*
   it was chosen — no per-faction or per-echelon strategy branching in C++.
   Easy to violate under time pressure ("just add chase-routing-enemy logic
   in C++ for realism").
5. **Combat/morale/faction constants are reasonable defaults, not
   historically calibrated.** Expect a tuning pass once battles are
   watchable — see `docs/combat_formulas.md`.
6. **Determinism across sequential vs threaded execution** is tested
   (`engine/tests/test_determinism.cpp`) but easy to accidentally break with
   a careless future change (iteration-order-sensitive float accumulation,
   unordered containers) — re-run that suite after touching `stepCombat`/
   `stepMorale`/`stepMovement`/`stepSeparation`.
7. No dual-use/content-policy concern: historical melee-combat simulation for
   RL research clears safety screening the way a modern-weapons how-to would
   not — this doesn't constrain how far realism can be pushed.
8. **Python's `hash()` on `str` is randomized per process** (`PYTHONHASHSEED`
   unset by default), so seeding anything from `hash(agent_id)` is silently
   non-reproducible across separate process runs even though a `World`'s own
   RNG (seeded via `env.reset(seed=X)`) is fully deterministic. Always seed
   from `openfield.agents.deterministic_seed(text)` (CRC32-based) instead —
   used throughout `scripts/` and `tests/`.
9. **Don't reach for a hand-authored cap or termination rule when combat
   looks wrong.** Two past bugs that looked like "too many attackers on one
   defender" or "fight never ends" were both actually geometry/mechanics
   bugs (retreat direction computed from the unit's own flip-flopping
   facing instead of the enemy's position; flee direction re-derived every
   tick from a moving reference — see above) — fixed by correcting the
   underlying mechanic, not by capping or terminating anything. Prefer
   `scripts/validate_combat.py`-style before/after measurement over
   eyeballing a render to tell which kind of bug it is.
