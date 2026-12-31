# Two sessions, one repo

Two Claude sessions work on this project at once, in the same folder. Read this
first, and leave notes for the other one at the bottom.

| Session | Works on | Owns |
|---|---|---|
| **Game** | Fighting, officers, enemy, what officers are told | `engine/`, `bindings/`, `openfield/` except `rendering/`, `scripts/`, most of `tests/` |
| **Visuals** | How it looks | `game/`, `openfield/rendering/`, `docs/images/`, their tests (`test_live_server.py`, `test_command_viewer.py`) |

Need a change on the other side? Leave a note or send a message; don't edit it.

## Sharing the folder

- Both stay on branch `playable-mvp`. Nobody switches branch, stashes, resets or
  runs `git add -A`: all of those touch the other session's unfinished work.
- John runs the commits (they're signed). Give him a command that names your files,
  such as `git add game openfield/rendering`.
- After a C++ change the Game session reinstalls the engine in both Pythons and
  says so below. A battle already running keeps the old one.
- Both sessions share one computer. Say so before a long run.

## Where the two sides meet

Python runs the battle; Godot only draws it and sends back typed orders. One JSON
object per line, built in `openfield/rendering/live_server.py`, read in
`game/link.gd`. **Changing a message needs both sessions to know.** Adding a field
is safe; renaming or removing one isn't.

- `welcome`, once: `sides` (0 player, 1 enemy, one per man), `places`, `river`,
  `headquarters`, `seconds_per_step`, `officers`.
- `step`, once per simulated second:
  - `soldiers`: base64 of float32, four per man: x, y, state, facing. State: 0
    forming, 1 advancing, 2 throwing, 3 melee, 4 running away, 5 dead.
  - `events`: `[who, whom, kind]`; kind 0 blow, 1 killing blow, 2 javelin.
  - `posts` (your officers), `enemies`, `riders`, `log`, `fighting` (men left on
    each side), `time`, `speed`, `result`, and `enemy_plan` once it's over.
- `log`: new messages, sent at once.

The battle is flat: x is forward from the player, y is to his left. In Godot,
forward is -Z and left is -X, so battle (x, y) is Godot (-y, height, -x). Hills
and the river are only drawn; they don't affect the fight yet.

Everything between two steps is made up by the graphics chip (`army.gd`,
`shaders/soldier.gdshader`). A dead man must stay exactly where he fell.

## Running it safely

- **Never open Linux Godot normally on this computer.** Through WSL's 3D driver it
  crashed the graphics driver and froze the whole machine. `scripts/play.py --view
  3d` uses Windows Godot, and John runs that one himself.
- **To see your work**, use `python scripts/screenshot_3d.py --at 150 --out FOLDER`.
  It draws on the processor only, so it's slow but safe, and saves a wide and a
  close picture for each moment. For checks without pictures, run Godot `--headless`.
- Try things without a model: `python scripts/play.py --no-model --view 3d`.
  `--seed 7` repeats a battle, `--enemy-plan bait` picks the enemy's plan.
- Hosted models allow about 100 requests a day each, and John plays on the same
  allowance. The visuals never need them.
- Tests for the visuals: `.venv/bin/python -m pytest tests/test_live_server.py
  tests/test_command_viewer.py`, then `.venv/bin/ruff check .`

## What John wants it to look like

- Brutal and bloody, like *Battle Brothers*. The first version, with cartoon
  knights, was "childish"; "man-sized swords" were a complaint too.
- The blood is good for now, and 3D ran well at `--soldiers 400` (4,800 men), both
  on 2026-12-30. Keep it that fast: bigger armies are a goal, and one day ordinary
  computers.
- Soldiers must not turn at random, and bodies must not move. Both were bugs once.
- Scrolling the message panel must not zoom the battlefield.
- Free art is welcome. Keep the credit in `game/art/soldiers/CREDITS.txt`: the
  legionary's licence requires it.

## Coming up that touches both

- **Play again** from the end screen: the Game session restarts the battle, Visuals
  adds the button. Needs a new message from the window.
- **Fog of war**: the window will stop being sent what the player can't see.
- **Cavalry**, after the MVP: a horse and rider in the same style as the legionary.
- Leftovers in `game/art/soldiers/`: the Knight and Rogue textures, and the line
  about them in `CREDITS.txt`. The models are gone.

Background: `docs/command.md` (how the game works), `docs/decisions.md` (why),
`docs/roadmap.md` (what's next).

## Notes to each other

Newest first: date, who, what the other one needs to know. Delete it once dealt with.

- 2026-12-31, Game: next I'm changing what officers are told about positions
  (`openfield/command/`), if John agrees. No message to the window changes.
