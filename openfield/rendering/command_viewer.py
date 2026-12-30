"""The game window: a map with the player's army at the bottom, a text box for
orders, and a log of what officers report back. Reads a GameSession and never
changes it except through staff.send_order().

The world's +x (the way the player's army faces) points up the screen, so the
left flank really is on the left.
"""

from __future__ import annotations

import textwrap

import numpy as np
import pygame

from openfield import _openfield_core as core
from openfield.command.staff import Rider
from openfield.game import ENEMY, PLAYER, GameSession

WINDOW = (1280, 800)
PANEL_WIDTH = 400
INPUT_HEIGHT = 48
SPEEDS = (1.0, 2.0, 4.0, 8.0)  # simulated seconds per real second
MAX_ORDER_CHARS = 200
VIEW_CENTRE = (90.0, 0.0)
VIEW_HEIGHT_M = 420.0

PAPER = (241, 235, 218)
PANEL = (250, 247, 238)
INK = (48, 42, 34)
FAINT = (135, 125, 108)
RIVER = (150, 185, 200)
SIDE_COLORS = {PLAYER: (168, 36, 36), ENEMY: (38, 84, 140)}
ROUTING = (214, 140, 20)
DEAD = (176, 168, 150)
RIDER = (30, 30, 30)


class CommandViewer:
    def __init__(self, session: GameSession, speed: float = 4.0) -> None:
        pygame.init()
        pygame.display.set_caption("OpenField")
        self.screen = pygame.display.set_mode(WINDOW)
        self.font = pygame.font.SysFont("dejavusans,arial", 15)
        self.small = pygame.font.SysFont("dejavusans,arial", 12)
        self.big = pygame.font.SysFont("dejavusans,arial", 34, bold=True)
        self.session = session
        self.speed = speed
        self.typed = ""
        self.map_rect = pygame.Rect(0, 0, WINDOW[0] - PANEL_WIDTH, WINDOW[1])
        self.centre = list(VIEW_CENTRE)
        self.metres_per_pixel = VIEW_HEIGHT_M / WINDOW[1]
        self._before = session.env.soldier_table
        self._progress = 0.0  # how far between the last two steps we're drawing

    def run(self) -> None:
        clock = pygame.time.Clock()
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)
        while all(self.handle(event) for event in pygame.event.get()):
            self.tick(min(clock.tick(60) / 1000.0, 0.1))
            self.draw()
            pygame.display.flip()
        pygame.quit()

    def tick(self, real_seconds: float) -> None:
        self._progress += real_seconds * self.speed / self.session.seconds_per_step
        while self._progress >= 1.0 and self.session.result is None:
            self._before = self.session.env.soldier_table
            self.session.advance()
            self._progress -= 1.0
        self._progress = min(self._progress, 1.0)

    # -- input ---------------------------------------------------------------

    def handle(self, event: pygame.event.Event) -> bool:
        """False when the player quits."""
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.TEXTINPUT:
            self.typed = (self.typed + event.text)[:MAX_ORDER_CHARS]
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return False
            if event.key == pygame.K_BACKSPACE:
                self.typed = self.typed[:-1]
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.typed.strip() and self.session.result is None:
                    self.session.staff.send_order(self.typed.strip())
                self.typed = ""
            elif event.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
                step = 1 if event.key == pygame.K_PAGEUP else -1
                nearest = min(range(len(SPEEDS)), key=lambda i: abs(SPEEDS[i] - self.speed))
                self.speed = SPEEDS[max(0, min(len(SPEEDS) - 1, nearest + step))]
        elif event.type == pygame.MOUSEWHEEL:
            self.metres_per_pixel = min(3.0, max(0.05, self.metres_per_pixel * 0.9**event.y))
        elif event.type == pygame.MOUSEMOTION and event.buttons[0]:
            self.centre[1] += event.rel[0] * self.metres_per_pixel
            self.centre[0] += event.rel[1] * self.metres_per_pixel
        return True

    # -- drawing -------------------------------------------------------------

    def _pixel(self, x: float, y: float) -> tuple[int, int]:
        return (
            int(self.map_rect.centerx - (y - self.centre[1]) / self.metres_per_pixel),
            int(self.map_rect.centery - (x - self.centre[0]) / self.metres_per_pixel),
        )

    def _label(self, text: str, at: tuple[int, int], color=INK, font=None) -> None:
        image = (font or self.small).render(text, True, color)
        self.screen.blit(image, (at[0] - image.get_width() // 2, at[1]))

    def draw(self) -> None:
        self.screen.fill(PAPER)
        self.screen.set_clip(self.map_rect)
        self._draw_ground()
        self._draw_soldiers()
        self._draw_wings()
        for rider in self.session.staff.riders:
            self._draw_rider(rider)
        self._draw_status()
        self.screen.set_clip(None)
        self._draw_panel()

    def _draw_ground(self) -> None:
        field = self.session.battlefield
        if field.river:
            points = [self._pixel(x, y) for x, y in field.river]
            width = max(2, int(14 / self.metres_per_pixel))
            pygame.draw.lines(self.screen, RIVER, False, points, width)
            for point in points[1:-1]:
                pygame.draw.circle(self.screen, RIVER, point, width // 2)
        for place in field.places:
            x, y = self._pixel(place.x, place.y)
            pygame.draw.circle(self.screen, FAINT, (x, y), 9, width=1)
            self._label(place.name, (x, y + 11), FAINT)
        x, y = self._pixel(*field.headquarters)
        pygame.draw.rect(self.screen, SIDE_COLORS[PLAYER], (x - 5, y - 5, 10, 10))
        self._label("You", (x, y + 8))

    def _draw_soldiers(self) -> None:
        table = self.session.env.soldier_table
        moved = self._before[:, :2] + (table[:, :2] - self._before[:, :2]) * self._progress
        columns = self.map_rect.centerx - (moved[:, 1] - self.centre[1]) / self.metres_per_pixel
        rows = self.map_rect.centery - (moved[:, 0] - self.centre[0]) / self.metres_per_pixel
        state = table[:, 2].astype(int)
        factions = np.array([u.faction_id for u in self.session.env.units])
        faction = factions[table[:, 5].astype(int)]
        dead, routing = int(core.SoldierState.Dead), int(core.SoldierState.Routing)
        radius = max(1, min(6, round(0.45 / self.metres_per_pixel)))
        layers = [(state == dead, DEAD)]
        layers += [
            ((faction == side) & (state != dead) & (state != routing), color)
            for side, color in SIDE_COLORS.items()
        ]
        layers.append((state == routing, ROUTING))
        for mask, color in layers:
            for x, y in zip(columns[mask].tolist(), rows[mask].tolist(), strict=True):
                pygame.draw.circle(self.screen, color, (x, y), radius)

    def _draw_wings(self) -> None:
        staff, env = self.session.staff, self.session.env
        for post in staff.posts:
            men = env.unit_stats(post.unit_id)
            fit = men.alive - men.routing
            if fit == 0:
                continue
            x, y = self._pixel(*env.fighting_position(post.unit_id))
            self._label(f"{post.officer.name} ({post.officer.wing}) {fit}", (x, y + 16))
            doing = f"{post.decision.action} {post.decision.place}".replace("_", " ")
            thinking = any(t.due <= staff.now for t in post.thoughts)
            self._label("deciding..." if thinking else doing, (x, y + 30), FAINT)
        for unit_id in staff.enemy_ids.values():
            men = env.unit_stats(unit_id)
            if men.alive - men.routing:
                x, y = self._pixel(*env.fighting_position(unit_id))
                self._label(str(men.alive - men.routing), (x, y - 30), SIDE_COLORS[ENEMY])

    def _draw_rider(self, rider: Rider) -> None:
        staff = self.session.staff
        there = self.session.env.fighting_position(staff.own_ids[rider.wing])
        here = self.session.battlefield.headquarters
        start, end = (here, there) if rider.outbound else (there, here)
        now = staff.now - (1.0 - self._progress) * self.session.seconds_per_step
        share = (now - rider.left_at) / max(rider.arrives_at - rider.left_at, 1e-6)
        share = max(0.0, min(1.0, share))
        x, y = self._pixel(
            start[0] + (end[0] - start[0]) * share, start[1] + (end[1] - start[1]) * share
        )
        points = [(x, y - 6), (x + 5, y), (x, y + 6), (x - 5, y)]
        pygame.draw.polygon(self.screen, RIDER, points, width=0 if rider.outbound else 2)

    def _draw_status(self) -> None:
        now = int(self.session.staff.now)
        text = (
            f"{now // 60}:{now % 60:02d}   {self.speed:g}x   "
            f"you {self.session.fighting(PLAYER)}   enemy {self.session.fighting(ENEMY)}"
        )
        self.screen.blit(self.font.render(text, True, INK), (12, 10))
        if self.session.result:
            middle = (self.map_rect.centerx, self.map_rect.centery - 60)
            self._label(self.session.result.upper(), middle, INK, self.big)

    def _draw_panel(self) -> None:
        panel = pygame.Rect(self.map_rect.right, 0, PANEL_WIDTH, WINDOW[1])
        pygame.draw.rect(self.screen, PANEL, panel)
        pygame.draw.line(self.screen, FAINT, panel.topleft, panel.bottomleft)
        left, bottom = panel.left + 14, panel.bottom - INPUT_HEIGHT - 60

        # Newest at the bottom; stop once the panel is full.
        for line in reversed(self.session.staff.log):
            text = line.text.replace("_", " ")
            rows = [row for part in text.split("\n") for row in textwrap.wrap(part, 46)] or [""]
            bottom -= 18 * len(rows) + 24
            if bottom < 8:
                break
            who = f"{int(line.time) // 60}:{int(line.time) % 60:02d}  {line.speaker}"
            color = INK if line.speaker == "You" else SIDE_COLORS[PLAYER]
            self.screen.blit(self.small.render(who, True, color), (left, bottom))
            for i, row in enumerate(rows):
                self.screen.blit(self.font.render(row, True, INK), (left, bottom + 16 + 18 * i))

        box = pygame.Rect(left - 4, panel.bottom - INPUT_HEIGHT - 48, PANEL_WIDTH - 20, 58)
        pygame.draw.rect(self.screen, (255, 255, 255), box)
        pygame.draw.rect(self.screen, FAINT, box, width=1)
        shown = textwrap.wrap(self.typed + "|", 44)[-3:] if self.typed else ["Type an order..."]
        for i, row in enumerate(shown):
            color = INK if self.typed else FAINT
            self.screen.blit(
                self.font.render(row, True, color), (box.left + 8, box.top + 3 + 17 * i)
            )
        hint = "Enter: send   PgUp/PgDn: speed   wheel/drag: map   Esc: quit"
        self.screen.blit(self.small.render(hint, True, FAINT), (left - 4, panel.bottom - 26))
