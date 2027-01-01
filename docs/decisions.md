# Decisions

The choices that would be costly to undo or tempting to retry, with what was
turned down and why. How things work today is in `command.md` (the game),
`combat_formulas.md` (fighting) and `architecture.md` (the engine). To add one:
date, choice, alternatives, reason, and what it costs us. If a choice is
reversed, mark it and say why; don't delete it.

| # | Date | Decision |
|---|---|---|
| 1 | 2026-08 | [The engine executes orders; it never chooses them](#1-the-engine-executes-orders-it-never-chooses-them) |
| 2 | 2026-12-29 | [Orders travel by rider, which hides the model's thinking time](#2-orders-travel-by-rider-which-hides-the-models-thinking-time) |
| 3 | 2026-12-29 | [Officers pick from named places, not coordinates](#3-officers-pick-from-named-places-not-coordinates) |
| 4 | 2026-12-29 | [One session object for playing and training](#4-one-session-object-for-playing-and-training) |
| 5 | 2026-12-30 | [Officers think on events, plus one alarm they set themselves](#5-officers-think-on-events-plus-one-alarm-they-set-themselves) |
| 6 | 2026-12-30 | [Models for officers, rules for everyone below](#6-models-for-officers-rules-for-everyone-below) |
| 7 | 2026-12-30 | [Code does the geometry and checks the answer](#7-code-does-the-geometry-and-checks-the-answer) |
| 8 | 2026-12-30 | [The 3D view is a separate Godot program](#8-the-3d-view-is-a-separate-godot-program) |
| 9 | 2026-12-30 | [Soldiers are animated on the graphics chip](#9-soldiers-are-animated-on-the-graphics-chip) |
| 10 | 2026-12-30 | [Holding and attacking are different ways to stand](#10-holding-and-attacking-are-different-ways-to-stand) |
| 11 | 2026-12-30 | [Men with no way out fight](#11-men-with-no-way-out-fight) |
| 12 | 2026-12-30 | [The enemy follows a secret plan, by rule](#12-the-enemy-follows-a-secret-plan-by-rule) |
| 13 | 2026-12-31 | [The General is on the field and sees 120 m](#13-the-general-is-on-the-field-and-sees-120-m) |
| 14 | 2026-12-31 | [The warband charges and fights man by man; Romans keep their ranks](#14-the-warband-charges-and-fights-man-by-man-romans-keep-their-ranks) |
| 15 | 2026-12-31 | [Chasing a beaten enemy is an order, not a habit](#15-chasing-a-beaten-enemy-is-an-order-not-a-habit) |
| 16 | 2026-12-31 | [Three levels of command, each speaking only to the next](#16-three-levels-of-command-each-speaking-only-to-the-next) |
| 17 | 2027-01-01 | [A yes is a tick; only news is words](#17-a-yes-is-a-tick-only-news-is-words) |
| 18 | 2027-01-01 | [Centurions march to any spot and see only what is near](#18-centurions-march-to-any-spot-and-see-only-what-is-near) |

## 1. The engine executes orders; it never chooses them

**Choice.** C++ moves men, fights and breaks morale. Who attacks what, and
when, is decided in Python, by a rule, a model or a player.

**Instead of** putting tactics in the engine, where they would run faster.

**Why.** Every commander, from a scripted Centurion to a trained model, is
swappable without touching C++, and a trained one isn't secretly helped by
built-in tactics. The engine stays deterministic: same seed, same battle.

**Cost.** Behaviour that sits on the line needs an argument each time. Stepping
up to an enemy 3 m away is the engine's; going to help the next block isn't.

## 2. Orders travel by rider, which hides the model's thinking time

**Choice.** The battle never pauses. A model starts thinking when the rider
leaves, and its answer takes effect when he arrives or it finishes, whichever is
later.

**Instead of** pausing while models think, or showing a spinner.

**Why.** Language models take seconds, and a real General's orders did too. The
delay becomes part of the game instead of a loading screen.

**Cost.** An officer decides on what he could see when the rider set out, so his
answer can be slightly out of date.

## 3. Officers pick from named places, not coordinates

**Choice.** An answer is an action and a place from a list, enforced by a JSON
schema: `attack enemy_left`, `move hill`.

**Instead of** map coordinates, or free text that code then interprets.

**Why.** Small models are bad at coordinates and good at choosing from a list,
and an impossible answer can't be returned. Names also follow a moving enemy.

**Cost.** Officers can only go to places with a name. Ground beside an enemy had
to be added to the list before they could attack from the side.

## 4. One session object for playing and training

**Choice.** `GameSession` has no window and no clock. The 2D view, the 3D view,
the tests and training all drive the same one.

**Instead of** a game loop, with a separate simplified environment for training.

**Why.** An officer trained on something other than the real game learns the
wrong game. In training the simulation waits for each answer, so a battle
replays exactly on any hardware.

**Cost.** Nothing in the session may assume there's a player or a screen.

## 5. Officers think on events, plus one alarm they set themselves

**Choice.** An officer is asked again on a new order, enemy contact, heavy
losses or a destroyed target. He may also set one alarm ("when I arrive", "when
Titus is fighting") and leave himself a note.

**Instead of** asking every few seconds, or giving him tools and letting him run
as a free agent.

**Why.** Flanking takes two steps, so he has to be able to say "then". Asking on
a timer costs far more calls: we counted 13 to 18 a battle this way and up to 75
if every officer kept setting the shortest timer. The free hosted allowance is
about 100 a day per model.

**Cost.** Small models sometimes set pointless alarms.

## 6. Models for officers, rules for everyone below

*Partly replaced by [16](#16-three-levels-of-command-each-speaking-only-to-the-next): centurions can be models too, as an option.*

**Choice.** Three officers a side can be models. Centurions follow rules, even
when they show judgement, such as swinging into the side of an enemy who is
fighting the Century next to them.

**Instead of** a model for each Century.

**Why.** Six more callers a side would use up the free allowance in a battle or
two. The rule also runs every second, which no model could.

**Cost.** Centurions have no personality yet. A small local model could change
this.

**Tried and dropped.** Letting *attacking* Centuries go round as well. They were
left idle for up to 90 s instead of 19 s, because they already go for the nearest
enemy and the detour only delayed them.

## 7. Code does the geometry and checks the answer

**Choice.** An officer is told what the map means ("hill: 45 m ahead, past
enemy_centre", and a list of ways back), and code overrules a retreat that would
run into the enemy. His report then says so.

**Instead of** relying on a bigger model or a longer prompt, or sending a
picture of the map.

**Why.** With distances and directions alone, officers fell back toward a hill
behind the enemy. Better facts fixed it in our test cases, and the check covers
the times a model ignores them.

**Cost.** Each check takes away a little freedom, so it stops only what is never
sensible. Bad judgement is left alone: it's part of the game.

## 8. The 3D view is a separate Godot program

**Choice.** Python runs the battle and sends Godot every man's position once per
simulated second. Godot draws the movement in between and sends back typed orders.

**Instead of** drawing more in pygame, or moving the game into Godot.

**Why.** Training never has to load graphics, and a crash in one can't corrupt
the other.

**Cost.** Two programs to start and keep in step.

**Don't retry: Linux Godot under WSL.** It draws through WSL's own 3D driver,
which crashed the Intel graphics driver and froze the whole computer. On WSL the
game runs the Windows version of Godot.

## 9. Soldiers are animated on the graphics chip

**Choice.** All poses are baked into one texture, and a shader animates 960 or
more men in one batch, with three levels of detail.

**Instead of** a normal animated character for each man.

**Why.** Hundreds of separately animated characters are too slow for an ordinary
laptop, and larger armies are a goal.

**Cost.** A new animation needs a baking step (`game/tools/bake_soldier.gd`), and
men can't react to the ground or each other in detail.

## 10. Holding and attacking are different ways to stand

**Choice.** Under an attack order a man leaves his place for an enemy within 3 m.
Under a hold order he never does.

**Instead of** one rule for both. Men used to stand idle beside a fight, or whole
units ordered to hold would charge.

**Why.** "Hold" has to mean it, or orders mean nothing.

**Tried and dropped.** Letting any second-rank man step into a gap. Men squeezed
between their own front rank until 132 were fighting 60. Now a man steps up only
where there's room to swing.

## 11. Men with no way out fight

**Choice.** A breaking man looks for a gap in the enemy round him and runs for it.
Without one, he fights on.

**Instead of** running straight away from whoever he was fighting, as before,
which could be into other enemies.

**Why.** It's sensible, and it gives the player a choice: close the ring and
they fight to the last, or leave a gap and they run.

## 12. The enemy follows a secret plan, by rule

**Choice.** Six plans and four starting lines, picked from the battle's seed. The
player learns which plan it was at the end.

**Instead of** a model as the enemy General, or one plan with random details,
which is what we had and which got boring after one game.

**Why.** Rules cost no calls, can be tested, and can be balanced by playing
hundreds of battles without a screen. The aim is that every plan can be beaten
and no single way of playing beats them all.

**How it measures up.** Battles won out of 9 by officers who stick to one plan:

| You | gang up | dig in | pincers | heavy wing | bait | reserve | all 54 |
|---|---|---|---|---|---|---|---|
| Hold and never react | 0 | 0 | 6 | 0 | 1 | 1 | 8 |
| Each straight ahead | 7 | 8 | 4 | 4 | 3 | 8 | 34 |
| Everyone at the centre | 5 | 9 | 4 | 7 | 6 | 7 | 38 |
| Wings round, all at the centre | 3 | 3 | 2 | 6 | 3 | 6 | 23 |
| Centre holds, wings join | 4 | 7 | 5 | 2 | 4 | 9 | 31 |

Before this, against the single old plan, "centre holds, wings join" won 8 of 8 and
going straight ahead 0 or 1 of 8. Still uneven: everyone at the centre is the
best habit (70%), going straight ahead wins 63% where we aimed for about a third,
and `reserve` and `dig_in` are the easiest plans. Nine battles can't settle a
difference of one or two. Three unfinished battles count as not won.

**Left out for now.** A scout's hint about the plan at the start. Scouts will be
real units once there is fog of war, not a line of text.

## 13. The General is on the field and sees 120 m

**Choice.** You ride the field in first person, in mist. Python leaves out what you
can't see before anything reaches the window. Riders start from you and find you.

**Instead of** a camera over the whole field, or sending everything and letting
the window hide it.

**Why.** Where you stand becomes a decision: near one officer you see and command
him well, and the others less. Filtering in Python means no drawing mistake can
give the enemy away, and the same rule can later limit the officers.

**Left out for now.** Officers' own limited sight, and any danger to you. Sight is
a plain circle: hills, trees and men don't block it.

## 14. The warband charges and fights man by man; Romans keep their ranks

**Choice.** Tribesmen run in from 25 m, hit harder on arrival and leave their ranks
for any enemy they can reach. Told to hold, they still rush whoever comes near.
Romans throw, run the last 12 m, then fight in ranks. All of it is faction data.

**Instead of** both sides walking up and keeping formation, with only their numbers
different.

**Why.** The two armies should feel different to fight. It's a simplification: Roman
writers also describe Germans in dense wedges and shield walls.

**How it measures up.** 18 battles each, keyword officers. Before, the warband lost
all 54. Its shield, nerve and skill were raised as well, or it would still lose.

| You | won | your dead | their dead |
|---|---|---|---|
| Everyone attacks (before: 18, 69, 179) | 7 | 284 | 260 |
| Marcus and Titus attack, Gaius waits (before: 18, 92, 172) | 15 | 274 | 272 |

Keeping a wing back is still too strong. These include men running at a real run
when they flee (2.9 m/s and up, not a walk), which lets more of them get away and
rally: of about 170 who fled in a battle, 138 rallied against Romans and 63 against
the warband. Men whose Century is broken never do.

## 15. Chasing a beaten enemy is an order, not a habit

**Choice.** Men only run down the fleeing if their officer orders `pursue`. He's
asked once when an enemy wing near him breaks.

**Instead of** every soldier chasing whoever runs, or leaving it to the General.

**Why.** It's a real choice with a price, and it shows character: a chase stops men
from rallying, but tires and scatters yours and leaves a hole in the line.

**How it measures up.** 18 battles against each enemy, keyword officers, with Gaius
chasing and not: enemies killed while running went from 6 to 12 a battle against
Romans and 7 to 9 against the warband. Wins hardly changed (3 to 4, 10 to 11).

## 16. Three levels of command, each speaking only to the next

**Choice.** With `--chain`, you give orders to one officer, and he gives them to six
centurions. All seven are models. Every step is a rider carrying a sentence; nobody
sees another's plan. Centurions share one character, so what they do differently comes from
where they stand. The rules of 6 still run under them as reflexes.

**Instead of** one model that moves all six centuries directly, or centurions who
answer to you (`--centurions`, still there).

**Why.** Misunderstanding, delay and initiative are the game, and each step adds some.
It also scales: a bigger army adds officers, not work for the player.

**How it's built.** The commander answers for the whole cohort at once, with one line per
century, so he costs one question and not six. What centurions do alone reaches him
at most every 20 s, or he and they would set each other off without end.

**How it measures up.** One battle only, against Romans who gang up (seed 1,
qwen3.8-27b, "Attack and destroy the enemy"), so it shows behaviour, not strength:

| Who commands | Result | Our dead / theirs | Questions |
|---|---|---|---|
| three officers | lost at 432 s | 350 / 114 | 18 |
| six centurions | lost at 413 s | 345 / 242 | 34 |
| Titus and six centurions | unfinished at 242 s, quota gone | 215 / 103 | 47 |

Orders and reports travel both steps, and centurions do as Titus says. Titus himself
changed his mind every 20 to 40 s and repeated orders to hold.

**Letting Titus think** (2027-01-01, Cerebras, same model, seeds 1-6, mean of six):

| Titus | Won | Our dead / theirs | His orders | Questions |
|---|---|---|---|---|
| answers at once | 0 | 335 / 212 | 23 | 74 |
| thinks first, clearer advice | 1 | 297 / 180 | 11 | 56 |

He now keeps to one plan and attacks in pairs, front and side. He loses fewer men but also
kills fewer, so he isn't clearly better at winning. Clearer advice without thinking
(three battles) didn't help. Pairs often fight one enemy century for over 100 s without
breaking it. Why is the next thing to find out.

**Cost.** More questions, about 12 for every simulated minute, and a slower army: an order to a centurion
passes through two rides.

## 17. A yes is a tick; only news is words

**Choice.** A centurion answers with `obeys` (yes or no) and, apart from it, `news`. A bare
yes shows in his commander's next prompt and wakes nobody. A refusal, news with the answer to
an order, or a change he made by himself wakes the commander. Titus answers you the same way:
a yes is a tick beside your order.

**Instead of** one sentence after every decision, which Titus had to read and you had to skip.

**Why.** Two fields, so that a yes can't hide what came with it. And what matters most
doesn't rest on anybody mentioning it: the game itself tells Titus when a century is
beaten, on either side.

**How it measures up.** Cerebras, same model. Titus spoke to you about 21 times a battle
before, 7 after (six battles). Centurions first filled `news` in 3 answers of 4; told that
Titus already sees losses and fights, 1 in 6. Titus is asked 17 times a battle, not 24 (two
battles).

**Changed the same day.** John's left flank fought from 150 s and he first heard of it at
302 s, nearly lost: told to keep quiet, Titus kept quiet about that too. Now code decides
what the General must hear: a flank engaged, breaking or lost, an enemy broken. Titus
words it, and if he leaves it out it is added for him. He speaks of "my left flank", by
where men stand now and not where they started; code swaps any name that slips through.

**Caught on the march.** A centurion who comes to blows on his way somewhere is asked at once,
with the numbers on both sides and his note of what he set out to do. Before, nothing asked
him, and one took 74 s to say he was held up.

**Cost.** News a model forgets to give is lost, unless the game notices it too.

## 18. Centurions march to any spot and see only what is near

**Choice.** A centurion's move is a place, a direction and a distance: "25 m to the left of
enemy_second", "40 m ahead of here". He is shown centuries within 100 m and those his order
names, each with whom it fights, which of its sides are open, and what he'd strike from where
he stands. Changes [3](#3-officers-pick-from-named-places-not-coordinates) for centurions;
officers with a wing still pick from names.

**Instead of** a `support` action, or pictures for a model that can see.

**Why.** "Help Pullo" used to mean "stand next to Pullo", which is worth nothing. In ten
fights of two centuries against one: standing beside 44 dead and 350 s, not there at all
49 and 370 s, striking the side 12 and 128 s. An action for that would mend one case; a spot
covers helping, flanking and closing gaps. Measuring from an enemy matters because he moves.
The failures were missing facts and missing moves, which a picture wouldn't have supplied.

**How it measures up.** "Help Pullo against enemy_third" now becomes a march to that
enemy's side. Two battles: one won, one lost, the same as those two without it, so
no proof yet that it wins more.

**Found on the way.** A rule sends an idle century to its neighbour's aid (see 6), but
only within one Cohort, so it was off for lone centuries. It now looks across the Legion.
