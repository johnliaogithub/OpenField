"""The battle server behind the 3D window, with a plain socket as the window."""

import base64
import json
import socket
import threading

import numpy as np
from openfield.command.backends import KeywordBackend
from openfield.command.officer import CENTURIONS, COMMANDER
from openfield.game import GameSession
from openfield.rendering.live_server import SPEED_RANGE, LiveServer


def small_session():
    return GameSession(KeywordBackend(), seed=1, soldiers_per_century=10)


def test_window_gets_the_battle_and_its_order_is_obeyed():
    session = small_session()
    server = LiveServer(session, speed=16.0)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    with socket.create_connection(("127.0.0.1", server.port), timeout=10) as window:
        lines = window.makefile("rw")
        welcome = json.loads(lines.readline())
        first = json.loads(lines.readline())
        assert (welcome["type"], first["type"]) == ("welcome", "step")
        soldiers = np.frombuffer(base64.b64decode(first["soldiers"]), "<f4").reshape(-1, 4)
        assert len(soldiers) == len(welcome["sides"]) == 120
        lines.write('{"order": "Everyone attack the enemy"}\n')
        lines.flush()
        spoken = []
        times = []
        while not any(line["speaker"] != "You" for line in spoken):
            message = json.loads(lines.readline())
            spoken += message["log"]
            if message["type"] == "step":
                times.append(message["time"])
        assert spoken[0] == {
            "line": 0,
            "time": spoken[0]["time"],
            "speaker": "You",
            "report": "Everyone attack the enemy",
            "action": "",
        }
        assert sum(line["speaker"] == "You" for line in spoken) == 1  # never sent twice
        assert times == sorted(set(times))
        lines.close()
    thread.join(timeout=5)
    assert not thread.is_alive()  # closing the window ends the game
    server.close()


def test_bad_input_is_limited():
    server = LiveServer(small_session())
    server.handle({"speed": 1000, "order": "   "})
    assert server.speed == SPEED_RANGE[1]
    assert server.session.staff.log == []
    server.handle({"order": "hold " * 200})
    assert len(server.session.staff.log[0].text) == 200
    server.close()


def test_the_commander_is_sent_only_when_there_is_one_to_see():
    plain = LiveServer(small_session())
    assert plain.welcome()["commander"] is None
    assert plain.step_message()["commander"] is None
    plain.close()

    session = GameSession(
        KeywordBackend(),
        seed=1,
        soldiers_per_century=10,
        officers=CENTURIONS,
        commander=COMMANDER,
        planning=True,
    )
    server = LiveServer(session, first_person=True)
    assert server.welcome()["commander"] == {"name": "Titus", "wing": "cohort"}
    assert server.step_message()["commander"] is not None  # planning: all in view
    session.staff.planning = False
    session.staff.general = (-900.0, 0.0)
    assert server.step_message()["commander"] is None
    server.close()


def test_a_plain_yes_is_sent_once_with_the_order_it_answers():
    server = LiveServer(small_session())
    staff = server.session.staff
    staff.send_order("Hold")
    staff.send_order("Everyone attack the enemy")
    staff.confirmed.append((1, "Titus"))
    message = server.step_message()
    assert [(n["line"], n["report"]) for n in message["log"]] == [
        (0, "Hold"),
        (1, "Everyone attack the enemy"),
    ]
    assert message["confirmed"] == [{"line": 1, "name": "Titus"}]
    assert server.step_message()["confirmed"] == []
    server.close()


def test_gives_up_if_the_window_never_opens():
    server = LiveServer(small_session())
    server.run(still_running=lambda: False)
    server.close()
