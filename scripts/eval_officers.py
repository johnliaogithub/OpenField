"""Do officers understand orders? Asks a backend 20 orders with known right
answers and reports accuracy and speed. Use it to compare models, prompts,
or a trained adapter against its base model.

    python scripts/eval_officers.py                 # server on :8080
    python scripts/eval_officers.py --backend keyword
"""

from __future__ import annotations

import argparse
import time
from concurrent.futures import ThreadPoolExecutor

from openfield.command.backends import ChatBackend, KeywordBackend
from openfield.command.battlefield import RIVER_FIELD
from openfield.command.officer import (
    HERE,
    HOLD_HERE,
    ROSTER,
    WINGS,
    Force,
    Situation,
    Trigger,
    build_request,
    parse_decision,
)

STAY = ("hold", "here")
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


def situation_for(wing: str) -> Situation:
    ys = {"left": 50.0, "centre": 0.0, "right": -50.0}
    ours = {w: Force(f"{w}_wing", 0.0, ys[w], 160, 160, 1.0, 0.1) for w in WINGS}
    enemies = tuple(Force(f"enemy_{w}", 220.0, ys[w], 160, 160, 1.0, 0.1) for w in WINGS)
    friends = tuple(ours[w] for w in WINGS if w != wing)
    return Situation(0.0, ours[wing], friends, enemies)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("chat", "keyword"), default="chat")
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1")
    args = parser.parse_args()
    chat = args.backend == "chat"
    backend = ChatBackend(args.url, temperature=0.0) if chat else KeywordBackend()

    officers = {o.wing: o for o in ROSTER}

    def ask(case):
        order, wing, _accepted = case
        request = build_request(
            officers[wing],
            ROSTER,
            Trigger.ORDER,
            order,
            HOLD_HERE,
            RIVER_FIELD,
            situation_for(wing),
        )
        started = time.perf_counter()
        return request, backend.submit(request).result(), time.perf_counter() - started

    # Three at once, because that's the load an order to the whole army makes.
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(ask, CASES))

    correct, seconds = 0, []
    for (order, wing, accepted), (request, raw, elapsed) in zip(CASES, answers, strict=True):
        seconds.append(elapsed)
        try:
            decision = parse_decision(raw, request.schema["properties"]["place"]["enum"])
        except ValueError as error:
            print(f"BAD   {wing:<7}{order!r}: {error}")
            continue
        # Holding a named place and moving to it are one order, see staff.py.
        same_as_move = decision.action == "hold" and decision.place != HERE
        action = "move" if same_as_move else decision.action
        ok = (action, decision.place) in accepted
        correct += ok
        print(
            f"{'ok   ' if ok else 'WRONG'} {wing:<7}{order!r}\n"
            f"        -> {decision.action} {decision.place}: {decision.report}"
        )
    seconds.sort()
    print(f"\n{correct}/{len(CASES)} correct")
    print(f"answer time: median {seconds[len(seconds) // 2]:.1f}s, slowest {seconds[-1]:.1f}s")


if __name__ == "__main__":
    main()
