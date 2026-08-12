"""Interactive pygame viewer: scroll to zoom, click-drag to pan, with a
color legend. Purely a debug/watch tool -- same role as schematic_renderer,
just interactive instead of producing a static image -- not on the training
critical path. Reads World state only through the pybind11 accessors, same
discipline as schematic_renderer.

Colors encode faction first (the "who"), state second: a soldier's dot is
always its faction's color, with a ring overlay for Melee/Routing and a
desaturated color for Dead, rather than state alone deciding the color (the
old scheme made it impossible to tell factions apart at a glance).

Playback speed is an explicit, displayed ratio of sim-seconds to wall-
seconds, computed from real numbers (`sim_seconds_per_step` = the caller's
actual `dt * ticks_per_step`, over the actual poll interval) rather than an
implicit side effect of an arbitrary poll interval nobody could see. `[`/`]`
adjust the poll interval live; the HUD always reflects the true ratio.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import pygame

from openfield import _openfield_core as core

WINDOW_SIZE = (1000, 700)
STEP_INTERVAL_MS = 250
STEP_INTERVAL_MIN_MS = 20
STEP_INTERVAL_MAX_MS = 4000
SPEED_ADJUST_FACTOR = 1.25
ZOOM_FACTOR = 0.9
MIN_METERS_PER_PIXEL = 0.02
MAX_METERS_PER_PIXEL = 50.0
JAVELIN_FLIGHT_MS = 350

BACKGROUND = (245, 240, 225)
FACTION_COLORS = [(70, 130, 180), (178, 34, 34), (60, 160, 60), (160, 100, 200)]
DEAD_COLOR = (120, 120, 120)
ROUTING_RING = (230, 200, 40)
MELEE_RING = (255, 255, 255)
JAVELIN_COLOR = (90, 60, 20)
TEXT_COLOR = (25, 25, 25)


class LiveViewer:
    def __init__(
        self,
        world: core.World,
        window_size: tuple[int, int] = WINDOW_SIZE,
        faction_names: list[str] | None = None,
        dt: float = 0.2,
        ticks_per_step: int = 10,
    ) -> None:
        pygame.init()
        pygame.display.set_caption("OpenField -- live battle")
        self.world = world
        self.width, self.height = window_size
        self.screen = pygame.display.set_mode((self.width, self.height))
        self.font = pygame.font.SysFont(None, 20)
        self.clock = pygame.time.Clock()
        self.faction_names = faction_names or [f"Faction {i}" for i in range(len(FACTION_COLORS))]

        # dt/ticks_per_step describe how much sim time one advance() call
        # (one full env.step()) covers -- see module docstring.
        self.dt = dt
        self.ticks_per_step = ticks_per_step
        self.sim_seconds_per_step = dt * ticks_per_step
        self.step_interval_ms = STEP_INTERVAL_MS

        self.camera_x, self.camera_y, self.meters_per_pixel = self._initial_camera()
        self._dragging = False
        self._drag_last = (0, 0)
        self._javelins: list[dict] = []

    def _initial_camera(self) -> tuple[float, float, float]:
        positions = [s.position for s in self.world.soldiers()]
        if not positions:
            return 0.0, 0.0, 0.5
        xs = [p.x for p in positions]
        ys = [p.y for p in positions]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 10.0)
        scale = span / min(self.width, self.height) * 1.6
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, scale

    def run(self, advance: Callable[[], tuple[bool, list[core.CombatEvent]]]) -> None:
        """Calls advance() roughly every step_interval_ms until it returns
        (False, ...) (episode ended); the window stays open and interactive
        (pannable/zoomable) after that until closed. advance() returns the
        CombatEvents from the step it just took, so pilum throws (wasPilum)
        can be shown as a brief flight animation -- see _spawn_javelins."""
        battle_active = True
        last_step_time = pygame.time.get_ticks()
        running = True
        while running:
            for event in pygame.event.get():
                running = self._handle_event(event)
                if not running:
                    break

            now = pygame.time.get_ticks()
            if battle_active and now - last_step_time >= self.step_interval_ms:
                battle_active, events = advance()
                self._spawn_javelins(events, now)
                last_step_time = now

            self._draw()
            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()

    def _spawn_javelins(self, events: list[core.CombatEvent], now_ms: int) -> None:
        # Positions are read *after* the step, not at the exact tick the
        # pilum was thrown mid-step -- both soldiers may have moved a little
        # since, but this is an illustrative flight arc for a debug viewer,
        # not a physically simulated projectile (the engine resolves a throw
        # as a single instant to-hit roll, see docs/combat_formulas.md).
        for event in events:
            if not event.was_pilum:
                continue
            attacker = self.world.soldier(event.attacker)
            defender = self.world.soldier(event.defender)
            self._javelins.append(
                {
                    "start": (attacker.position.x, attacker.position.y),
                    "end": (defender.position.x, defender.position.y),
                    "spawn_ms": now_ms,
                }
            )

    def _handle_event(self, event: pygame.event.Event) -> bool:
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return False
            if event.key == pygame.K_RIGHTBRACKET:
                self.step_interval_ms = max(
                    STEP_INTERVAL_MIN_MS, round(self.step_interval_ms / SPEED_ADJUST_FACTOR)
                )
            elif event.key == pygame.K_LEFTBRACKET:
                self.step_interval_ms = min(
                    STEP_INTERVAL_MAX_MS, round(self.step_interval_ms * SPEED_ADJUST_FACTOR)
                )
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._dragging = True
            self._drag_last = event.pos
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging = False
        elif event.type == pygame.MOUSEMOTION and self._dragging:
            dx, dy = event.pos[0] - self._drag_last[0], event.pos[1] - self._drag_last[1]
            self._drag_last = event.pos
            self.camera_x -= dx * self.meters_per_pixel
            self.camera_y += dy * self.meters_per_pixel
        elif event.type == pygame.MOUSEWHEEL:
            factor = ZOOM_FACTOR if event.y > 0 else (1.0 / ZOOM_FACTOR)
            self.meters_per_pixel = max(
                MIN_METERS_PER_PIXEL, min(MAX_METERS_PER_PIXEL, self.meters_per_pixel * factor)
            )
        return True

    def _to_pixel(self, x: float, y: float) -> tuple[int, int]:
        px = self.width / 2 + (x - self.camera_x) / self.meters_per_pixel
        py = self.height / 2 - (y - self.camera_y) / self.meters_per_pixel
        return int(px), int(py)

    def _draw(self) -> None:
        self.screen.fill(BACKGROUND)
        radius = max(1, min(6, round(0.5 / self.meters_per_pixel)))

        for soldier in self.world.soldiers():
            faction_id = self.world.unit(soldier.parent_unit).faction_id
            x, y = self._to_pixel(soldier.position.x, soldier.position.y)
            if x < -radius or x > self.width + radius or y < -radius or y > self.height + radius:
                continue

            color = (
                DEAD_COLOR
                if soldier.state == core.SoldierState.Dead
                else FACTION_COLORS[faction_id % len(FACTION_COLORS)]
            )
            pygame.draw.circle(self.screen, color, (x, y), radius)

            if soldier.state == core.SoldierState.Routing:
                pygame.draw.circle(self.screen, ROUTING_RING, (x, y), radius + 1, width=1)
            elif soldier.state == core.SoldierState.Melee:
                pygame.draw.circle(self.screen, MELEE_RING, (x, y), radius + 1, width=1)

        self._draw_javelins()
        self._draw_legend()
        self._draw_hud()
        self._draw_scale_bar()

    def _draw_javelins(self) -> None:
        now_ms = pygame.time.get_ticks()
        alive = []
        for javelin in self._javelins:
            t = (now_ms - javelin["spawn_ms"]) / JAVELIN_FLIGHT_MS
            if t >= 1.0:
                continue
            alive.append(javelin)
            sx, sy = javelin["start"]
            ex, ey = javelin["end"]
            x = sx + (ex - sx) * t
            y = sy + (ey - sy) * t
            head = self._to_pixel(x, y)
            tail_t = max(0.0, t - 0.12)
            tail = self._to_pixel(sx + (ex - sx) * tail_t, sy + (ey - sy) * tail_t)
            pygame.draw.line(self.screen, JAVELIN_COLOR, tail, head, width=2)
        self._javelins = alive

    def _draw_legend(self) -> None:
        entries = [
            (FACTION_COLORS[i % len(FACTION_COLORS)], name)
            for i, name in enumerate(self.faction_names)
        ]
        entries += [
            (DEAD_COLOR, "Dead"),
            (ROUTING_RING, "Routing (ring)"),
            (MELEE_RING, "Melee (ring)"),
            (JAVELIN_COLOR, "Pilum throw"),
        ]

        x, y = 10, 10
        for color, label in entries:
            pygame.draw.rect(self.screen, color, pygame.Rect(x, y, 14, 14))
            text = self.font.render(label, True, TEXT_COLOR)
            self.screen.blit(text, (x + 20, y))
            y += 20

        hint = self.font.render(
            "scroll: zoom  |  drag: pan  |  [ ]: speed  |  esc: close", True, TEXT_COLOR
        )
        self.screen.blit(hint, (10, self.height - 24))

    def _draw_hud(self) -> None:
        sim_time = self.world.tick * self.dt
        speed_ratio = self.sim_seconds_per_step / (self.step_interval_ms / 1000.0)
        text = self.font.render(
            f"sim time: {sim_time:6.1f}s   |   speed: {speed_ratio:5.1f}x real-time",
            True,
            TEXT_COLOR,
        )
        self.screen.blit(text, (self.width - text.get_width() - 10, 10))

    def _draw_scale_bar(self) -> None:
        # Pick a "nice" round number of meters (1-2-5-10-20-50...) whose pixel
        # length lands close to a target on-screen width, the same approach a
        # map's scale bar uses -- so it stays readable at any zoom level
        # instead of showing a bar with an awkward length like "37 m".
        target_px = 120.0
        target_m = target_px * self.meters_per_pixel
        magnitude = 10 ** math.floor(math.log10(max(target_m, 1e-6)))
        for step in (1, 2, 5, 10):
            meters = step * magnitude
            if meters >= target_m:
                break
        bar_px = meters / self.meters_per_pixel

        margin = 16
        y = self.height - margin
        x_right = self.width - margin
        x_left = x_right - bar_px

        pygame.draw.line(self.screen, TEXT_COLOR, (x_left, y), (x_right, y), width=2)
        pygame.draw.line(self.screen, TEXT_COLOR, (x_left, y - 5), (x_left, y + 5), width=2)
        pygame.draw.line(self.screen, TEXT_COLOR, (x_right, y - 5), (x_right, y + 5), width=2)

        label = meters if meters == int(meters) else round(meters, 1)
        text = self.font.render(f"{label:g} m", True, TEXT_COLOR)
        self.screen.blit(text, (x_left + bar_px / 2 - text.get_width() / 2, y - 22))
