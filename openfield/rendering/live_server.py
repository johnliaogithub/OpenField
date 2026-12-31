"""Runs a battle and streams it to the Godot window in game/.

Python owns the battle; the window only draws what it's sent and sends back
typed orders. Messages are one JSON object per line over a local connection.

to the window:   welcome (once), step (every simulated second), log (at once)
from the window: {"order": "..."} or {"speed": 4}
"""

from __future__ import annotations

import base64
import json
import os
import select
import shutil
import socket
import subprocess
import time
from pathlib import Path

import numpy as np

from openfield.game import ENEMY, PLAYER, GameSession

PROJECT = Path(__file__).resolve().parents[2] / "game"
DOWNLOADS = Path.home() / ".local/share/openfield/godot"
QUALITIES = ("low", "medium", "high")
SPEED_RANGE = (0.5, 16.0)
MAX_ORDER_CHARS = 200
CONNECT_S = 60.0


class LiveServer:
    def __init__(self, session: GameSession, speed: float = 4.0) -> None:
        self.session = session
        self.speed = speed
        self._listener = socket.create_server(("127.0.0.1", 0))  # this computer only
        self.port: int = self._listener.getsockname()[1]
        self._window: socket.socket | None = None
        self._unread = b""
        self._logged = 0

    def run(self, still_running=lambda: True) -> None:
        """Serve one window until it closes."""
        if not self._accept(still_running):
            return
        try:
            self._send(self.welcome())
            self._send(self.step_message())
            self._loop()
        except (BrokenPipeError, ConnectionResetError):
            pass  # the player closed the window
        finally:
            self._window.close()

    def close(self) -> None:
        self._listener.close()

    def _accept(self, still_running) -> bool:
        self._listener.settimeout(0.5)
        give_up = time.monotonic() + CONNECT_S
        while time.monotonic() < give_up and still_running():
            try:
                self._window, _address = self._listener.accept()
            except TimeoutError:
                continue
            self._window.settimeout(10.0)
            self._window.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return True
        return False

    def _loop(self) -> None:
        due = time.monotonic() + self._step_time()
        while True:
            over = self.session.result is not None
            wait = 1.0 if over else max(0.0, due - time.monotonic())
            if select.select([self._window], [], [], wait)[0]:
                if not self._receive():
                    return
            elif not over:
                self.session.advance()
                self._send(self.step_message())
                # After a hiccup carry on from now; never race to catch up.
                due = max(due + self._step_time(), time.monotonic())

    def _step_time(self) -> float:
        return self.session.seconds_per_step / self.speed

    # -- messages ------------------------------------------------------------

    def _send(self, message: dict) -> None:
        self._window.sendall(json.dumps(message).encode() + b"\n")

    def _receive(self) -> bool:
        """False once the window has gone."""
        data = self._window.recv(65536)
        if not data:
            return False
        *lines, self._unread = (self._unread + data).split(b"\n")
        for line in lines:
            self.handle(json.loads(line))
        log = self._new_log()
        if log:  # the player's own words should appear at once, not next step
            self._send({"type": "log", "log": log})
        return True

    def handle(self, message: dict) -> None:
        if "speed" in message:
            low, high = SPEED_RANGE
            self.speed = max(low, min(high, float(message["speed"])))
        text = str(message.get("order", "")).strip()[:MAX_ORDER_CHARS]
        if text and self.session.result is None:
            self.session.staff.send_order(text)

    def welcome(self) -> dict:
        env, field = self.session.env, self.session.battlefield
        sides = np.array([u.faction_id for u in env.units])[env.soldier_table[:, 5].astype(int)]
        return {
            "type": "welcome",
            "sides": sides.tolist(),
            "places": [{"name": p.name, "x": p.x, "y": p.y} for p in field.places],
            "river": field.river,
            "headquarters": field.headquarters,
            "seconds_per_step": self.session.seconds_per_step,
            "officers": [
                {"name": p.officer.name, "wing": p.officer.wing} for p in self.session.staff.posts
            ],
        }

    def step_message(self) -> dict:
        session, staff = self.session, self.session.staff
        columns = session.env.soldier_table[:, [0, 1, 2, 6]]  # x, y, state, facing
        return {
            "type": "step",
            "time": staff.now,
            "speed": self.speed,
            "soldiers": base64.b64encode(columns.astype("<f4").tobytes()).decode(),
            "events": [
                # [who, whom, 0 blow / 1 killing blow / 2 javelin]
                [e.attacker, e.defender, 2 if e.was_pilum else 1 if e.was_kill else 0]
                for e in session.env.last_step_events
            ],
            "posts": [self._post(post) for post in staff.posts],
            "enemies": [self._strength(unit_id) for unit_id in staff.enemy_ids.values()],
            "riders": [
                {
                    "wing": r.wing,
                    "outbound": r.outbound,
                    "left": r.left_at,
                    "arrives": r.arrives_at,
                }
                for r in staff.riders
            ],
            "log": self._new_log(),
            "fighting": [session.fighting(PLAYER), session.fighting(ENEMY)],
            "result": session.result,
            "enemy_plan": session.enemy_setup.title if session.result else "",
        }

    def _strength(self, unit_id: int) -> dict:
        stats = self.session.env.unit_stats(unit_id)
        x, y = self.session.env.fighting_position(unit_id)
        return {
            "x": x,
            "y": y,
            "men": stats.alive - stats.routing,
            "total": stats.total,
            "spirits": stats.morale_sum / max(1, stats.alive),
        }

    def _post(self, post) -> dict:
        staff = self.session.staff
        target = staff.standing_at(post)
        return self._strength(post.unit_id) | {
            "doing": staff.doing(post),
            "action": post.decision.action,
            "target": target,
        }

    def _new_log(self) -> list[dict]:
        lines = self.session.staff.log[self._logged :]
        self._logged += len(lines)
        return [
            {"time": n.time, "speaker": n.speaker, "report": n.report, "action": n.action}
            for n in lines
        ]


class CannotShow3D(RuntimeError):
    pass


def on_wsl() -> bool:
    return Path("/dev/dxg").exists()


def find_godot() -> str:
    downloaded = sorted(DOWNLOADS.glob("Godot_v4*_linux.x86_64"))
    found = os.environ.get("GODOT") or shutil.which("godot") or shutil.which("godot4")
    if not found and downloaded:
        found = str(downloaded[-1])
    if not found:
        raise CannotShow3D(
            "The 3D view needs Godot 4 (free): https://godotengine.org/download\n"
            f"Unzip it into {DOWNLOADS}, or set GODOT to its path. "
            "Use --view 2d for the flat window."
        )
    return found


def windows_copy() -> tuple[str, str]:
    """On WSL the window runs as a Windows program, with its own copy of the
    project on the Windows disk. Returns (Godot, project path for Windows).

    Never run Linux Godot on WSL's D3D12 driver: on 2026-12-30 that crashed the
    driver ("Removing Device", Intel Arc) and then froze the whole computer.
    """
    answer = subprocess.run(
        ["cmd.exe", "/c", "echo %LOCALAPPDATA%"], cwd="/mnt/c", capture_output=True, text=True
    ).stdout.strip()
    if not answer:
        raise CannotShow3D("Couldn't reach Windows from WSL. Use --view 2d.")
    home = Path(_wslpath("-u", answer)) / "OpenField"
    programs = sorted((home / "godot").glob("Godot_v4*_win64_console.exe"))
    if not programs:
        raise CannotShow3D(
            "The 3D view needs Godot 4 for Windows (free): https://godotengine.org/download\n"
            f"Unzip it into {home / 'godot'}, or use --view 2d."
        )
    project = home / "game"
    shutil.copytree(
        PROJECT,
        project,
        dirs_exist_ok=True,
        copy_function=_copy_if_changed,
        ignore=shutil.ignore_patterns(".godot"),
    )
    return str(programs[-1]), _wslpath("-w", str(project))


def _wslpath(direction: str, path: str) -> str:
    answer = subprocess.run(["wslpath", direction, path], capture_output=True, text=True)
    return answer.stdout.strip()


def _copy_if_changed(source: str, target: str) -> str:
    old = Path(target)
    if not old.exists() or old.read_bytes() != Path(source).read_bytes():
        shutil.copyfile(source, target)
    return target


def prepare() -> tuple[str, str]:
    """Godot and the project to open, with the models imported. Draws nothing."""
    if on_wsl():
        godot, project = windows_copy()
        local = Path(_wslpath("-u", project))
    else:
        godot, project, local = find_godot(), str(PROJECT), PROJECT
    stamp = local / ".godot" / "prepared"
    if not stamp.exists() or _last_change(local) > stamp.stat().st_mtime:
        print("Preparing the 3D models (first run, or the game has changed)...")
        command = [godot, "--headless", "--path", project, "--import"]
        subprocess.run(command, cwd=local, check=True, capture_output=True)
        stamp.touch()
    return godot, project


def _last_change(project: Path) -> float:
    files = (f for f in project.rglob("*") if ".godot" not in f.parts and f.is_file())
    return max(f.stat().st_mtime for f in files)


def play(session: GameSession, speed: float, quality: str = "low") -> None:
    """Open the 3D window and run the battle until it's closed."""
    godot, project = prepare()
    server = LiveServer(session, speed)
    options = [f"--port={server.port}", f"--quality={quality}"]
    window = subprocess.Popen([godot, "--path", project, "--", *options], cwd=PROJECT)
    try:
        server.run(still_running=lambda: window.poll() is None)
    finally:
        server.close()
        if window.poll() is None:
            window.terminate()
        window.wait()
