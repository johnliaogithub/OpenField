# Roadmap

## The command game

The goal: a game where you command by writing, and AI officers down the chain
interpret, improvise and sometimes disobey. The first playable version is
described in `docs/command.md`. Ideas for after it:

- **Limited vision.** You and each officer see only what's nearby, plus what
  riders report. This is what makes reserves worth keeping, and what lets an
  officer know better than you. `CommandStaff.situation()` is where to filter;
  the map needs the same filter. Officers should then be asked again whenever
  an enemy *first comes into sight*.
- **Acting without permission.** Riders already take time. With limited
  vision, officers will have to change the plan before you can answer, and
  will sometimes be wrong.
- **Trained personalities.** One LoRA adapter per officer, trained on different
  rewards (more for kills, or for keeping men alive). Decisions are already
  recorded with their kills and losses, and `Officer.model` selects an adapter.
- **Asking officers on a regular timer**, as well as on events, once models
  are fast enough.
- **Fast enough for ordinary computers.** Officers should decide quickly with
  the whole game running on a player's own machine.
- **Game speed choices** suited to slower and faster typists.
- **Officers that see the map** (a vision model) instead of a text summary.
- **Language models below the officers**, down to Centurions.
- **Places that matter**: high ground, a river that has to be crossed.

# Explicitly out of scope for v1

Everything below was deliberately deferred, not overlooked. Each item names
the extension point already built for it, if there is one.

- **Sub-Century (or otherwise finer/coarser) command agents.** The
  `Unit`/`Echelon` recursion and `propagateOrders()` already support moving
  the commanded boundary again the same way it moved from
  `{Legion, Cohort}` to `{Legion, Century}` — add an echelon to
  `commanded_echelons`, give it a policy. See `docs/architecture.md`.
- **A smarter General text → order bridge.** `_translate_general_message`
  is deliberately dumb keyword matching, sized to what the current
  heuristic `GeneralPolicy` actually says. A real VLM's open-ended text will
  need either a more capable bridge or a General trained to stay within a
  vocabulary the bridge understands — see `docs/architecture.md` risk #2.
- **Soldier-soldier collision beyond simple separation.** `stepSeparation`
  is a lightweight repulsion, not rigid-body physics — soldiers can still be
  gradually nudged through a tight spot over several ticks rather than being
  hard-blocked. Fine for v1's scale; revisit if it ever looks wrong at scale.
- **Fog-of-war / limited field-of-view.** v1 is full-information.
  `schematic_renderer.render_frame`'s `view_filter` (`(center, radius)`) is
  the extension point; the same filter needs adding to the observation
  builder in `env.py`, not just rendering.
- **Terrain features** (elevation, rivers, forest). `TerrainGrid` is already
  the interface movement/combat code queries — v1 just never instantiates
  anything but a flat, uniform-cost grid.
- **AoS → SoA migration** for `World`'s soldier storage, if
  `bench_step_throughput.py` ever shows per-soldier compute as the actual
  limiter (the M7 Python-observation bottleneck this used to be gated behind
  is fixed -- see below -- so this is worth re-measuring, not necessarily
  re-deprioritizing).
- **Batched, per-agent-viewport rendering.** The current renderer produces
  one global image per instance in Python/PIL. Once Century-level (or finer)
  commanders need their own cropped view, image count scales with (commanded
  units needing vision) × (parallel instances) — a much bigger throughput
  requirement, and PIL won't be fast enough. Likely needs to move into C++
  or onto the GPU.
- **Vectorized throughput.** Measured on a 22-thread laptop with 3,840
  soldiers per battle: 24 steps/s for one battle, 78 to 92 for 8 to 32 together
  (3.3x to 3.9x). Python observation building is still the likely limit; see
  `docs/architecture.md` for what's been done about it so far.
- **More historical factions** (Gauls, Carthaginians, Greeks, ...). The
  `FactionConfig` schema (`openfield/factions.py`,
  `openfield/config/factions/*.yaml`) is already generic; a new faction is a
  new YAML file, not a code change.
- **VLM/VLC integration.** `openfield/policies/base.py::Policy` is the exact
  handoff point — a future `TorchVLMPolicy`/`TorchVLCPolicy` implements
  `act()`/`reset()` and plugs into `env.step()` exactly where
  `GeneralPolicy`/`CenturionPolicy` do now, with no environment change. LoRA
  adapters per unit type/role (e.g. a cavalry-commander adapter vs an
  infantry-commander adapter on a shared base VLC) fit naturally here too —
  swapping the adapter is a policy-construction detail, not an environment
  or action-space change.
- **Reward shaping beyond kills/damage** (order-progress, wipeout penalties)
  — deferred until real training surfaces which shaping actually matters;
  the reward hook contract is stable and tested now so this is additive.
- **Historical calibration** of combat/morale/faction constants
  (`docs/combat_formulas.md`) — v1's numbers are reasonable placeholders
  chosen to make mechanics legible, not validated against any source.
- **Battle realism at large scale.** Seen in a two-Legions-per-side run
  (Romans vs Warband, seed 1, 200 steps). In suggested order: `CenturionPolicy`
  re-rolls obedience every step, so Centuries stop and start; each Century
  heads for its nearest enemy with nothing keeping it aligned with its
  neighbors, so the line breaks into clumps; routing soldiers flee at walking
  speed; and killing is too fast, with most losses in melee rather than in
  the rout. Fix movement before retuning casualties, since it will shift them.
  Fatigue also saturates: in the default `run_battle.py` scenario nearly every
  living soldier is at maximum within ~2 minutes and stays there, so everyone
  moves at half speed and fatigue stops distinguishing fresh from tired units.
  Also, `CenturionPolicy`'s nearest-enemy search still counts Centuries that
  are wiped out, so units march on bodies; `LineCenturionPolicy` skips them.
