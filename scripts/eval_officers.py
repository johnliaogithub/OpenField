"""Do officers understand orders? Asks a backend orders with known right
answers and reports accuracy and speed. Use it to compare models, prompts,
or a trained adapter against its base model.

    python scripts/eval_officers.py                 # server on :8080
    python scripts/eval_officers.py --cases ally    # "go and help Marcus"
    python scripts/eval_officers.py --provider groq --model openai/gpt-oss-20b
    python scripts/eval_officers.py --provider keyword

Hosted services limit requests per minute, so it pauses when told to.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from openfield.command.backends import ChatBackend
from openfield.command.battlefield import RIVER_FIELD
from openfield.command.officer import (
    ARRIVED,
    FIGHTING,
    HERE,
    HOLD_HERE,
    ROSTER,
    WINGS,
    Decision,
    Force,
    Situation,
    Trigger,
    build_request,
    parse_decision,
    ways_back,
)
from openfield.command.providers import HOSTED, SetupError, add_arguments, connect

STAY = ("hold", "here")
CENTRE_FIGHTS = f"centre_wing{FIGHTING}"
TO_LEFT, TO_CENTRE, TO_RIGHT = (("move", f"{w}_wing") for w in WINGS)
# (order, wing asked, acceptable answers)
CASES = [
    ("Advance the left flank to hold the riverbank", "left", {("move", "riverbank")}),
    ("Advance the left flank to hold the riverbank", "right", {STAY}),
    ("Marcus, take your men to the river", "left", {("move", "riverbank")}),
    ("Everyone hold your ground", "centre", {STAY}),
    ("Right wing, seize the farm", "right", {("move", "farm")}),
    ("Titus, get up on that hill and stay there", "centre", {("move", "hill")}),
    ("Left hold, right attack the enemy in front of you", "left", {STAY}),
    ("Left hold, right attack the enemy in front of you", "right", {("attack", "enemy_right")}),
    ("All units charge the enemy centre!", "centre", {("attack", "enemy_centre")}),
    ("All units charge the enemy centre!", "left", {("attack", "enemy_centre")}),
    ("Fall back to camp, all of you", "right", {("retreat", "camp"), ("move", "camp")}),
    (
        "Gaius, swing round and hit their centre from the side",
        "right",
        {("attack", "enemy_centre")},
    ),
    ("Centre, go and support Marcus on the left", "centre", {("move", "left_wing")}),
    ("Titus, stay put until I say otherwise", "centre", {STAY}),
    ("Left and right wings, forward to the hill", "left", {("move", "hill")}),
    ("Left and right wings, forward to the hill", "centre", {STAY}),
    (
        "Do not attack. Right flank, take position at the farm.",
        "right",
        {("move", "farm")},
    ),
    ("Pull the left back to the hill", "left", {("retreat", "hill"), ("move", "hill")}),
    ("Gaius, destroy the enemy facing you", "right", {("attack", "enemy_right")}),
    ("Whole army, march to the riverbank", "right", {("move", "riverbank")}),
]

# Going to an ally. The prompt was tuned on the first eight only.
ALLY_CASES = [
    ("Gaius, move to Titus", "right", {TO_CENTRE}),
    ("Gaius, go to the centre", "right", {TO_CENTRE}),
    ("Right wing, join the left wing", "right", {TO_LEFT}),
    ("Gaius, move to Marcus's position", "right", {TO_LEFT}),
    ("Marcus, regroup with Titus", "left", {TO_CENTRE}),
    ("Left flank, move next to the centre", "left", {TO_CENTRE}),
    ("Titus, go help Gaius", "centre", {TO_RIGHT}),
    ("Everyone, gather at Marcus", "right", {TO_LEFT}),
    ("Marcus, back up Gaius", "left", {TO_RIGHT}),
    ("Titus, form up beside the right flank", "centre", {TO_RIGHT}),
    ("Left wing, close the gap with the centre", "left", {TO_CENTRE}),
    ("Gaius, bring your men over to Marcus now", "right", {TO_LEFT}),
    ("Marcus is in trouble, Titus, get over there", "centre", {TO_LEFT}),
    ("Right, stay close to the centre", "right", {TO_CENTRE}),
    ("Marcus, reinforce the right", "left", {TO_RIGHT}),
    ("Centre, link up with the left", "centre", {TO_LEFT}),
]


# Striking a side takes two steps: go beside the enemy, then attack. Titus is
# already fighting enemy_centre head on, so whoever joins him should go round.
BESIDE_CENTRE_LEFT = ("move", "left_of_enemy_centre")
BESIDE_CENTRE_RIGHT = ("move", "right_of_enemy_centre")
FLANK_CASES = [
    ("Gaius, hit their centre from the right", "right", {BESIDE_CENTRE_RIGHT}),
    ("Marcus, go round and strike the enemy centre's left side", "left", {BESIDE_CENTRE_LEFT}),
    ("Gaius, attack the enemy centre", "right", {BESIDE_CENTRE_RIGHT}),
    ("Left wing, help Titus kill the enemy centre", "left", {BESIDE_CENTRE_LEFT}),
    ("Marcus, charge the enemy facing you head on", "left", {("attack", "enemy_left")}),
    (
        "Right wing, flank the enemy opposite you from the right",
        "right",
        {("move", "right_of_enemy_right")},
    ),
    ("Gaius, straight at the enemy right, no tricks", "right", {("attack", "enemy_right")}),
    (
        "Marcus, circle round their left wing and take them in the side",
        "left",
        {("move", "left_of_enemy_left")},
    ),
]


@dataclass(frozen=True)
class Later:
    """An officer woken in the middle of something, with his note to himself."""

    trigger: Trigger
    happened: str
    doing: Decision


def _going(place: str, memory: str, wake: str = ARRIVED) -> Decision:
    return Decision("hold" if place == HERE else "move", place, "", wake, memory)


THERE = "you have arrived at {}"
LATER_CASES = [
    (
        "Gaius, hit their centre from the right",
        "right",
        {("attack", "enemy_centre")},
        Later(
            Trigger.AWAITED,
            THERE.format("right_of_enemy_centre"),
            _going("right_of_enemy_centre", "Going round to strike the enemy centre's side."),
        ),
    ),
    (
        "Marcus, wait for Titus to engage, then hit the enemy left",
        "left",
        {("attack", "enemy_left"), ("move", "left_of_enemy_left")},
        Later(
            Trigger.AWAITED,
            "Titus is now fighting",
            _going(HERE, "Waiting for Titus to engage, then attack enemy_left.", CENTRE_FIGHTS),
        ),
    ),
    (
        "Marcus, take the riverbank and hold it",
        "left",
        {("hold", "riverbank"), ("move", "riverbank"), STAY},
        Later(Trigger.AWAITED, THERE.format("riverbank"), _going("riverbank", "Hold the river.")),
    ),
    (
        "Gaius, hit their centre from the right",
        "right",
        {("move", "right_of_enemy_centre")},
        Later(
            Trigger.CONTACT,
            "",
            _going("right_of_enemy_centre", "Going round first, then attack enemy_centre."),
        ),
    ),
]
# Pulling back: (what it tests, order, (his x, y), enemy_centre's x, y, where he may go).
# "Fall back" must take him somewhere he can get to; deciding for himself, he may
# also stand or fight, but not walk through the enemy. The hill is at (105, 0),
# the camp at (-40, 0).
RETREAT_CASES = [
    ("hill past the enemy", "Fall back!", Trigger.ORDER, (60, 0), (82, 0)),
    ("hill past the enemy", "Hold your ground", Trigger.LOSSES, (60, 0), (82, 0)),
    ("hill past the enemy", "Titus, hold that ground", Trigger.LOSSES, (70, 20), (90, 8)),
    ("hill past the enemy", "Titus, pull back", Trigger.ORDER, (75, -20), (92, -8)),
    ("hill behind him", "Fall back!", Trigger.ORDER, (150, 0), (172, 0)),
    ("hill behind him", "Fall back to the hill", Trigger.ORDER, (150, 10), (172, 0)),
    ("enemy between him and camp", "Fall back!", Trigger.ORDER, (40, 0), (18, 0)),
    ("enemy between him and camp", "Hold your ground", Trigger.LOSSES, (40, 0), (18, 0)),
]
# Orders that need the right alarm, not only the right action.
WAKES = {
    "Gaius, hit their centre from the right": ARRIVED,
    "Marcus, wait until Titus is fighting, then attack the enemy left": CENTRE_FIGHTS,
    "Gaius, hold for half a minute, then charge the enemy in front of you": "after_30_seconds",
}
WAKE_CASES = [
    ("Gaius, hit their centre from the right", "right", {BESIDE_CENTRE_RIGHT}),
    ("Marcus, wait until Titus is fighting, then attack the enemy left", "left", {STAY}),
    ("Gaius, hold for half a minute, then charge the enemy in front of you", "right", {STAY}),
]


def situation_for(wing: str, centre_doing: str = "", fighting: bool = False) -> Situation:
    ys = {"left": 50.0, "centre": 0.0, "right": -50.0}
    names = {o.wing: o.name for o in ROSTER}
    ours = {w: Force(f"{w}_wing", 0.0, ys[w], 160, 160, 1.0, 0.1, names[w]) for w in WINGS}
    ours["centre"] = replace(ours["centre"], doing=centre_doing, fighting=fighting)
    enemies = tuple(Force(f"enemy_{w}", 220.0, ys[w], 160, 160, 1.0, 0.1) for w in WINGS)
    friends = tuple(ours[w] for w in WINGS if w != wing)
    return Situation(0.0, ours[wing], friends, enemies)


def retreat_situation(me: tuple[float, float], enemy: tuple[float, float]) -> Situation:
    normal = situation_for("centre", "hold here", True)
    left, centre, right = normal.enemies
    return replace(
        normal,
        own=replace(normal.own, x=me[0], y=me[1], men=70, morale=0.4, fatigue=0.7),
        enemies=(left, replace(centre, x=enemy[0], y=enemy[1]), right),
    )


def check_retreats(backend) -> None:
    titus = next(o for o in ROSTER if o.wing == "centre")
    correct = 0
    for about, order, trigger, me, enemy in RETREAT_CASES:
        now = retreat_situation(me, enemy)
        request = build_request(titus, ROSTER, trigger, order, HOLD_HERE, RIVER_FIELD, now)
        try:
            places = request.schema["properties"]["place"]["enum"]
            answer = parse_decision(backend.submit(request).result().text, places)
        except (OSError, ValueError) as error:
            print(f"BAD   {about}, {order!r}: {error}")
            continue
        gets_away = answer.action in ("move", "retreat") and answer.place in ways_back(
            RIVER_FIELD, now
        )
        stands = answer.action == "attack" or answer.order == HOLD_HERE.order
        ok = gets_away or (stands and trigger is Trigger.LOSSES)
        correct += ok
        print(f"{'ok   ' if ok else 'WRONG'} {about}, {order!r} -> {answer.order}: {answer.report}")
    print(f"\n{correct}/{len(RETREAT_CASES)} correct ({backend.model})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument(
        "--cases",
        choices=("basic", "ally", "flank", "later", "wake", "retreat"),
        default="basic",
    )
    args = parser.parse_args()
    cases = {
        "retreat": [],
        "basic": CASES,
        "ally": ALLY_CASES,
        "flank": FLANK_CASES,
        "later": LATER_CASES,
        "wake": WAKE_CASES,
    }[args.cases]
    centre_doing = "attack enemy_centre" if args.cases in ("flank", "later") else ""
    try:
        # Always one named model: a score shared between stand-ins means nothing.
        hosted = HOSTED.get(args.provider)
        args.model = args.model or (hosted.model if hosted else None)
        backend = connect(args.provider, args.model, args.url, temperature=0.0, patience_s=70.0)
    except SetupError as problem:
        sys.exit(str(problem))

    if args.cases == "retreat":
        return check_retreats(backend)

    officers = {o.wing: o for o in ROSTER}

    def ask(case):
        order, wing, _accepted, *later = case
        now = later[0] if later else Later(Trigger.ORDER, "", HOLD_HERE)
        request = build_request(
            officers[wing],
            ROSTER,
            now.trigger,
            order,
            now.doing,
            RIVER_FIELD,
            situation_for(wing, centre_doing, bool(centre_doing)),
            now.happened,
        )
        try:
            return request, backend.submit(request).result().text
        except (OSError, ValueError) as error:
            return request, f"no answer: {error}"

    # Three at once, because that's the load an order to the whole army makes.
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(ask, cases))

    correct = 0
    for (order, wing, accepted, *_later), (request, raw) in zip(cases, answers, strict=True):
        try:
            decision = parse_decision(raw, request.schema["properties"]["place"]["enum"])
        except ValueError as error:
            print(f"BAD   {wing:<7}{order!r}: {error} {raw[:120]!r}")
            continue
        # Holding a named place and moving to it are one order, see staff.py.
        same_as_move = decision.action == "hold" and decision.place != HERE
        action = "move" if same_as_move else decision.action
        ok = (action, decision.place) in accepted
        if args.cases == "wake":
            ok = ok and decision.wake == WAKES[order]
        correct += ok
        print(
            f"{'ok   ' if ok else 'WRONG'} {wing:<7}{order!r}\n"
            f"        -> {decision.order} [wake: {decision.wake}] {decision.report}\n"
            f"           note: {decision.memory}"
        )
    print(f"\n{correct}/{len(cases)} correct ({backend.model})")
    if isinstance(backend, ChatBackend) and backend.answer_seconds:
        seconds = sorted(backend.answer_seconds)
        median, slowest = seconds[len(seconds) // 2], seconds[-1]
        print(f"answer time: median {median:.1f}s, slowest {slowest:.1f}s")


if __name__ == "__main__":
    main()
