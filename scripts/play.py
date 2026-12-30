"""Command a battle by typing orders to three officers.

scripts/serve_officers.sh          # in one terminal
python scripts/play.py             # in another

python scripts/play.py --no-model  # simple keyword officers, no server
"""

from __future__ import annotations

import argparse
import random
import sys
import urllib.error
import urllib.request
from pathlib import Path

from openfield.command.backends import ChatBackend, KeywordBackend
from openfield.game import GameSession
from openfield.rendering.command_viewer import CommandViewer


def server_is_up(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/models", timeout=3):
            return True
    except (urllib.error.URLError, OSError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--no-model", action="store_true", help="keyword officers, no server")
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--seed", type=int, help="replay the same enemy plan")
    parser.add_argument("--speed", type=float, default=4.0, help="sim seconds per real second")
    parser.add_argument("--enemy", default="roman_legion", help="a config/factions/*.yaml name")
    parser.add_argument("--record", type=Path, help="append every decision to this .jsonl file")
    args = parser.parse_args()

    if not args.no_model and not server_is_up(args.url):
        sys.exit(
            f"No officer model at {args.url}.\n"
            "Start one with scripts/serve_officers.sh, or play with --no-model."
        )
    session = GameSession(
        KeywordBackend() if args.no_model else ChatBackend(args.url),
        seed=args.seed if args.seed is not None else random.randrange(1_000_000),
        enemy_faction=args.enemy,
        record_to=args.record,
    )
    CommandViewer(session, speed=args.speed).run()
    session.staff.finish()
    if session.result:
        print(session.result)


if __name__ == "__main__":
    main()
