# Roadmap

## The command game

The goal: a game where you command by writing, and AI officers down the chain
interpret, improvise and sometimes disobey. The first playable version is
described in `docs/command.md`.

### Left for the MVP

- **Tougher enemy.** Going straight ahead wins 63% of battles; the aim is about a
  third. `dig_in` and `reserve` are the weakest plans (`docs/decisions.md`, 12).
- **Tougher warband against a patient player.** Keeping one wing back beats it 15
  times in 18 (`docs/decisions.md`, 14).
- **Play again** from the end screen, without restarting the program.
- **Check the retreat fix with the hosted model**: `eval_officers.py --provider
  groq --cases retreat`. So far only the small local model has been tested.
- **Flanking into a neighbour.** "Hit their centre from the right" sends an officer
  to where their right wing may be standing. He isn't told the spot is taken.

- **First person in poor visibility.** The Python side is done; the window is being
  built (`docs/sessions.md`).

### After the MVP

- **Fog of war for the officers.** You have it in first person; next, each officer
  sees only what's nearby, plus what riders report. This is what makes reserves worth keeping, and what lets an
  officer know better than you. `CommandStaff.situation()` is where to filter.
  Officers should then be asked again whenever
  an enemy *first comes into sight*.
- **Show officers the situation better** (shelved 2026-12-31). They get a distance and one of eight
  directions to each unit, and nothing about how units stand to each other. First
  step: a test set of position questions, then compare richer text with a map
  picture on it. A picture
  costs about 5 cents a battle with qwen3.8-27b, against 1 cent for text.
- **Officers who remember the conversation** (noted 2026-12-31). Each officer keeps a
  chat-like history: your orders, his own reports and what came of them. Today every
  question starts afresh, with only his last note to himself, so reports repeat.
  Watch the length: older parts need summarising to stay quick and cheap. Goes well
  with longer reports (now under 12 words) and fuller characters.
- **Scouts as real units**, with fog of war. You send them out, they can be seen,
  chased and killed, and what they report is late and may be wrong. The enemy's
  secret plan (`openfield/command/enemy.py`) is what they'd be finding out.
- **Cavalry**, after the MVP. A fourth officer with about 60 riders a side, ordered
  in writing like the rest. Rules first, as a marker on the 2D map; horses in 3D
  only if it's fun. Needs: armies of mixed soldier types and more than three wings
  (`wing_units` insists on three), impact from speed and weakness once stopped,
  horses that take up more room and turn slowly, a steady front that can stop a
  charge, enemy plans that use and expect it, and a free horse model with
  matching animations. Pairs well with fog of war: riders are natural scouts.
- **Acting without permission.** Riders already take time. With limited
  vision, officers will have to change the plan before you can answer, and
  will sometimes be wrong.
- **Danger to the General.** Nobody attacks you in first person yet.
- **Trained personalities.** One LoRA adapter per officer, trained on different
  rewards (more for kills, or for keeping men alive). Decisions are already
  recorded with their kills and losses, and `Officer.model` selects an adapter.
- **Brutality like *Battle Brothers*, in the rules as well as the pictures.**
  Losses should hurt and last. Ideas to choose from: wounds that weaken a man or
  an officer for good, armour that breaks before the body does, severed limbs
  and heads, men who panic at the sight of it, veterans you can't easily replace.
- **A campaign where generals die for good.** Battles are linked, survivors carry
  on, and an officer killed in battle is gone forever. Officers aren't on the
  field at all today, so first they need a body that can be hit.
- **Generals who improve with experience, through LoRA.** An officer's adapter is
  trained further on his own recorded decisions and how they turned out, so a
  veteran really is better and losing him costs something. Open questions: when
  to train (between battles?), whether a player's computer can, and how to check
  he got better and not just different.
- **Asking officers on a regular timer**, as well as on events, once models
  are fast enough.
- **Fast enough for ordinary computers.** Officers should decide quickly with
  the whole game running on a player's own machine.
- **Game speed choices** suited to slower and faster typists.
- **Winning isn't only destroying them** (John's idea). Today a side loses at a quarter
  of its men. Instead, as in Battle Brothers, a retreat can be the right choice: outnumbered
  ten to one, you meet them, see it can't be won and pull back in good order, or hold out
  until night. Needs battle goals (hold, delay, break out), a way off the field, an army
  that can walk backwards facing the enemy, nightfall, and a result that counts the men you
  saved. Matters most once battles are linked in a campaign.
- **A boiled-down view for centurions** (John's idea, next to try): not the whole field in
  detail, but a very small picture of it, such as a coarse grid or one word per direction
  ("left: open, ahead: enemy fighting Pullo"). Compare with today's text on saved battles.
- **Officers that see the map** (a vision model) instead of a text summary.
- **Three levels of command in every battle.** `--chain` has one officer over six AI
  centurions. Still open: several cohorts, an enemy with a chain of his own, the 2D
  window, and a model that is free and fast enough for it.
- **Places that matter**: high ground, a river that has to be crossed.
- **Real coordination between officers.** Today each officer is just told what
  his friends are attacking, so piling onto a friend counts as his own mistake.
  That's a bandage: he learns it for free and instantly, two officers ordered at
  the same moment can't know each other's choice, and nobody can agree a plan.
  Ideas: riders between officers, one officer asking another for help, the
  General's plan shared with all, and only knowing what they can see.
- **Bigger armies.** Set with `--soldiers`. Drawing work on the processor is
  small, but the battle itself takes about 23 ms per simulated second for 960
  men fighting, 100 ms for 2,400 and 200 ms for 4,800 (worst 370), all on one
  core. At 4x speed the limit is 250 ms. Played in 3D
  at `--soldiers 400` (4,800 men) on 2026-12-30 and it felt fine. Next: find the slow part of
  `World::step` and spread it over several cores.
- **Better use of interruptions.** Officers sometimes set a pointless alarm (a
  timer that changes nothing) or act before the one they were waiting for. Seen
  mostly with small models. Ideas: better prompt examples, scoring with
  `eval_officers.py --cases wake`, more kinds of alarm, or LoRA training on it.
- **Looser formations, by faction.** Men are tied to a slot in a rectangle, so
  nobody goes through the gap between a Cohort's two Centuries, and a wide line
  doesn't wrap round a narrow one. Men should be able to leave their slot when
  there's an opening, more or less readily by faction: warbands pour through
  gaps and round edges, legionaries mostly keep the line. Leaving it should cost
  something (exposed sides, less support from comrades).
- **Even fights are a coin on its edge.** Two equal lines doing the same thing
  trade blows evenly for about five minutes, then a tiny edge (often whoever set
  off later, being fresher) snowballs into a rout. Something should soften it.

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
