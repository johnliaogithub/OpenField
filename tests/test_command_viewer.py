"""The game window, drawn off-screen."""

import pytest

pygame = pytest.importorskip("pygame")

from openfield.command.backends import KeywordBackend  # noqa: E402
from openfield.command.officer import CENTURIONS  # noqa: E402
from openfield.game import GameSession  # noqa: E402
from openfield.rendering.command_viewer import PANEL_WIDTH, CommandViewer  # noqa: E402


@pytest.fixture
def viewer(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    yield CommandViewer(GameSession(KeywordBackend(), seed=1), speed=8.0)
    pygame.quit()


def press(viewer, key):
    return viewer.handle(pygame.event.Event(pygame.KEYDOWN, key=key))


def test_typed_order_reaches_the_staff_and_is_drawn(viewer):
    viewer.handle(pygame.event.Event(pygame.TEXTINPUT, text="Everyone attack"))
    viewer.draw()
    press(viewer, pygame.K_RETURN)
    assert viewer.typed == ""
    assert viewer.session.staff.log[-1].text == "Everyone attack"
    for _ in range(60):
        viewer.tick(0.1)
        viewer.draw()
    officers = [line for line in viewer.session.staff.log if line.speaker != "You"]
    assert officers and all(line.action for line in officers)


def test_zoom_drag_resize_and_reset(viewer):
    start = viewer.metres_per_pixel
    for turn in (20, -60):  # right in, then right out past the painted ground
        viewer.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=turn))
        viewer.draw()
    drag = pygame.event.Event(pygame.MOUSEMOTION, buttons=(1, 0, 0), rel=(3000, 3000), pos=(5, 5))
    viewer.handle(drag)
    viewer.draw()
    viewer.handle(pygame.event.Event(pygame.VIDEORESIZE, w=1000, h=820))
    viewer.draw()
    assert viewer.map_rect.width == 1000 - PANEL_WIDTH
    press(viewer, pygame.K_HOME)
    assert viewer.metres_per_pixel == pytest.approx(start)


def test_mouse_over_the_panel_leaves_the_map_alone(viewer, monkeypatch):
    before = (viewer.metres_per_pixel, list(viewer.centre))
    spot = viewer.panel_rect.center
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: spot)
    viewer.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=3))
    viewer.handle(pygame.event.Event(pygame.MOUSEMOTION, buttons=(1, 0, 0), rel=(9, 9), pos=spot))
    assert (viewer.metres_per_pixel, viewer.centre) == before


def test_result_is_drawn_and_orders_stop(viewer):
    viewer.session.result = "victory"
    viewer.tick(0.1)
    viewer.draw()
    before = len(viewer.session.staff.log)
    viewer.handle(pygame.event.Event(pygame.TEXTINPUT, text="attack"))
    press(viewer, pygame.K_RETURN)
    assert len(viewer.session.staff.log) == before
    assert press(viewer, pygame.K_ESCAPE) is False


def test_six_centurions_fit_the_panel(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    session = GameSession(KeywordBackend(), seed=1, officers=CENTURIONS)
    viewer = CommandViewer(session, speed=8.0)
    session.staff.send_order("Everyone attack")
    for _ in range(30):
        viewer.tick(0.1)
        viewer.draw()
    pygame.quit()
