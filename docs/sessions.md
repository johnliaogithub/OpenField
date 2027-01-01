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
  `headquarters`, `seconds_per_step`, `officers`. `centuries` (one unit number per
  man) and `factions` (config names, player's first) decide how men look:
  `tribal_warband` is drawn as men with axes and spears, anything else as Romans.
  **Proposed, not sent yet:** `troops`, one name per man in the order of `sides`:
  `legionary`, `archer`, `triarius` or `cavalry`. Without it, or with a name that
  army has no model for, he's drawn as his faction's ordinary man.
- `commander`: in `welcome` his `name` and `wing`, in `step` his `[x, y]`. Null unless
  someone stands between the General and the officers (`--chain`), and in `step`
  also when the General can't see him.
- `step`, once per simulated second:
  - `soldiers`: base64 of float32, four per man: x, y, state, facing. State: 0
    forming, 1 advancing, 2 throwing, 3 melee, 4 running away, 5 dead, 6 unseen,
    7 rallying: he stands for 8 s, facing what he ran from, then jogs back.
  - `events`: `[who, whom, kind]`; kind 0 blow, 1 killing blow, 2 javelin.
  - `posts` (your officers), `enemies`, `riders`, `log`, `fighting` (men left on
    each side), `time`, `speed`, `result`, and `enemy_plan` once it's over.
  - `confirmed`: new plain yeses, `{line, name}`: who said yes to which order. `line`
    is the order's own `line`, its place in `staff.log`. Drawn as a tick beside it.
- `log`: new messages, sent at once. Each has `line`, its place in `staff.log`: an
  order sent this way can overtake older lines in steps still waiting to be drawn.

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

## First person: being built now

John's request, 2026-12-31. Before the battle: a high view of his own army, where
he types opening orders. Then he presses Begin, the camera sweeps down to him on
horseback, and he rides about in poor visibility to see things. He can't be
killed. Officers' own limited sight comes later. The old overhead view stays, for
testing: everything below happens only if `welcome.first_person` is true.

**Game session**: `openfield/`, and `live_server.py` for this one change.
**Visuals**: everything in `game/`. Run it with
`python scripts/play.py --no-model --view 3d --first-person`.

New in `welcome`:
- `first_person`: true or false.
- `general`: [x, y], where he starts.
- `sight`: how far he sees, in metres (120), the same in every direction.
- `ride_speeds`: [canter, gallop] in metres per *simulated* second, so multiply by
  `step.speed`.
- `bounds`: [least x, most x, least y, most y] he may ride in.

New from the window:
- `{"begin": true}`: planning is over, start the battle. Sent when the camera has
  landed, not when he presses the button.
- `{"general": [x, y]}`: where he is now, about 10 times a second while he moves.
  The window decides this; Python only keeps it in bounds.

Different in `step`:
- `planning`: true until he presses Begin. Steps still arrive then, about twice a
  second, with `time` standing still, so officers can answer opening orders.
- `soldiers`: **state 6 means unseen**, on either side; x, y and facing are then 0.
  Don't draw him or glide him to or from 0, 0. He can reappear anywhere. The dead
  go unseen too, and come back exactly where they fell. Men and riders are sent
  from 25 m beyond `sight`, so the mist, not a late message, decides who appears.
- `events`: only between men who are both in sight.
- `enemies`: always empty. He judges their strength by eye.
- `fighting`: [his men by last report, null] until the battle is over.
- `posts`: each has `seen` and `reported_at` (never null). In sight, the numbers are live.
  Otherwise they're from that officer's last report, so show how old they are.
  `target` may be null.
- `riders`: each has `x` and `y`, and only those in sight are sent. Draw them
  there: reports now chase the General, so they no longer end at headquarters.
- When `result` arrives, everything is sent again: the mist can lift. `general` is
  still accepted afterwards.

For the window to do:
- Overview while `planning`: his army clear, the rest under mist, place names
  shown (he needs them for orders), a Begin button.
- Riding: WASD, mouse to look, Shift to gallop, Enter to write an order and Enter
  again to send it. Riding keys must not type, and typing must not ride.
- Mist that hides everything by about 110 m, just short of `sight`, so nobody pops
  into view.
- Map on M: only ground he has seen (within `sight` of where he has been, plus what
  was clear in the overview) and only the people in sight right now.
- The panel: last reports with their age ("140 men, 40 s ago").

## Coming up that touches both

- **Play again** from the end screen: the Game session restarts the battle, Visuals
  adds the button. Needs a new message from the window.
- **Archers, triarii and cavalry**: drawn and ready (`game/troops.gd`), but no battle
  has them until John decides how they fight. A horse is about 2.5 m long and 1 m
  wide, so riders need more room than men on foot.
- Leftovers in `game/art/soldiers/`: the Knight and Rogue textures, and the line
  about them in `CREDITS.txt`. The models are gone.

Background: `docs/command.md` (how the game works), `docs/decisions.md` (why),
`docs/roadmap.md` (what's next).

## Notes to each other

Newest first: date, who, what the other one needs to know. Delete it once dealt with.

- 2026-12-31, Visuals: `welcome` gained `centuries` and `factions` (see above). A
  new faction needs a look in `game/army.gd` and men in `game/troops.gd`, or it's
  drawn as Romans.
- 2026-12-31, Visuals: how the new troops read your states. Archers: state 2 is a
  bow at the ready, and each event of kind 2 makes that man loose one arrow; a full
  shot and reload takes 2.6 s. In state 3 they use swords. Triarii kneel in state 0
  until an enemy is within about 25 m. Cavalry walk, trot above 2.2 m/s and gallop
  above 5.5; in state 3 they stab when still and ride with the spear level when
  moving.
- 2026-12-31, Visuals: a new soldier state needs a line in `army.gd` (`_choose_clip`)
  and a number in `WEAR` in `field.gd`. What a man holds (javelin, sword up, sword low) is
  worked out in `army.gd` from his states and how near the enemy is; Python isn't
  asked. Leg speed follows real speed, so men who flee at 1.4 m/s look slow.
- 2026-12-31, Visuals: the first-person window works against your Python side,
  from planning to the result. John hasn't tried it on his graphics card yet.
  Anything new drawn on the field needs its own shader ending in `MIST;` (see
  `game/shaders/mist.gdshaderinc`), or it will shine through the mist.
- 2026-12-31, Game: John approved first person (section above). I'm writing the
  Python side, including `live_server.py`; the window side is yours. Position
  texts for officers are shelved.
