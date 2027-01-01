"""Command a battle by typing orders to three officers.

scripts/serve_officers.sh                     # in one terminal
python scripts/play.py                        # in another

python scripts/play.py --provider groq        # hosted, needs GROQ_API_KEY
python scripts/play.py --provider openrouter  # hosted, needs OPENROUTER_API_KEY
python scripts/play.py --no-model             # simple keyword officers, no server

Add --view 3d for the 3D battlefield (needs Godot, see docs/command.md).
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime
from pathlib import Path

from openfield.command.enemy import PLANS, EnemySetup
from openfield.command.officer import CENTURIONS, COMMANDER, ROSTER
from openfield.command.providers import SetupError, add_arguments, connect
from openfield.game import GameSession

BATTLES = Path(__file__).resolve().parents[1] / "battles"  # git-ignored


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_arguments(parser)
    parser.add_argument(
        "--no-model", action="store_const", const="keyword", dest="provider", help="no model at all"
    )
    parser.add_argument("--seed", type=int, help="replay the same battle")
    parser.add_argument(
        "--enemy-plan", choices=tuple(PLANS), help="choose his plan instead of being surprised"
    )
    parser.add_argument(
        "--speed", type=float, help="sim seconds per real second (4, or 2 in first person)"
    )
    parser.add_argument("--enemy", default="roman_legion", help="a config/factions/*.yaml name")
    parser.add_argument(
        "--record", type=Path, help="save the battle to this .jsonl file instead of battles/"
    )
    parser.add_argument("--view", choices=("2d", "3d"), default="2d", help="flat map or 3D")
    parser.add_argument(
        "--quality", choices=("low", "medium", "high"), default="low", help="3D only"
    )
    parser.add_argument("--soldiers", type=int, default=80, help="men per Century (6 per side)")
    parser.add_argument(
        "--first-person", action="store_true", help="ride the field yourself, in the mist (3D only)"
    )
    parser.add_argument(
        "--centurions", action="store_true", help="six AI centurions, no officers (3D only)"
    )
    parser.add_argument(
        "--chain",
        action="store_true",
        help="you command Titus, and he commands six AI centurions (3D only)",
    )
    args = parser.parse_args()
    if args.chain and args.view != "3d":
        parser.error("--chain needs --view 3d")
    if args.centurions and args.view != "3d":
        parser.error("--centurions needs --view 3d")
    if args.first_person and args.view != "3d":
        parser.error("--first-person needs --view 3d")
    speed = args.speed or (2.0 if args.first_person else 4.0)

    try:
        backend = connect(args.provider, args.model, args.url)
    except SetupError as problem:
        sys.exit(str(problem))
    seed = args.seed if args.seed is not None else random.randrange(1_000_000)
    record = args.record or BATTLES / f"{datetime.now():%Y-%m-%d_%H%M%S}_seed{seed}.jsonl"
    record.parent.mkdir(parents=True, exist_ok=True)
    session = GameSession(
        backend,
        seed=seed,
        enemy=EnemySetup.pick(seed, args.enemy_plan),
        enemy_faction=args.enemy,
        soldiers_per_century=args.soldiers,
        record_to=record,
        planning=args.first_person,
        officers=CENTURIONS if args.centurions or args.chain else ROSTER,
        commander=COMMANDER if args.chain else None,
    )
    if args.view == "3d":
        from openfield.rendering import live_server

        try:
            live_server.play(session, speed, args.quality, args.first_person)
        except live_server.CannotShow3D as problem:
            sys.exit(str(problem))
    else:
        from openfield.rendering.command_viewer import CommandViewer

        CommandViewer(session, speed=speed).run()
    session.finish()
    if args.chain:
        print("What was said inside the cohort:")
        for line in session.staff.inner_log:
            print(f"{line.time:4.0f}s {line.speaker}: {line.text}")
    if session.result:
        print(f"{session.result}. The enemy's plan: {session.enemy_setup.title}. Seed {seed}.")

    print(f"Saved to {record}")
    if tokens := getattr(backend, "tokens", None):
        print(f"Tokens: {tokens['in']:,} in ({tokens['cached']:,} cached), {tokens['out']:,} out")


if __name__ == "__main__":
    main()
