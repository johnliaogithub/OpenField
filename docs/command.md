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

You command Marcus (left, cautious), Titus (centre, dutiful) and Gaius (right,
bold). Places: riverbank, hill, farm, camp. Places are labels for now: a hill
gives no advantage and the river can be walked through.

## Key decisions

**Officers name places, not coordinates.** An officer answers
`{"action": "attack", "place": "enemy_left", "report": "..."}`. Small models are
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
the full text and each picks out his part.

**Disobedience belongs to officers.** `LineCenturionPolicy` always carries out
its Cohort's order. `CenturionPolicy`, which disobeys at random, is still used
by the non-game scripts.

**Any OpenAI-compatible server works.** llama.cpp on a laptop, vLLM on a
training GPU. vLLM picks a LoRA adapter by model name, so a trained personality
is one string: `Officer(model="gaius-v1")`.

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
    class LineCenturionPolicy {
        +act(agent, observation)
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
    GameSession *-- CommandStaff
    GameSession *-- ScriptedEnemy
    GameSession *-- LineCenturionPolicy
    GameSession *-- OpenFieldParallelEnv
    CommandStaff o-- "3" Officer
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
worse on orders it hasn't met.

`play.py --record decisions.jsonl` (or `GameSession(record_to=...)`) writes one
line per decision: the full prompt, the answer, and the kills and losses that
followed before the next decision. A LoRA personality is then a choice of
reward over those lines, such as weighting kills up for Gaius and losses up for
Marcus.

Not built yet: the training loop itself, and running many `GameSession`s
together (`VectorOpenFieldEnv` batches plain environments, not game sessions).
