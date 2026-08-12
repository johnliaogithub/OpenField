# Roadmap: explicitly out of scope for v1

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
  `bench_step_throughput.py` ever shows per-soldier compute (rather than the
  measured M7 Python-observation bottleneck) as the actual limiter.
- **Batched, per-agent-viewport rendering.** The current renderer produces
  one global image per instance in Python/PIL. Once Century-level (or finer)
  commanders need their own cropped view, image count scales with (commanded
  units needing vision) × (parallel instances) — a much bigger throughput
  requirement, and PIL won't be fast enough. Likely needs to move into C++
  or onto the GPU.
- **The measured vectorization bottleneck** (`docs/architecture.md`):
  `OpenFieldParallelEnv._build_observation` does O(soldiers) Python work per
  unit per step. Fixing this — moving aggregation into C++, or batching
  observation-building across instances in numpy — is the actual next
  performance task, ahead of any engine-side optimization.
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
