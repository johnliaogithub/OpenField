"""Who the officers are, what they're told, and what they're allowed to answer.

Everything here is a pure function of plain data, so the same prompts are
built in the live game, in evaluation, and in headless training rollouts.
"""

from __future__ import annotations

import enum
import json
import math
import re
from dataclasses import dataclass, replace

from openfield.command.battlefield import Battlefield, direction, distance

WINGS = ("left", "centre", "right")
CENTURIES = ("first", "second", "third", "fourth", "fifth", "sixth")  # left to right
ACTIONS = ("move", "hold", "attack", "pursue", "retreat")
HERE = "here"
MAX_REPORT_CHARS = 100
MAX_MEMORY_CHARS = 160

# What an officer can ask to be called back for: his own next interruption, on
# top of new orders, enemy contact and heavy losses, which always reach him.
ARRIVED = "arrived"
TIMERS = {"after_15_seconds": 15.0, "after_30_seconds": 30.0, "after_60_seconds": 60.0}
NOTHING = "nothing"
FIGHTING = "_fighting"  # after a friend's label: "centre_wing_fighting"

# Ground beside an enemy, out of his reach: where a flank attack starts from.
IN_THE_WAY_M = 30.0  # passing an enemy closer than this means fighting him

BESIDE = ("left_of_", "right_of_")  # as the General sees the field


@dataclass(frozen=True)
class Officer:
    name: str
    wing: str
    personality: str
    # Model name sent with each request. With a multi-LoRA server this is
    # what selects this officer's trained adapter; "" uses the default model.
    model: str = ""
    chases: bool = False  # for KeywordBackend, which can't read a personality
    # What he commands: a "wing" (a Cohort of two Centuries), or one "century". Then
    # `wing` is its number, and `side` the part of the line it starts in.
    unit: str = "wing"
    side: str = ""

    @property
    def label(self) -> str:
        """His force as a place name in answers: "left_wing", "second_century"."""
        return f"{self.wing}_{self.unit}"

    @property
    def called(self) -> tuple[str, ...]:
        """What an order can call him, in lower case."""
        name = self.name.lower()
        if self.unit == "wing":
            return self.wing, name
        return f"{self.wing} century", name, self.side


ROSTER = (
    Officer(
        "Marcus",
        "left",
        "Cautious and protective. You hate wasting men, prefer good ground, and speak up "
        "when an order looks costly. You don't let your men scatter in a long chase.",
    ),
    Officer(
        "Titus",
        "centre",
        "Steady and dutiful. You do exactly what you are told and report plainly.",
    ),
    Officer(
        "Gaius",
        "right",
        "Bold and hungry for glory. You would rather attack than wait, and you boast. "
        "Nothing pleases you more than running down a beaten enemy.",
        chases=True,
    ),
)


# One AI for each Century, in place of the three officers. Left to right. All of one
# character: what sets them apart is where they stand and what they see.
CENTURION_CHARACTER = (
    "An experienced centurion. Brave but not foolish: you carry out your orders, keep an "
    "eye on your neighbours, and act by yourself when waiting would cost lives."
)
CENTURIONS = tuple(
    Officer(name, number, CENTURION_CHARACTER, unit="century", side=side)
    for name, number, side in zip(
        ("Lucius", "Pullo", "Vorenus", "Quintus", "Decimus", "Servius"),
        CENTURIES,
        ("left", "left", "centre", "centre", "right", "right"),
        strict=True,
    )
)


# Commands the centurions above, in the General's name (see cohort.py).
COMMANDER = Officer(
    "Titus",
    "cohort",
    "Steady and dutiful. You carry out the General's order as he meant it, and report plainly.",
    unit="cohort",
)


def addressed_wings(text: str, officers: tuple[Officer, ...]) -> list[str]:
    """Who a rider is sent to: every officer the order names, or all of them
    if it names nobody. Someone who is only where the others are going
    ("Gaius, support Titus", "move to Titus") gets no rider. It's a rough
    sort -- each officer still judges for himself which part is his."""
    lowered = text.lower().replace("center", "centre")
    if re.search(r"\b(all|everyone|everybody|whole army)\b", lowered):
        return [o.wing for o in officers]
    who = "|".join(name for o in officers for name in o.called)
    helped = (
        r"\b(support|help|join|follow|reinforce|relieve|cover|protect|to|towards?|with|beside|near"
        rf"|behind|at|of)\s+(the\s+)?({who})\b"
    )
    lowered = re.sub(helped + rf"(\s+on\s+the\s+({who})\b)?", " ", lowered)
    named = [o.wing for o in officers if re.search(rf"\b({'|'.join(o.called)})\b", lowered)]
    return named or [o.wing for o in officers]


class Trigger(enum.Enum):
    ORDER = "A rider has just brought you a new order from the General."
    CONTACT = "The enemy is now close to your men."
    LOSSES = "You are taking heavy losses."
    AWAITED = "What you were waiting for has happened"
    TARGET_GONE = "The enemy you were attacking is destroyed."
    ENEMY_RUNS = "Enemy soldiers near you are running away"
    CHASE_OVER = "There is nobody left within reach to chase."
    WORD = "Your centurions have acted on their own"  # only for their commander


@dataclass(frozen=True)
class Force:
    """One Cohort as an officer perceives it. `label` doubles as the place
    name in answers: "left_wing" for friends, "enemy_left" for enemies, both
    named from the player's side (enemy_left is opposite our left)."""

    label: str
    x: float
    y: float
    men: int  # alive and not routing
    total: int
    morale: float
    fatigue: float
    commander: str = ""  # friends only: orders say "Titus", answers "centre_wing"
    doing: str = ""  # friends only, e.g. "attack enemy_centre"
    fighting: bool = False  # friends only: his men are in melee right now
    running: int = 0  # enemies only: men fleeing who are still on the field

    @property
    def position(self) -> tuple[float, float]:
        return self.x, self.y


@dataclass(frozen=True)
class Situation:
    """What one officer knows right now. Limited vision belongs in whatever
    builds this: leave a force out here and the officer has never heard of
    it, and cannot name it in an answer either (see allowed_places)."""

    facing: float
    own: Force
    friends: tuple[Force, ...]
    enemies: tuple[Force, ...]


@dataclass(frozen=True)
class Decision:
    action: str
    place: str
    report: str
    wake: str = NOTHING  # one of wake_choices(): when to ask him again
    memory: str = ""  # his note to himself, shown to him next time

    @property
    def order(self) -> str:
        return f"{self.action} {self.place}"


HOLD_HERE = Decision("hold", HERE, "")


@dataclass(frozen=True)
class DecisionRequest:
    """One question for one officer. `messages`/`schema` are all a language
    model needs; the rest lets a scripted backend answer without parsing
    prose, and lets training code label the example."""

    officer: Officer
    trigger: Trigger
    order_text: str
    situation: Situation
    current: Decision
    messages: tuple[dict[str, str], ...]
    schema: dict
    max_tokens: int = 0  # room for an answer longer than an officer's; 0 is the usual


def allowed_places(field: Battlefield, situation: Situation) -> list[str]:
    return [
        HERE,
        *(p.name for p in field.places),
        *(f.label for f in situation.friends),
        *(e.label for e in situation.enemies if e.men > 0 or e.running > 0),
        *(f"{side}{e.label}" for e in situation.enemies if e.men > 0 for side in BESIDE),
    ]


def in_the_way(situation: Situation, spot: tuple[float, float]) -> Force | None:
    """The first enemy he'd run into marching straight from where he is to `spot`."""
    own = situation.own.position
    length = distance(own, spot)
    if length < 1.0:
        return None
    ahead = ((spot[0] - own[0]) / length, (spot[1] - own[1]) / length)
    met = []
    for enemy in situation.enemies:
        dx, dy = enemy.x - own[0], enemy.y - own[1]
        along, aside = dx * ahead[0] + dy * ahead[1], abs(dx * ahead[1] - dy * ahead[0])
        # The angle matters when he's close: a man beside you isn't in your way.
        in_front = along > math.hypot(dx, dy) / 2
        if enemy.men > 0 and in_front and along < length + IN_THE_WAY_M and aside < IN_THE_WAY_M:
            met.append((along, enemy))
    return min(met, key=lambda pair: pair[0])[1] if met else None


def is_retreat(situation: Situation, spot: tuple[float, float]) -> bool:
    """Going there takes him away from the enemy, with nobody in the way."""
    living = [e.position for e in situation.enemies if e.men > 0]
    gap = min((distance(situation.own.position, e) for e in living), default=0.0)
    gap_there = min((distance(spot, e) for e in living), default=0.0)
    return gap_there >= gap and in_the_way(situation, spot) is None


def ways_back(field: Battlefield, situation: Situation) -> list[str]:
    """Where he can really retreat to: named places nearest first, then friends."""
    own = situation.own.position
    places = sorted(field.places, key=lambda p: distance(own, (p.x, p.y)))
    spots = [(p.name, (p.x, p.y)) for p in places]
    spots += [(f.label, f.position) for f in situation.friends if f.men > 0]
    return [name for name, spot in spots if is_retreat(situation, spot)]


def sensible(
    decision: Decision,
    field: Battlefield,
    situation: Situation,
    ordered: str,
    spot: tuple[float, float] | None,
) -> Decision:
    """His decision, unless it would march his men into the enemy to get away.
    Attacking men who only run is chasing them, and chasing men who stand is attacking.
    Models are told which places lie past an enemy but don't always listen.
    `ordered` is the General's order: naming the place there makes an advance on
    it, or a step back that happens to be toward the enemy, his business. `spot`
    is where the decision leads."""
    enemy = next((e for e in situation.enemies if e.label == decision.place), None)
    if enemy is not None and decision.action == "attack" and enemy.men == 0:
        return replace(decision, action="pursue")
    if enemy is not None and decision.action == "pursue" and enemy.running == 0:
        return replace(decision, action="attack")
    if spot is None or is_at_enemy(decision.place) or decision.action not in ("move", "retreat"):
        return decision
    named = force_name(decision.place) in ordered.lower()
    blocker = in_the_way(situation, spot)
    if decision.action == "move":
        if named or blocker is None or field.place(decision.place) is None:
            return decision
        back = []
    else:
        if blocker is None and (named or is_retreat(situation, spot)):
            return decision
        back = ways_back(field, situation)
    place = decision.place.replace("_", " ")
    why = f"The enemy is between us and the {place}." if blocker else f"The {place} is no way out."
    if not back:
        return replace(HOLD_HERE, report=f"{why} We stand here.")
    instead = back[0].replace("_", " ")
    return Decision("retreat", back[0], f"{why} Falling back to the {instead}.")


def is_friend(place: str) -> bool:
    return place.endswith(("_wing", "_century"))


def force_name(label: str) -> str:
    """ "left_wing" -> "left", "second_century" -> "second"."""
    return label.removesuffix("_wing").removesuffix("_century")


def in_words(order: str) -> str:
    """For the player: "attack enemy_first" -> "attack enemy's first"."""
    order = re.sub(rf"enemy_({'|'.join(CENTURIES)})\b", r"enemy's \1", order)
    return order.replace("_", " ")


def is_at_enemy(place: str) -> bool:
    """An enemy, or the ground beside one: it moves when he does."""
    return "enemy_" in place


def wake_choices(situation: Situation) -> list[str]:
    """Only things that haven't happened yet, or he'd be woken at once."""
    friends = [f for f in situation.friends if f.men > 0 and not f.fighting]
    return [ARRIVED, *(f"{f.label}{FIGHTING}" for f in friends), *TIMERS, NOTHING]


def decision_schema(places: list[str], wakes: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "place": {"type": "string", "enum": places},
            "report": {"type": "string", "maxLength": MAX_REPORT_CHARS},
            "wake": {"type": "string", "enum": wakes},
            "memory": {"type": "string", "maxLength": MAX_MEMORY_CHARS},
        },
        "required": ["action", "place", "report", "wake", "memory"],
        "additionalProperties": False,
    }


def parse_decision(text: str, places: list[str]) -> Decision:
    """Raises ValueError on anything unusable. The schema should already make
    that impossible, but not every server enforces it."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"expected an object, got {text!r}")
    action, place = data.get("action"), data.get("place")
    if action not in ACTIONS or place not in places:
        raise ValueError(f"not a legal order: {action!r} {place!r}")
    if action == "attack" and place.startswith(BESIDE):
        action = "move"  # that's empty ground: he means to go there and then attack
    if action == "pursue":
        place = next((place.removeprefix(s) for s in BESIDE if place.startswith(s)), place)
        if not is_at_enemy(place):
            action = "hold" if place == HERE else "move"
    # Losing his alarm or his note isn't worth losing the order over.
    wake = data.get("wake")
    known = wake in (ARRIVED, *TIMERS) or str(wake).endswith(FIGHTING)
    return Decision(
        action,
        place,
        str(data.get("report", ""))[:MAX_REPORT_CHARS],
        wake if known else NOTHING,
        str(data.get("memory", ""))[:MAX_MEMORY_CHARS],
    )


def _words(value: float, *steps: tuple[float, str]) -> str:
    return next(word for limit, word in steps if value <= limit)


def _describe(force: Force, origin: Force, facing: float) -> str:
    metres = round(distance(origin.position, force.position) / 5) * 5
    where = direction(origin.position, force.position, facing)
    label = f"{force.label} ({force.commander})" if force.commander else force.label
    if force.men == 0 and force.running == 0:
        return f"- {label}: destroyed"
    if force.men == 0:
        return f"- {label}: beaten, {force.running} men running away, {metres} m {where}"
    if force.label == f"enemy_{force_name(origin.label)}":
        where += " (the enemy facing you)"
    now = f", now: {force.doing}" if force.doing else ""
    now += " (fighting)" if force.fighting else ""
    running = f" and {force.running} running away" if force.running else ""
    return f"- {label}: {force.men} men{running}, {metres} m {where}{now}"


def _system_prompt(officer: Officer, roster: tuple[Officer, ...]) -> str:
    # Constant for the whole battle and always first, so a server's prefix
    # cache only has to process the short situation below on each call.
    unit, wing = officer.unit, officer.wing
    units = "wings" if unit == "wing" else "centuries"
    colleagues = [o for o in roster if o.wing != wing]
    to_friends = "\n".join(
        f'- "go to {o.name}", "join the {o.wing}", "help {o.name}": move {o.label}'
        for o in colleagues
    )
    *most, last = [f'{o.name} ("{o.wing}", {o.label})' for o in colleagues]
    others = f"{', '.join(most)} and {last}"
    if unit == "wing":
        who = f"""You are {officer.name}, a Roman officer. You command the {wing} wing.
"{wing} flank", "{wing} wing", "{wing}" and "{officer.name}" mean YOU."""
        enemies = "enemy_left, enemy_centre or enemy_right"
    else:
        side = [o.name for o in roster if o.side == officer.side]
        who = f"""You are {officer.name}, a Roman centurion. You command the {wing} century.
"{wing} century" and "{officer.name}" mean YOU. "{officer.side}" means {" and ".join(side)}.
The cohort's six centuries start in one line, first to sixth from left to right. You are
not tied to your place in it: go where you do most good. But a gap in the line lets the
enemy at your neighbours' sides, and a century alone among enemies is soon surrounded."""
        enemies = "enemy_first to enemy_sixth, each one century"
    peers = "officers" if unit == "wing" else "centurions"
    return f"""{who}
Your fellow {peers} are {others}: orders addressed to them are not yours.
"everyone", "all" or an order naming nobody includes you.
Your character: {officer.personality}
Speak as a Roman of Caesar's day. Men fight with swords, shields and javelins: nobody
shoots, so never say "under fire".

Choose one action and one place, then report to the General in your own voice, in under 12 words.
The report must say what you are actually doing, matching your action.
Actions:
- move: march to a place to take, seize or defend it, and stay there
- hold: stay where you are (place: here)
- attack: charge an enemy force (place: {enemies})
- pursue: run down an enemy force's fleeing men (place: that enemy). It kills many who
  would come back, but tires and scatters yours and leaves your place empty
- retreat: pull back to a place without fighting. Only to one of your ways back
A place "past" an enemy can only be reached by fighting through him: never go there to
get away. With no way back, stand and fight: men who run are cut down.
You give one action at a time and are asked again later, so do bigger things in steps.
You are always asked again on a new order, enemy contact or heavy losses. Also choose:
- wake: the next thing you want to be asked again for. "arrived" when you get there,
  a friend starting to fight, a time, or "nothing". Use a time only if you will do
  something different then. If you have no next step, answer "nothing"
- memory: a short note to yourself saying what you are trying to do and what comes next.
  It is all you will remember
Striking an enemy's side takes two steps, and is far deadlier than his front, where
shields face you. First move to left_of_ or right_of_ that enemy with wake "arrived"
and note the attack to come. When you are there, attack him.
Two {units} attacking one enemy from the same side get in each other's way: if a friend
is already attacking him, go to his open side first, unless ordered otherwise.
Going to a fellow {peers[:-1]} is always a move to his {unit}, wherever he is now:
{to_friends}
Follow the General's order. Depart from it only if your situation makes it
clearly wrong, and say why.
If the order is not for you, keep doing what you were doing.
Reply only with JSON: {{"action": ..., "place": ..., "report": ..., "wake": ..., "memory": ...}}"""


def _situation_prompt(
    trigger: Trigger,
    order_text: str,
    current: Decision,
    field: Battlefield,
    situation: Situation,
    happened: str,
) -> str:
    own, facing = situation.own, situation.facing
    spirits = _words(own.morale, (0.35, "breaking"), (0.7, "shaken"), (1.0, "high"))
    energy = _words(own.fatigue, (0.35, "fresh"), (0.75, "tired"), (1.0, "exhausted"))
    lines = [f"Your men: {own.men} of {own.total} fit to fight, spirits {spirits}, {energy}."]
    lines.append(f"You are currently doing: {current.order}")
    if current.memory:
        lines.append(f'Your note to yourself: "{current.memory}"')
    lines.append("Places:")
    for place in field.places:
        metres = round(distance(own.position, (place.x, place.y)) / 5) * 5
        where = direction(own.position, (place.x, place.y), facing)
        blocker = in_the_way(situation, (place.x, place.y))
        past = f", past {blocker.label}" if blocker else ""
        lines.append(f"- {place.name}: {metres} m {where}{past}")
    back = ways_back(field, situation)
    lines.append(f"Your ways back: {', '.join(back) or 'none, the enemy is all round you'}")
    lines.append("Friends:")
    lines += [_describe(f, own, facing) for f in situation.friends]
    lines.append("Enemies:")
    lines += [_describe(e, own, facing) for e in situation.enemies]
    lines.append("")
    lines.append(f"{trigger.value}: {happened}." if happened else trigger.value)
    if order_text:
        label = "The order" if trigger is Trigger.ORDER else "Your last order from the General"
        lines.append(f'{label}: "{order_text}"')
    return "\n".join(lines)


def build_request(
    officer: Officer,
    roster: tuple[Officer, ...],
    trigger: Trigger,
    order_text: str,
    current: Decision,
    field: Battlefield,
    situation: Situation,
    happened: str = "",
    superior: str = "the General",
) -> DecisionRequest:
    """`superior` is who gives him his orders and hears his reports."""
    system = _system_prompt(officer, roster)
    now = _situation_prompt(trigger, order_text, current, field, situation, happened)
    if superior != "the General":
        system = system.replace("the General", superior).replace(
            "Your character:", f"{superior} commands your whole cohort.\nYour character:"
        )
        now = now.replace("from the General", f"from {superior}")
    return DecisionRequest(
        officer=officer,
        trigger=trigger,
        order_text=order_text,
        situation=situation,
        current=current,
        messages=(
            {"role": "system", "content": system},
            {"role": "user", "content": now},
        ),
        schema=decision_schema(allowed_places(field, situation), wake_choices(situation)),
    )
