# The command game

You type an order. Riders carry it to your officers. Each officer is a
language model that decides what to do and sends a rider back with a report.
The battle never pauses.

## Play

```bash
pip install -e ".[render]"
scripts/serve_officers.sh            # terminal 1: the officers' model
python scripts/play.py               # terminal 2: the game
python scripts/play.py --no-model    # or: simple keyword officers, no server
```

`serve_officers.sh` expects two things under `~/.local/share/openfield`: a
[llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) unpacked
anywhere inside it, and `models/Qwen3.5-2B-Q4_K_M.gguf` from
[unsloth/Qwen3.5-2B-GGUF](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF).

### Hosted models

Bigger, faster officers from a hosted service. Create a key, then:

```bash
# put your key after GROQ_API_KEY= in .env.local (git-ignored), then:
python scripts/play.py --provider groq
python scripts/play.py --provider groq --model openai/gpt-oss-20b
```

| `--provider` | Key | Default model | Free limits (checked 2026-12-30) |
|---|---|---|---|
| `groq` | [GROQ_API_KEY](https://console.groq.com/keys) | `openai/gpt-oss-120b` | 10 requests a minute, 100 a day, per model |
| `cerebras` | [CEREBRAS_API_KEY](https://cloud.cerebras.ai) | `qwen-3.8-27b` | $5 of credit for 30 days, needs a card; 300 requests a minute (2027-01-01) |
| `openrouter` | [OPENROUTER_API_KEY](https://openrouter.ai/settings/keys) | `z-ai/glm-5.3:free` | shown on your OpenRouter account |

On OpenRouter, pick a model that supports structured outputs. Keys are read
only from the environment. Your orders and the officers' situation reports are
sent to the service. A battle takes about 20 requests, most of
them within one real minute at 4x speed, which is over Groq's limit for one
model. So when a model hits its limit the game moves on to `gpt-oss-20b`, then
`qwen3.8-27b`, until the first one is available again. `--model` turns that off
and uses only the model you name. If every model is over its limit for more
than 10 seconds, the log says so and the officer keeps doing what he was doing. To add a service, add it to `HOSTED` in
`openfield/command/providers.py`.

### Who you command

| Option | You give orders to | Questions to the model in a battle |
|---|---|---|
| (none) | three officers, two centuries each | about 20 |
| `--centurions` | six centurions, one century each | about 35 |
| `--chain` | Titus, who commands the six centurions | about 70, or 17 cents on Cerebras |

The last two need `--view 3d`. The enemy and the starting line are the same in all
three. With `--chain`, name what you want done, not who does it: Titus decides that.
What he and his centurions said to each other is printed when the window closes.

You command Marcus (left, cautious), Titus (centre, dutiful) and Gaius (right,
bold). Places: riverbank, hill, farm, camp. Places are labels for now: a hill
gives no advantage and the river can be walked through.

## Key decisions

What was turned down, and why, is in `docs/decisions.md`.

**Officers name places, not coordinates.** An officer answers
`{"action": "attack", "place": "enemy_left", "report": "...", "wake": "nothing", "memory": "..."}`. Small models are
poor at map coordinates and good at picking from a list. The list is sent as a
JSON schema, so the server cannot return a place that doesn't exist.
`CommandStaff.locate()` turns the name into coordinates every second, so
"enemy_left" follows the enemy as it moves. To add a place, add it to
`RIVER_FIELD` in `battlefield.py`.

**Riding hides thinking.** The model starts when the rider leaves. The order
takes effect when the rider arrives or the model finishes, whichever is later.
The catch: the officer decides on what he could see when the rider set out.

**Officers think when something happens**, not on a timer: a new order, the
enemy coming within 60 m, or strength falling below 75%, 50% or 30%. In
between, Centurions fight on their own. Add triggers in
`CommandStaff._notice_events()`.

**Riders go to whoever the order names**, or to everyone if it names nobody.
Each officer is also told who he is, so in "left hold, right attack" both get
the full text and each picks out his part. An officer who is only the destination
("Gaius, move to Titus") gets no rider. Joining a friend means standing about
35 m beside him, and following him if he moves.

**Wings sharing a place line up.** The first one there keeps the spot; the
others stand 35 m to either side, keeping left on the left where there is room. Attacks on
the same enemy are the exception and still converge.

**Nobody retreats through the enemy.** Officers get words, not a map, so the
geometry is worked out for them: a place is marked "past enemy_centre" when he's
in the way, and "Your ways back" lists the places that really lead away from the
enemy. Small models still slip, so `officer.sensible()` checks the answer when it
arrives. A retreat through the enemy goes to the nearest way back instead, or he
stands if there is none, and his report says so. You can still order an advance
through the enemy by naming the place. Test with `eval_officers.py --cases retreat`.

**Disobedience belongs to officers.** `LineCenturionPolicy` always carries out
its Cohort's order. `CenturionPolicy`, which disobeys at random, is still used
by the non-game scripts.

**Centurions look after each other.** A Cohort is two Centuries side by side, so
when it meets the enemy at an angle only one of them gets a fight. A Century told
to hold that has nobody within 30 m of its own swings, as a block, into the side
of the enemy its sister is fighting, if that enemy is within 35 m of its post.
Then it goes back. With an enemy of its own nearby it stays put. These are rules
in `LineCenturionPolicy._help_sister()`, not a language model: six more model
calls a side would use up a free daily allowance within a battle or two.

```mermaid
flowchart TD
    A[Told to hold] --> B{Enemy of his own<br/>within 30 m?}
    B -- yes --> S[Stand fast at his post]
    B -- no --> C{Sister fighting an enemy<br/>within 35 m of his post?}
    C -- no --> S
    C -- yes --> D{Out to that enemy's side?}
    D -- not yet --> E[March round, in formation] --> B
    D -- yes --> F[Attack the side] --> B
```

**The enemy has a secret plan.** The seed picks one of six plans and a starting
line 160 to 260 m away (`openfield/command/enemy.py`). The end screen names the
plan. It's all rules, no model. `--enemy-plan bait` chooses one, `--seed` replays
a whole battle.

| Plan | What he does | A way to beat it |
|---|---|---|
| `gang_up` | Hits your centre from the front and one side | Hit the wing going round |
| `dig_in` | Stands on the hill, comes down after 4 minutes | Go up together, against one wing |
| `pincers` | Wings go round your ends, the centre waits | Go for the lone centre |
| `heavy_wing` | Two wings on one of yours, the third stays back | Go for the one left behind |
| `bait` | The centre comes out, then turns back | Don't follow it |
| `reserve` | The centre waits, then goes for your weakest wing | Win before it arrives |

A waiting wing turns to face anyone within 100 m, and attacks anyone within 40 m
or fighting a friend within 75 m. After 8 minutes everyone attacks.

**Any OpenAI-compatible server works.** llama.cpp on a laptop, vLLM on a
training GPU. vLLM picks a LoRA adapter by model name, so a trained personality
is one string: `Officer(model="gaius-v1")`.

**The scenery is only paint.** The hill, trees, fields and river are drawn by
`battlefield_art.py` and change nothing in the fight. Sparks and the push and
pull in melee are also drawn by the window; only a quarter of ordinary blows
get a spark, so the men stay visible. All of it is generated in code, so there
are no image files.

**Officers work in steps: an action, one alarm, a note.** A flank is two moves,
so an officer answers with what to do now, `wake` (the one thing he wants to be
asked again for: he has arrived, a friend is fighting, or 15/30/60 seconds) and
`memory` (a note to himself, shown to him next time). A new order, enemy contact,
heavy losses or the destruction of his target always reach him as well. To strike
a side he moves to `left_of_enemy_centre`, wakes on `arrived`, then attacks.

- **Pursuit.** When a third of an enemy wing is running within 80 m, the officer is
  asked once whether to `pursue` it. Real models weigh the other enemies nearby; with
  `--no-model` only Gaius (`Officer.chases`) goes. The chase follows the nearest ten
  runners and ends when none are left on the field within 120 m.
- Alarms ring at most every 10 s, and only things that haven't happened are offered.
- An order from the General beats anything the officer was mulling over himself.
  (Until 2026-12-30 such a thought could silently cancel an order still on its way.)
- Waking up and carrying on as before sends no rider.
- Cost: about 13 questions a battle with keyword officers, 18+ in a real Groq
  battle, up to 75 if every officer always sets the shortest timer. Groq's free
  tier gives about 100 a day per model.

**Soldiers avoid each other by themselves.** Each officer is told what his friends
are attacking, so joining a friend head on is his own mistake (a bandage, see the
roadmap). Below him, soldiers
walk round friendly blocks and wait their turn behind a fight, but can still be
crushed together, and crushed men fight worse (`docs/combat_formulas.md`).

**Attacking men leave the ranks, holding men don't.** Under an attack order a man
steps up to an enemy within 3 m if the way is clear and there's room to fight.
A unit that holds stays on its line, throws its javelins and fights what comes
within reach. Before this, any unit with an enemy within 20 m charged, whatever
its orders. The switch is the order's `aggression`, which factions could later
set differently.

How ways of playing do against each enemy plan is in `docs/decisions.md`, number 12.

Two equal lines trade blows evenly for about five minutes, then a tiny edge
decides it, often that one side set off later and is fresher.

**The 3D view is a separate program.** `--view 3d` opens a Godot window
(`game/`). Python still runs the battle and sends the window every soldier's
position once per simulated second; the window glides between them and sends
back typed orders (`openfield/rendering/live_server.py`). Training never loads
it. The hill and river are still only scenery. Soldiers are animated on the
graphics card from one texture of poses (`game/army.gd`), because 960
separately animated characters would be too slow.

`--quality low|medium|high` (default low) controls shadows, grass and detail;
`--soldiers` sets the men per Century. The window is limited to 30 frames a
second. On WSL it runs as a Windows program, from a copy in
`%LOCALAPPDATA%\OpenField`: WSL's own 3D driver crashed and the computer froze
when we tried it. The soldiers are
"Roman Legionary" by vinish.dev (CC BY 4.0, credit required) with fighting and
dying animations by Quaternius (CC0); see `game/art/soldiers/CREDITS.txt`. The
scenery is by Kay Lousberg (KayKit), CC0.

`game/tools/bake_soldier.gd` turns the downloads into one small file with three
levels of detail (5,978, 1,781 and 462 triangles). Python sends one position per
man per simulated second; the graphics chip does all movement in between.

**In first person you are on the field.** With `--view 3d --first-person` you plan
from above, press Begin and then ride about on a horse. You see 120 m. The window
isn't sent anyone much further off, so the mist can't be cheated. Riders leave from
wherever you are, and reports chase you there: near an officer, orders are quick;
far from him, slow. For a wing you can't see, you know only its last report. Time
stands still while you plan, and officers answer at once because they're beside
you. Officers still see everything, and nobody attacks you. Training and the 2D
map are as before: there the General never leaves headquarters.

**One session object for play and training.** `GameSession` has no window and
no clock. `wait_for_model=True` makes the simulation wait for answers, so the
same answers always give the same battle on any hardware.

## Structure

```mermaid
classDiagram
    direction LR
    class CommandViewer {
        +run()
        +tick(real_seconds)
        +handle(event)
    }
    class GameSession {
        +staff
        +env
        +result
        +advance()
    }
    class CommandStaff {
        +riders
        +log
        +wait_for_model
        +send_order(text)
        +orders()
        +locate(place)
    }
    class Officer {
        +name
        +wing
        +personality
        +model
    }
    class DecisionRequest {
        +trigger
        +situation
        +messages
        +schema
    }
    class Decision {
        +action
        +place
        +report
    }
    class Backend {
        <<interface>>
        +submit(request) Future
    }
    class ChatBackend
    class KeywordBackend
    class Battlefield {
        +places
        +headquarters
    }
    class ScriptedEnemy {
        +orders()
    }
    class EnemySetup {
        +plan
        +line
        +pick(seed)
        +spots()
    }
    class LineCenturionPolicy {
        +act(agent, observation)
        -help_sister()
    }
    class OpenFieldParallelEnv {
        +step(actions)
        +observe_all()
        +soldier_table
    }
    class World {
        <<C++>>
        +step(inputs, dt)
        +soldier_table()
    }
    CommandViewer --> GameSession : draws, sends orders
    LiveServer --> GameSession : advances, sends orders
    LiveServer ..> GodotWindow : one JSON line per second
    GodotWindow ..> LiveServer : typed orders, speed
    CommandViewer --> Ground : painted field
    CommandViewer --> SoldierSprites : men by facing
    GameSession *-- CommandStaff
    GameSession *-- ScriptedEnemy
    ScriptedEnemy --> EnemySetup : follows
    GameSession *-- LineCenturionPolicy
    GameSession *-- OpenFieldParallelEnv
    CommandStaff o-- "3 or 6" Officer
    CommandStaff <|-- CohortStaff : --chain
    CohortStaff o-- "1" Officer : commander
    CommandStaff --> Battlefield : looks up places
    CommandStaff ..> DecisionRequest : builds
    CommandStaff --> Backend : asks
    CommandStaff ..> Decision : applies
    Backend <|.. ChatBackend
    Backend <|.. KeywordBackend
    OpenFieldParallelEnv *-- World
```

## One order, start to finish

```mermaid
sequenceDiagram
    actor Player
    participant Staff as CommandStaff
    participant Model as Model server
    participant Env as Env and engine
    Player->>Staff: "Left flank, hold the riverbank"
    Note over Staff: names Marcus, so one rider leaves
    Staff->>Model: situation + order (rider leaves)
    loop every simulated second
        Staff->>Env: current orders
        Env-->>Staff: new positions, casualties
    end
    Model-->>Staff: move, riverbank, "On our way"
    Note over Staff: waits until the rider has arrived
    Staff->>Env: Marcus's Cohort: MoveTo (110, 95)
    Note over Env: Centurions carry it out
    Note over Staff: a second rider brings the report back
    Staff-->>Player: Marcus: "On our way"
```

## The same with three levels (`--chain`)

```mermaid
sequenceDiagram
    actor Player
    participant Titus as Titus (CohortStaff)
    participant Pullo as Six centurions (CommandStaff)
    participant Env as Env and engine
    Player->>Titus: rider: "Destroy them, your way"
    Note over Titus: one answer holds an order, or silence, for each century
    Titus->>Pullo: riders: "Attack enemy_second head on"
    Titus-->>Player: rider: his own report
    Pullo->>Env: each picks an action and a place
    Pullo-->>Titus: riders: their reports, which the General never hears
    Note over Pullo: may act alone on contact, losses or an alarm
    Pullo-->>Titus: what they did alone, at most every 20 s
    Titus->>Pullo: new orders, if he wants any
```

Titus stays behind the middle of the centuries he has left, and rides after them once
they have moved 15 m. On Cerebras he is given time to reason (under 2 s). He is asked on your order, first
contact, heavy losses, his own timer, and when centurions have acted alone. Code:
`openfield/command/cohort.py`. What a centurion sees and may answer: `centurion.py`.
A plain yes is only a tick, at both steps.

## What an officer is doing

```mermaid
stateDiagram-v2
    [*] --> Acting : holds position
    Acting --> Deciding : rider leaves with an order
    Acting --> Deciding : enemy within 60 m
    Acting --> Deciding : heavy losses
    Deciding --> Acting : answer applied
    Deciding --> Acting : no answer, keeps last decision
    note right of Deciding
        His men carry on with the last
        decision while he thinks. A newer
        answer beats an older late one.
    end note
```

## Checking and training officers

`scripts/eval_officers.py` asks 20 orders with known answers. Run it whenever
you change the prompt, the model or an adapter. Results so
far, on a laptop CPU:

| Officers | Correct | One answer |
|---|---|---|
| keyword matching | 11/20 | instant |
| Qwen3.5 2B (default) | 17/20 | about 4 s alone, longer when all three think at once |
| Qwen3.5 4B, first version of the prompt | 16/20 | 12 s alone |

The prompt was adjusted after seeing these same 20 orders, so expect somewhat
worse on orders it hasn't met. With `--provider groq` a run uses 20 of the day's
100 requests and takes a few minutes, because it waits out the per-minute limit.

`--cases ally` asks 16 more about going to a fellow officer ("Marcus, regroup
with Titus"). The 2B model gets 12: 6 of the 8 the prompt was tuned on and 6 of
the 8 it wasn't.

Every battle you play is saved in `battles/` (git-ignored), one file each: a header, every
decision with its full prompt and answer, a snapshot every 5 s (where everyone is, what
he's doing, what was said), and the result with the tokens used. `--record FILE` puts it
elsewhere, and `GameSession(record_to=...)` does the same in code. Each decision has the kills and losses that
followed before the next decision. A LoRA personality is then a choice of
reward over those lines, such as weighting kills up for Gaius and losses up for
Marcus.

Not built yet: the training loop itself, and running many `GameSession`s
together (`VectorOpenFieldEnv` batches plain environments, not game sessions).
