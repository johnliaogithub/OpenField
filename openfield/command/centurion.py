"""What one centurion is told and may answer.

Unlike an officer with a wing (officer.py) he sees only what is near him, and he can
march to any spot: so many metres in some direction from himself, a friend, an enemy or
a place. Code works out who is fighting whom and which of an enemy's sides are open;
the model decides what to do about it.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace

from openfield.command.battlefield import (
    DIRECTIONS,
    Battlefield,
    direction,
    distance,
    offset_name,
    split_offset,
)
from openfield.command.officer import (
    ACTIONS,
    ARRIVED,
    BESIDE,
    FIGHTING,
    HERE,
    MAX_MEMORY_CHARS,
    MAX_REPORT_CHARS,
    NOTHING,
    TIMERS,
    Decision,
    DecisionRequest,
    Force,
    Officer,
    Situation,
    Trigger,
    _words,
    wake_choices,
    ways_back,
)

VIEW_M = 100.0  # he notices centuries this near, and whoever his order names
FARTHEST_M = 150  # one march; he can always go on from there
NO_DIRECTION = "none"
NEAREST = "nearest_enemy"
SIDES = ("ahead", "left", "behind", "right")
CROWDS_M = 32.0  # a century this near an enemy takes up the side it stands on
OUT_M = 25  # beside an enemy, out of reach of his men


def narrowed(situation: Situation, *names: str) -> Situation:
    """Only what he can take in: whoever is near, and whoever is named in `names`."""
    text = " ".join(names).lower()

    def named(force: Force) -> bool:
        words = [force.label, force.commander.lower()]
        return any(word and re.search(rf"\b{word}\b", text) for word in words)

    def near(force: Force) -> bool:
        return distance(situation.own.position, force.position) <= VIEW_M

    friends = tuple(f for f in situation.friends if f.men > 0 and (near(f) or named(f)))
    there = [e for e in situation.enemies if e.men > 0 or e.running > 0]
    there.sort(key=lambda e: distance(situation.own.position, e.position))
    enemies = tuple(e for i, e in enumerate(there) if i == 0 or near(e) or named(e))
    return replace(situation, friends=friends, enemies=enemies)


def part_facing(enemy: Force, spot: tuple[float, float]) -> str:
    """What of this enemy a man coming from `spot` would strike."""
    way = math.atan2(spot[1] - enemy.y, spot[0] - enemy.x)
    turned = math.degrees(abs(math.remainder(way - enemy.facing, math.tau)))
    return "his front" if turned <= 45 else "his flank" if turned <= 135 else "his back"


def open_sides(enemy: Force, others: list[Force], facing: float) -> list[tuple[str, str]]:
    """(side, what of his it is) for each side nobody stands on: ("left", "his flank").
    Sides are named as everywhere, for an army facing `facing`."""
    found = []
    for side in SIDES:
        way = facing + math.radians(DIRECTIONS[side])

        def stands_there(other: Force, way: float = way) -> bool:
            dx, dy = other.x - enemy.x, other.y - enemy.y
            off = abs(math.remainder(math.atan2(dy, dx) - way, math.tau))
            return other.men > 0 and math.hypot(dx, dy) < CROWDS_M and off <= math.pi / 4

        if any(stands_there(o) for o in others if o.label != enemy.label):
            continue
        spot = enemy.x + math.cos(way), enemy.y + math.sin(way)
        found.append((side, part_facing(enemy, spot)))
    return found


def schema(field: Battlefield, situation: Situation) -> dict:
    enemies = [e.label for e in situation.enemies]
    places = [HERE, *(p.name for p in field.places), *(f.label for f in situation.friends)]
    text = {"type": "string"}
    properties = {
        "action": {**text, "enum": list(ACTIONS)},
        "place": {**text, "enum": [*places, *enemies]},
        "direction": {**text, "enum": [NO_DIRECTION, *DIRECTIONS]},
        "distance": {"type": "integer"},
        "face": {**text, "enum": [NEAREST, *enemies, *DIRECTIONS]},
        "obeys": {"type": "boolean"},
        "news": {**text, "maxLength": MAX_REPORT_CHARS},
        "wake": {**text, "enum": wake_choices(situation)},
        "memory": {**text, "maxLength": MAX_MEMORY_CHARS},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def parse(text: str, places: list[str]) -> Decision:
    """Raises ValueError on anything unusable, like officer.parse_decision."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"expected an object, got {text!r}")
    action, place = data.get("action"), data.get("place")
    beside = next((side for side in BESIDE if str(place).startswith(side)), "")
    if action not in ACTIONS or str(place).removeprefix(beside) not in places:
        raise ValueError(f"not a legal order: {action!r} {place!r}")
    way, metres = data.get("direction"), data.get("distance")
    metres = min(metres, FARTHEST_M) if isinstance(metres, int) else 0
    if action == "hold":
        place = HERE
    elif action in ("attack", "pursue"):
        if not place.startswith("enemy_"):
            action = "move"
    elif way in DIRECTIONS and metres > 0:
        place = offset_name(metres, way, place)
    if action != "hold" and place == HERE:
        action = "hold"
    wake = data.get("wake")
    known = wake in (ARRIVED, *TIMERS) or str(wake).endswith(FIGHTING)
    face = str(data.get("face", ""))
    return Decision(
        action,
        place,
        str(data.get("news") or "").strip()[:MAX_REPORT_CHARS],
        wake if known else NOTHING,
        str(data.get("memory") or "")[:MAX_MEMORY_CHARS],
        data.get("obeys") is not False,
        face if face in DIRECTIONS or face in places else "",
    )


def system_prompt(officer: Officer, roster: tuple[Officer, ...]) -> str:
    """Constant for the whole battle, so a server can keep it between questions."""
    others = ", ".join(f"{o.name} ({o.label})" for o in roster if o.wing != officer.wing)
    side = " and ".join(o.name for o in roster if o.side == officer.side)
    wing = officer.wing
    return f"""You are {officer.name}, a Roman centurion. You command the {wing} century.
"{wing} century" and "{officer.name}" mean YOU. "{officer.side}" means {side}.
The other centurions are {others}.
"everyone", "all" or an order naming nobody includes you.
Your character: {officer.personality}
Speak as a Roman of Caesar's day. Men fight with swords, shields and javelins: nobody
shoots, so never say "under fire".

Directions mean the same for everyone, whichever way you face: "ahead" is from our camp
toward the enemy's, "left" and "right" are as seen looking ahead.

Choose one action:
- move: march to a spot and stand there. Give the spot as place, direction, distance:
  here, left, 30: 30 m to the left of where you are now
  enemy_second, left, {OUT_M}: {OUT_M} m out from enemy_second's left, ready to strike him there
  third_century, right, 17: in line with the third century, on its right, no gap between you
  hill, none, 0: the hill itself
- hold: stay where you are (place: here)
- attack: charge an enemy century (place: that enemy). You strike the side you come from
- pursue: run down an enemy's fleeing men. It kills many who would come back, but tires
  and scatters yours
- retreat: pull back to a spot without fighting, by one of your ways back. With no way
  back, stand and fight: men who run are cut down
direction is "none" and distance 0 unless you move or retreat to a spot beside something.
face: the way your men look when they stand there. Usually nearest_enemy.

How fights are won:
- Shields only cover a man's front. Two centuries on one enemy, one at his front and one
  at his flank or back, win in a third of the time and with a quarter of the dead.
- Helping a friend means striking the enemy he fights. Standing beside or behind a friend
  who is fighting does nothing for him. See whom he fights and which of that enemy's
  sides is open. Move {OUT_M} m out on that side with wake "arrived", then attack.
- Attack at once if from where you are you would strike his flank or back. If you are on
  your way round and would still strike his front, keep going: give the same move again.
  Coming close to him on the way is no reason to stop.
- Men in a fight can't march off. Win it first, or retreat if you must.
- A gap in the line lets the enemy at your neighbours' flanks.

You are asked again on a new order, enemy contact or heavy losses. Also choose:
- wake: the next thing to be asked again for: "arrived" when you get there, a friend
  starting to fight, a time, or "nothing". Do bigger things in steps. While you hold,
  answer "nothing": you will be told if something happens
- memory: a short note to yourself saying what you are trying to do and what comes next.
  It is all you will remember
And answer the General:
- obeys: true if you are doing what you were last ordered, false if you are not
- news: "" nearly always. He sees the field and knows your losses, your fights and who is
  broken, so never report those, or that you obey. Speak only to say why you do not obey,
  or to ask for something you need. Under 15 words
If you are caught in a fight on your way somewhere, judge it by the numbers: beat a weak
enemy and go on, or stay and fight, then obeys is false and news says what holds you.
Follow the General's order. Depart from it only if your situation makes it clearly wrong.
Reply only with JSON: {{"action": ..., "place": ..., "direction": ..., "distance": ...,
"face": ..., "obeys": ..., "news": ..., "wake": ..., "memory": ...}}"""


def situation_prompt(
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
    fights = f", fighting {' and '.join(own.foes)}" if own.foes else ""
    lines = [f"Your men: {own.men} of {own.total}, spirits {spirits}, {energy}{fights}."]
    lines.append(f"You are doing: {spelled(current.order)}")
    if own.foes and current.action == "move":
        lines.append(
            f"But {' and '.join(own.foes)} holds you in a fight: you are not getting there."
        )
    if current.memory:
        lines.append(f'Your note to yourself: "{current.memory}"')

    def where(force: Force) -> str:
        metres = round(distance(own.position, force.position) / 5) * 5
        return f"{metres} m {direction(own.position, force.position, facing)}"

    everyone = [*situation.friends, *situation.enemies]
    lines.append("Enemies near you:")
    for enemy in situation.enemies:
        if enemy.men == 0:
            lines.append(f"- {enemy.label}: beaten, {enemy.running} men running, {where(enemy)}")
            continue
        part = part_facing(enemy, own.position)
        words = [f"{enemy.men} men", where(enemy), f"from here you would strike {part}"]
        if enemy.running:
            words.append(f"{enemy.running} more running away")
        if enemy.foes:
            foes = ["you" if name == own.commander else name for name in enemy.foes]
            words.append(f"fighting {' and '.join(foes)}")
        sides = [f"{side} ({part})" for side, part in open_sides(enemy, everyone, facing)]
        words.append(f"open sides: {', '.join(sides) or 'none'}")
        lines.append(f"- {enemy.label}: {', '.join(words)}")
    lines.append("Friends near you:")
    for friend in situation.friends:
        doing = f"fighting {' and '.join(friend.foes)}" if friend.foes else spelled(friend.doing)
        lines.append(f"- {friend.label} ({friend.commander}): {where(friend)}, {doing}")
    if not situation.friends:
        lines.append("- nobody")
    spots = []
    for place in field.places:
        metres = round(distance(own.position, (place.x, place.y)) / 5) * 5
        way = direction(own.position, (place.x, place.y), facing)
        spots.append(f"{place.name} {metres} m {way}")
    lines.append(f"Places: {'; '.join(spots)}")
    back = ways_back(field, situation)
    lines.append(f"Your ways back: {', '.join(back) or 'none, the enemy is all round you'}")
    lines.append("")
    lines.append(f"{trigger.value}: {happened}." if happened else trigger.value)
    if order_text:
        label = "The order" if trigger is Trigger.ORDER else "Your last order from the General"
        lines.append(f'{label}: "{order_text}"')
    return "\n".join(lines)


def spelled(order: str) -> str:
    """For a prompt, where labels have to stay as answers use them: "move
    25_m_left_of_enemy_second" -> "move 25 m left of enemy_second"."""
    order = re.sub(r"_of_\([^)]*\)", "", order)
    return re.sub(
        r"(\d+)_m_(\w+?)(_of_|$)",
        lambda m: f"{m[1]} m {m[2].replace('_', ' ')}{m[3].replace('_', ' ')}",
        order,
    )


def anchor(place: str) -> str:
    """Who or what a spot is measured from: itself, if it isn't an offset."""
    offset = split_offset(place)
    return offset[2] if offset else place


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
    """`superior` gives him his orders and hears his replies."""
    seen = narrowed(situation, order_text, anchor(current.place))
    system = system_prompt(officer, roster)
    now = situation_prompt(trigger, order_text, current, field, seen, happened)
    if superior != "the General":
        system = system.replace(
            "Your character:", f"{superior} commands your whole cohort.\nYour character:"
        )
        system = system.replace("the General", superior)
        now = now.replace("from the General", f"from {superior}")
    return DecisionRequest(
        officer=officer,
        trigger=trigger,
        order_text=order_text,
        situation=seen,
        current=current,
        messages=({"role": "system", "content": system}, {"role": "user", "content": now}),
        schema=schema(field, seen),
    )
