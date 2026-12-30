"""Who the officers are, what they're told, and what they're allowed to answer.

Everything here is a pure function of plain data, so the same prompts are
built in the live game, in evaluation, and in headless training rollouts.
"""

from __future__ import annotations

import enum
import json
from dataclasses import dataclass

from openfield.command.battlefield import Battlefield, direction, distance

WINGS = ("left", "centre", "right")
ACTIONS = ("move", "hold", "attack", "retreat")
HERE = "here"
MAX_REPORT_CHARS = 100


@dataclass(frozen=True)
class Officer:
    name: str
    wing: str
    personality: str
    # Model name sent with each request. With a multi-LoRA server this is
    # what selects this officer's trained adapter; "" uses the default model.
    model: str = ""


ROSTER = (
    Officer(
        "Marcus",
        "left",
        "Cautious and protective. You hate wasting men, prefer good ground, and speak up "
        "when an order looks costly.",
    ),
    Officer(
        "Titus",
        "centre",
        "Steady and dutiful. You do exactly what you are told and report plainly.",
    ),
    Officer(
        "Gaius",
        "right",
        "Bold and hungry for glory. You would rather attack than wait, and you boast.",
    ),
)


class Trigger(enum.Enum):
    ORDER = "A rider has just brought you a new order from the General."
    CONTACT = "The enemy is now close to your men."
    LOSSES = "You are taking heavy losses."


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
    messages: tuple[dict[str, str], ...]
    schema: dict


def allowed_places(field: Battlefield, situation: Situation) -> list[str]:
    return [
        HERE,
        *(p.name for p in field.places),
        *(f.label for f in situation.friends),
        *(e.label for e in situation.enemies if e.men > 0),
    ]


def decision_schema(places: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "place": {"type": "string", "enum": places},
            "report": {"type": "string", "maxLength": MAX_REPORT_CHARS},
        },
        "required": ["action", "place", "report"],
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
    return Decision(action, place, str(data.get("report", ""))[:MAX_REPORT_CHARS])


def _words(value: float, *steps: tuple[float, str]) -> str:
    return next(word for limit, word in steps if value <= limit)


def _describe(force: Force, origin: Force, facing: float) -> str:
    metres = round(distance(origin.position, force.position) / 5) * 5
    where = direction(origin.position, force.position, facing)
    if force.men == 0:
        return f"- {force.label}: destroyed"
    if force.label == f"enemy_{origin.label.removesuffix('_wing')}":
        where += " (the enemy facing you)"
    return f"- {force.label}: {force.men} men, {metres} m {where}"


def _system_prompt(officer: Officer, roster: tuple[Officer, ...]) -> str:
    # Constant for the whole battle and always first, so a server's prefix
    # cache only has to process the short situation below on each call.
    others = " and ".join(
        f'{o.name} ("{o.wing}", {o.wing}_wing)' for o in roster if o.wing != officer.wing
    )
    return f"""You are {officer.name}, a Roman officer. You command the {officer.wing} wing.
"{officer.wing} flank", "{officer.wing} wing", "{officer.wing}" and "{officer.name}" mean YOU.
Your fellow officers are {others}: orders addressed to them are not yours.
"everyone", "all" or an order naming nobody includes you.
Your character: {officer.personality}

Choose one action and one place, then report to the General in your own voice, in under 12 words.
The report must say what you are actually doing, matching your action.
Actions:
- move: march to a place to take, seize or defend it, and stay there
  (to support a friend, use their wing as the place)
- hold: stay where you are (place: here)
- attack: charge an enemy force (place: enemy_left, enemy_centre or enemy_right)
- retreat: pull back to a place without fighting
Follow the General's order. Depart from it only if your situation makes it
clearly wrong, and say why.
If the order is not for you, keep doing what you were doing.
Reply only with JSON: {{"action": ..., "place": ..., "report": ...}}"""


def _situation_prompt(
    trigger: Trigger,
    order_text: str,
    current: Decision,
    field: Battlefield,
    situation: Situation,
) -> str:
    own, facing = situation.own, situation.facing
    spirits = _words(own.morale, (0.35, "breaking"), (0.7, "shaken"), (1.0, "high"))
    energy = _words(own.fatigue, (0.35, "fresh"), (0.75, "tired"), (1.0, "exhausted"))
    lines = [f"Your men: {own.men} of {own.total} fit to fight, spirits {spirits}, {energy}."]
    lines.append(f"You are currently doing: {current.action} {current.place}")
    lines.append("Places:")
    for place in field.places:
        metres = round(distance(own.position, (place.x, place.y)) / 5) * 5
        where = direction(own.position, (place.x, place.y), facing)
        lines.append(f"- {place.name}: {metres} m {where}")
    lines.append("Friends:")
    lines += [_describe(f, own, facing) for f in situation.friends]
    lines.append("Enemies:")
    lines += [_describe(e, own, facing) for e in situation.enemies]
    lines.append("")
    lines.append(trigger.value)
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
) -> DecisionRequest:
    return DecisionRequest(
        officer=officer,
        trigger=trigger,
        order_text=order_text,
        situation=situation,
        messages=(
            {"role": "system", "content": _system_prompt(officer, roster)},
            {
                "role": "user",
                "content": _situation_prompt(trigger, order_text, current, field, situation),
            },
        ),
        schema=decision_schema(allowed_places(field, situation)),
    )
