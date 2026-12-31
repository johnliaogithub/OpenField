"""Save pictures of the 3D view without opening it on the graphics chip.

python scripts/screenshot_3d.py --at 5,150 --out /tmp/shots

Draws on the processor only, which is slow but can't crash the graphics driver
(see live_server.windows_copy). Everyone is ordered to attack at the start.
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

from openfield.command.backends import KeywordBackend
from openfield.game import GameSession
from openfield.rendering.live_server import PROJECT, QUALITIES, LiveServer, find_godot

ON_PROCESSOR = {
    "LIBGL_ALWAYS_SOFTWARE": "1",
    "GALLIUM_DRIVER": "llvmpipe",
    "LP_NUM_THREADS": "8",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--at", default="5,150", help="battle seconds, e.g. 5,150")
    parser.add_argument("--out", type=Path, required=True, help="folder for the pictures")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--soldiers", type=int, default=80, help="men per Century")
    parser.add_argument("--quality", choices=QUALITIES, default="low")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    session = GameSession(KeywordBackend(), seed=args.seed, soldiers_per_century=args.soldiers)
    session.staff.send_order("Everyone attack the enemy")
    # Get close to the first moment here: far quicker than drawing the way there.
    first = float(args.at.split(",")[0])
    while session.staff.now < first - 3 and session.result is None:
        session.advance()

    godot = find_godot()
    env = os.environ | ON_PROCESSOR
    subprocess.run(
        [godot, "--headless", "--path", PROJECT, "--import"], env=env, capture_output=True
    )
    server = LiveServer(session, speed=2.0)
    command = [godot, "--path", PROJECT, "--rendering-method", "gl_compatibility"]
    command += ["--resolution", "1280x720", "--script", "res://tools/screenshot.gd", "--"]
    command += [f"--port={server.port}", f"--quality={args.quality}"]
    command += [f"--at={args.at}", f"--out={args.out.resolve()}"]
    window = subprocess.Popen(command, env=env)
    try:
        server.run(still_running=lambda: window.poll() is None)
    finally:
        server.close()
        window.terminate()
        window.wait()


if __name__ == "__main__":
    main()
