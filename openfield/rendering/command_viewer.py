"""The game window: the battlefield on the left, your officers and their
messages on the right. Reads a GameSession and never changes it except through
staff.send_order().

The world's +x (the way the player's army faces) points up the screen, so the
left flank really is on the left.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np
import pygame

from openfield import _openfield_core as core
from openfield.command.staff import Rider
from openfield.game import ENEMY, PLAYER, GameSession
from openfield.rendering.battlefield_art import HEADINGS, Ground, SoldierSprites, rider_sprite

WINDOW = (1360, 820)
MIN_WINDOW = (960, 640)
PANEL_WIDTH = 400
SPEEDS = (1.0, 2.0, 4.0, 8.0)  # simulated seconds per real second
MAX_ORDER_CHARS = 200
VIEW_CENTRE = (92.0, 0.0)
VIEW_HEIGHT_M = 360.0

INK = (58, 46, 32)
FAINT = (132, 114, 86)
PARCHMENT = (238, 228, 204)
CARD = (248, 241, 222)
LINE = (204, 188, 152)
GOLD = (190, 146, 58)
CREAM = (252, 246, 230)
NIGHT = (36, 30, 24)
SIDE_COLORS = {PLAYER: (176, 38, 34), ENEMY: (44, 88, 156)}
OFFICER_COLORS = {
    "left": (38, 118, 106),
    "centre": (178, 108, 28),
    "right": (126, 56, 122),
    # Or six centurions, left to right.
    "first": (38, 118, 106),
    "second": (178, 108, 28),
    "third": (126, 56, 122),
    "fourth": (111, 125, 34),
    "fifth": (181, 84, 122),
    "sixth": (79, 96, 112),
}
FULL_CARDS = 3  # with more officers than this, each gets a smaller card
ACTION_COLORS = {"attack": (214, 60, 40), "retreat": (226, 222, 206)}
MOVE_COLOR = (250, 212, 110)
LOW, FAIR, GOOD = (196, 62, 44), (212, 152, 44), (98, 142, 66)

SHOWN_HITS = 0.25  # share of ordinary blows drawn; all of them would hide the men
EFFECT_S = 0.35  # real seconds a clash or a javelin stays on screen


@dataclass
class _Effect:
    kind: str  # "hit", "kill" or "javelin"
    start: tuple[float, float]
    end: tuple[float, float]
    age: float  # real seconds; negative while waiting its turn


class CommandViewer:
    def __init__(self, session: GameSession, speed: float = 4.0) -> None:
        pygame.init()
        pygame.display.set_caption("OpenField")
        self.screen = pygame.display.set_mode(WINDOW, pygame.RESIZABLE)
        self.session = session
        self.speed = speed
        self.typed = ""
        self.centre = list(VIEW_CENTRE)
        self.metres_per_pixel = VIEW_HEIGHT_M / WINDOW[1]
        self.clock_s = 0.0  # real seconds, for animation

        body, title = (
            "segoeui,helveticaneue,liberationsans,arial,dejavusans",
            "p052,palatino,georgia,dejavuserif",
        )
        self.text = pygame.font.SysFont(body, 16)
        self.small = pygame.font.SysFont(body, 13)
        self.name = pygame.font.SysFont(title, 19, bold=True)
        self.initial = pygame.font.SysFont(title, 25, bold=True)
        self.place = pygame.font.SysFont(title, 16, italic=True)
        self.huge = pygame.font.SysFont(title, 64, bold=True)

        self._ground = Ground(session.battlefield, VIEW_CENTRE)
        self._sprites = SoldierSprites()
        self._riders = {
            (wing, report): rider_sprite(color, report)
            for wing, color in OFFICER_COLORS.items()
            for report in (False, True)
        }
        table = session.env.soldier_table
        factions = np.array([u.faction_id for u in session.env.units])
        self._side = factions[table[:, 5].astype(int)]
        self._before = table
        self._progress = 0.0  # how far between the last two steps we're drawing
        self._effects: list[_Effect] = []
        self._rng = random.Random(0)  # looks only; never touches the simulation
        self._layout()

    def _layout(self) -> None:
        width, height = self.screen.get_size()
        self.map_rect = pygame.Rect(0, 0, width - PANEL_WIDTH, height)
        self.panel_rect = pygame.Rect(width - PANEL_WIDTH, 0, PANEL_WIDTH, height)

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
        self.clock_s += real_seconds
        for effect in self._effects:
            effect.age += real_seconds
        self._effects = [e for e in self._effects if e.age < EFFECT_S]

        self._progress += real_seconds * self.speed / self.session.seconds_per_step
        while self._progress >= 1.0 and self.session.result is None:
            self._before = self.session.env.soldier_table
            self.session.advance()
            self._add_effects()
            self._progress -= 1.0
        self._progress = min(self._progress, 1.0)

    def _add_effects(self) -> None:
        """Spread the step's blows over the time it takes to play, so a clash
        flickers along the line instead of flashing all at once."""
        table = self.session.env.soldier_table
        step_s = self.session.seconds_per_step / self.speed
        for event in self.session.env.last_step_events:
            glancing = not (event.was_kill or event.was_pilum)
            if glancing and self._rng.random() > SHOWN_HITS:
                continue
            attacker, defender = table[event.attacker], table[event.defender]
            kind = "javelin" if event.was_pilum else "kill" if event.was_kill else "hit"
            self._effects.append(
                _Effect(
                    kind,
                    (float(attacker[0]), float(attacker[1])),
                    (float(defender[0]), float(defender[1])),
                    -self._rng.uniform(0.0, step_s),
                )
            )

    # -- input ---------------------------------------------------------------

    def handle(self, event: pygame.event.Event) -> bool:
        """False when the player quits."""
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.VIDEORESIZE:
            size = (max(MIN_WINDOW[0], event.w), max(MIN_WINDOW[1], event.h))
            if size != pygame.display.get_surface().get_size():
                pygame.display.set_mode(size, pygame.RESIZABLE)
            self.screen = pygame.display.get_surface()
            self._layout()
        elif event.type == pygame.TEXTINPUT:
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
            elif event.key == pygame.K_HOME:
                self.centre = list(VIEW_CENTRE)
                self.metres_per_pixel = VIEW_HEIGHT_M / self.screen.get_height()
        elif event.type == pygame.MOUSEWHEEL and self._over_map(pygame.mouse.get_pos()):
            self.metres_per_pixel = min(1.2, max(0.04, self.metres_per_pixel * 0.9**event.y))
        elif event.type == pygame.MOUSEMOTION and event.buttons[0] and self._over_map(event.pos):
            self.centre[1] += event.rel[0] * self.metres_per_pixel
            self.centre[0] += event.rel[1] * self.metres_per_pixel
        return True

    def _over_map(self, position: tuple[int, int]) -> bool:
        return self.map_rect.collidepoint(position)

    # -- the map -------------------------------------------------------------

    def _pixel(self, x: float, y: float) -> tuple[float, float]:
        return (
            self.map_rect.centerx - (y - self.centre[1]) / self.metres_per_pixel,
            self.map_rect.centery - (x - self.centre[0]) / self.metres_per_pixel,
        )

    def draw(self) -> None:
        self.screen.set_clip(self.map_rect)
        ground = self._ground.view(self.map_rect.size, self.centre, self.metres_per_pixel)
        self.screen.blit(ground, (0, 0))
        self._draw_places()
        for post in self.session.staff.posts:
            self._draw_order_arrow(post)
        self._draw_soldiers()
        self._draw_effects()
        self._draw_banners()
        for rider in self.session.staff.riders:
            self._draw_rider(rider)
        self._draw_scale()
        if self.session.result:
            self._draw_result()
        self.screen.set_clip(None)
        self._draw_panel()

    def _outlined(self, text: str, centre: tuple[float, float], font, color=CREAM) -> None:
        """Light text with a dark edge, readable over any ground."""
        edge, face = font.render(text, True, NIGHT), font.render(text, True, color)
        box = face.get_rect(center=centre)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (1, 1)):
            self.screen.blit(edge, box.move(dx, dy))
        self.screen.blit(face, box)

    def _draw_places(self) -> None:
        for place in self.session.battlefield.places:
            x, y = self._pixel(place.x, place.y)
            pygame.draw.circle(self.screen, NIGHT, (x, y), 5)
            pygame.draw.circle(self.screen, CREAM, (x, y), 3)
            self._outlined(place.name.capitalize(), (x, y - 15), self.place)
        x, y = self._pixel(*self.session.battlefield.headquarters)
        self._draw_flag(x, y, SIDE_COLORS[PLAYER], "", 26)
        self._outlined("You", (x, y + 11), self.small)

    def _draw_soldiers(self) -> None:
        table = self.session.env.soldier_table
        state = table[:, 2].astype(int)
        moved = self._before[:, :2] + (table[:, :2] - self._before[:, :2]) * self._progress
        facing = table[:, 6]
        fighting = state == int(core.SoldierState.Melee)
        # Men in melee push and give, each to his own rhythm. Looks only.
        lunge = 0.28 * np.sin(self.clock_s * 7.0 + np.arange(len(table)) * 2.4) * fighting
        columns = (
            self.map_rect.centerx
            - (moved[:, 1] + np.sin(facing) * lunge - self.centre[1]) / self.metres_per_pixel
        )
        rows = (
            self.map_rect.centery
            - (moved[:, 0] + np.cos(facing) * lunge - self.centre[0]) / self.metres_per_pixel
        )
        headings = np.round(facing / (2 * math.pi) * HEADINGS).astype(int) % HEADINGS

        dead, routing = int(core.SoldierState.Dead), int(core.SoldierState.Routing)
        scattered = np.arange(len(table)) * 7 % HEADINGS  # the fallen lie any which way
        headings = np.where(state == dead, scattered, headings)

        self._sprites.set_scale(1 / self.metres_per_pixel)
        half = self._sprites.offset
        margin = half + 4
        seen = (columns > -margin) & (columns < self.map_rect.right + margin)
        seen &= (rows > -margin) & (rows < self.map_rect.bottom + margin)
        for kind, chosen in (
            ("dead", state == dead),
            ("standing", (state != dead) & (state != routing)),
            ("routing", state == routing),
        ):
            index = np.flatnonzero(chosen & seen)
            index = index[np.argsort(rows[index], kind="stable")]
            self.screen.blits(
                [
                    (self._sprites.get(kind, SIDE_COLORS[side], heading), (x, y))
                    for side, heading, x, y in zip(
                        self._side[index].tolist(),
                        headings[index].tolist(),
                        (columns[index] - half).tolist(),
                        (rows[index] - half).tolist(),
                        strict=True,
                    )
                ],
                doreturn=False,
            )

    def _draw_effects(self) -> None:
        reach = max(3.0, 0.9 / self.metres_per_pixel)
        for effect in self._effects:
            if effect.age < 0:
                continue
            share = effect.age / EFFECT_S
            x, y = self._pixel(*effect.end)
            if effect.kind == "javelin":
                ax, ay = self._pixel(*effect.start)
                arc = math.sin(share * math.pi) * 5 / self.metres_per_pixel * 0.4
                tip = (ax + (x - ax) * share, ay + (y - ay) * share - arc)
                length = math.hypot(x - ax, y - ay) or 1.0
                back = 1.8 / self.metres_per_pixel / length
                tail = (tip[0] - (x - ax) * back, tip[1] - (y - ay) * back)
                pygame.draw.line(self.screen, NIGHT, tail, tip, 2)
                continue
            size = reach * (0.5 + share) * (1.5 if effect.kind == "kill" else 1.0)
            color = (206, 44, 30) if effect.kind == "kill" else (255, 240, 190)
            for turn in range(4):
                angle = turn * math.pi / 2 + effect.end[0] * 3
                dx, dy = math.cos(angle), math.sin(angle)
                inner = size * share
                pygame.draw.line(
                    self.screen,
                    color,
                    (x + dx * inner, y + dy * inner),
                    (x + dx * size, y + dy * size),
                    2 if effect.kind == "kill" else 1,
                )

    def _draw_order_arrow(self, post) -> None:
        """A dashed line to wherever this wing has been told to go."""
        staff = self.session.staff
        place = post.decision.place
        if not self._fit(post.unit_id) or place == "here":
            return
        target = staff.standing_at(post)
        if target is None:
            return
        ax, ay = self._pixel(*self.session.env.fighting_position(post.unit_id))
        bx, by = self._pixel(*target)
        length = math.hypot(bx - ax, by - ay)
        if length < 34:
            return
        ux, uy = (bx - ax) / length, (by - ay) / length
        color = ACTION_COLORS.get(post.decision.action, MOVE_COLOR)
        dash, gap = 9, 7
        offset = (self.clock_s * 16) % (dash + gap)
        for thickness, shade in ((5, NIGHT), (3, color)):
            along = 14 + offset
            while along < length - 12:
                stop = min(along + dash, length - 12)
                pygame.draw.line(
                    self.screen,
                    shade,
                    (ax + ux * along, ay + uy * along),
                    (ax + ux * stop, ay + uy * stop),
                    thickness,
                )
                along += dash + gap
            wide, tip = 5 + thickness, (bx, by)
            base = (bx - ux * (9 + thickness), by - uy * (9 + thickness))
            head = [
                tip,
                (base[0] - uy * wide, base[1] + ux * wide),
                (base[0] + uy * wide, base[1] - ux * wide),
            ]
            pygame.draw.polygon(self.screen, shade, head)

    def _draw_flag(self, x: float, y: float, color, letter: str, tall: int) -> None:
        """A standard whose pole stands at (x, y)."""
        top = y - tall
        pygame.draw.line(self.screen, NIGHT, (x, y), (x, top - 3), 4)
        pygame.draw.line(self.screen, (214, 190, 130), (x, y), (x, top - 3), 2)
        wave = math.sin(self.clock_s * 3 + x * 0.05) * 1.5
        cloth = [(x + 1, top), (x + 21, top + wave), (x + 21, top + 16 + wave), (x + 1, top + 16)]
        pygame.draw.polygon(self.screen, color, cloth)
        pygame.draw.polygon(self.screen, NIGHT, cloth, 1)
        pygame.draw.circle(self.screen, (236, 200, 104), (x, top - 4), 3)
        if letter:
            face = self.small.render(letter, True, CREAM)
            self.screen.blit(face, face.get_rect(center=(x + 11, top + 8 + wave / 2)))

    def _fit(self, unit_id: int) -> int:
        stats = self.session.env.unit_stats(unit_id)
        return stats.alive - stats.routing

    def _draw_banners(self) -> None:
        staff, env = self.session.staff, self.session.env
        for unit_id in staff.enemy_ids.values():
            if self._fit(unit_id):
                x, y = self._pixel(*env.fighting_position(unit_id))
                self._draw_flag(x, y - 12, SIDE_COLORS[ENEMY], "", 24)
                self._draw_strength(x, y - 52, unit_id, SIDE_COLORS[ENEMY])
        for post in staff.posts:
            if not self._fit(post.unit_id):
                continue
            x, y = self._pixel(*env.fighting_position(post.unit_id))
            color = OFFICER_COLORS[post.officer.wing]
            self._draw_flag(x, y + 38, color, post.officer.name[0], 24)
            self._outlined(post.officer.name, (x, y + 47), self.small)
            self._draw_strength(x, y + 58, post.unit_id, SIDE_COLORS[PLAYER])

    def _draw_strength(self, x: float, y: float, unit_id: int, color) -> None:
        share = self._fit(unit_id) / max(1, self.session.env.unit_stats(unit_id).total)
        bar = pygame.Rect(x - 22, y - 2, 44, 5)
        pygame.draw.rect(self.screen, NIGHT, bar.inflate(2, 2))
        pygame.draw.rect(self.screen, color, (bar.x, bar.y, round(bar.width * share), bar.height))

    def _draw_rider(self, rider: Rider) -> None:
        staff = self.session.staff
        there = self.session.env.fighting_position(staff.own_ids[rider.wing])
        here = self.session.battlefield.headquarters
        start, end = (here, there) if rider.outbound else (there, here)
        now = staff.now - (1.0 - self._progress) * self.session.seconds_per_step
        share = (now - rider.left_at) / max(rider.arrives_at - rider.left_at, 1e-6)
        share = max(0.0, min(1.0, share))
        ax, ay = self._pixel(*start)
        bx, by = self._pixel(*end)
        x, y = ax + (bx - ax) * share, ay + (by - ay) * share
        for step in range(1, 5):  # dust behind the hooves
            back = max(0.0, share - step * 0.03)
            puff = (ax + (bx - ax) * back, ay + (by - ay) * back)
            pygame.draw.circle(self.screen, (206, 194, 156), puff, max(1, 4 - step // 2), 1)
        size = max(20, min(44, round(3.4 / self.metres_per_pixel)))
        turn = math.degrees(math.atan2(-(bx - ax), -(by - ay)))
        sprite = self._riders[rider.wing, not rider.outbound]
        image = pygame.transform.rotozoom(sprite, turn, size / 96)
        self.screen.blit(image, image.get_rect(center=(x, y)))

    def _draw_scale(self) -> None:
        metres = next(
            m for m in (5, 10, 20, 50, 100, 200) if m / self.metres_per_pixel > 60 or m == 200
        )
        length = metres / self.metres_per_pixel
        x, y = 18, self.map_rect.bottom - 18
        pygame.draw.line(self.screen, NIGHT, (x, y), (x + length, y), 5)
        pygame.draw.line(self.screen, CREAM, (x + 1, y), (x + length - 1, y), 2)
        self._outlined(f"{metres} m", (x + length / 2, y - 12), self.small)

    def _draw_result(self) -> None:
        shade = pygame.Surface(self.map_rect.size, pygame.SRCALPHA)
        shade.fill((24, 18, 12, 120))
        self.screen.blit(shade, (0, 0))
        box = pygame.Rect(0, 0, 460, 216)
        box.center = self.map_rect.center
        pygame.draw.rect(self.screen, PARCHMENT, box, border_radius=10)
        pygame.draw.rect(self.screen, GOLD, box, 3, border_radius=10)
        won = self.session.result == "victory"
        color = SIDE_COLORS[PLAYER] if won else INK
        title = self.huge.render(self.session.result.capitalize(), True, color)
        self.screen.blit(title, title.get_rect(center=(box.centerx, box.top + 68)))
        stats = (
            f"You kept {self.session.fighting(PLAYER)} men fighting, "
            f"the enemy {self.session.fighting(ENEMY)}."
        )
        plan = f"Their plan: {self.session.enemy_setup.title}."
        for text, y in ((stats, 126), (plan, 152), ("Press Esc to leave the field", 180)):
            image = self.text.render(text, True, INK if y < 180 else FAINT)
            self.screen.blit(image, image.get_rect(center=(box.centerx, box.top + y)))

    # -- the panel -----------------------------------------------------------

    def _draw_panel(self) -> None:
        panel = self.panel_rect
        pygame.draw.rect(self.screen, PARCHMENT, panel)
        pygame.draw.line(self.screen, GOLD, panel.topleft, panel.bottomleft, 3)
        top = self._draw_header(panel.left + 18, 14, panel.width - 34)
        posts = self.session.staff.posts
        small = len(posts) > FULL_CARDS
        draw, tall = (self._draw_small_officer, 44) if small else (self._draw_officer, 88)
        for post in posts:
            top = draw(post, pygame.Rect(panel.left + 14, top, panel.width - 26, tall))
        box_top = self._draw_input()
        self._draw_log(top + 4, box_top - 10)

    def _draw_header(self, left: int, top: int, width: int) -> int:
        now = int(self.session.staff.now)
        self._put(f"{now // 60}:{now % 60:02d}", (left, top - 2), self.name, INK)
        pace = self.small.render(f"speed {self.speed:g}x", True, FAINT)
        self.screen.blit(pace, (left + width - pace.get_width(), top + 3))
        mine, theirs = self.session.fighting(PLAYER), self.session.fighting(ENEMY)
        bar = pygame.Rect(left, top + 28, width, 10)
        pygame.draw.rect(self.screen, SIDE_COLORS[ENEMY], bar, border_radius=5)
        share = mine / max(1, mine + theirs)
        part = pygame.Rect(bar.left, bar.top, round(bar.width * share), bar.height)
        pygame.draw.rect(
            self.screen,
            SIDE_COLORS[PLAYER],
            part,
            border_top_left_radius=5,
            border_bottom_left_radius=5,
        )
        self._put(f"You {mine}", (left, top + 42), self.small, SIDE_COLORS[PLAYER])
        enemy = self.small.render(f"{theirs} Enemy", True, SIDE_COLORS[ENEMY])
        self.screen.blit(enemy, (left + width - enemy.get_width(), top + 42))
        return top + 68

    def _draw_officer(self, post, box: pygame.Rect) -> int:
        staff, env = self.session.staff, self.session.env
        stats, fit = env.unit_stats(post.unit_id), self._fit(post.unit_id)
        color = OFFICER_COLORS[post.officer.wing] if fit else FAINT
        pygame.draw.rect(self.screen, CARD, box, border_radius=8)
        pygame.draw.rect(self.screen, LINE, box, 1, border_radius=8)
        medal = (box.left + 34, box.centery)
        pygame.draw.circle(self.screen, color, medal, 23)
        pygame.draw.circle(self.screen, GOLD, medal, 23, 2)
        letter = self.initial.render(post.officer.name[0], True, CREAM)
        self.screen.blit(letter, letter.get_rect(center=medal))

        left = box.left + 68
        self._put(post.officer.name, (left, box.top + 7), self.name, INK)
        wing = self.small.render(post.officer.wing, True, FAINT)
        self.screen.blit(wing, (box.right - 12 - wing.get_width(), box.top + 11))
        if not fit:
            self._put("His men are gone", (left, box.top + 34), self.text, FAINT)
            return box.bottom + 7

        doing = staff.doing(post)
        if doing == "Deciding":
            doing += "." * (1 + int(self.clock_s * 3) % 3)
        self._put(doing, (left, box.top + 30), self.text, INK)

        share, morale = fit / stats.total, stats.morale_sum / max(1, stats.alive)
        width = box.right - 12 - left
        half = (width - 12) // 2
        for offset, label, value in ((0, f"{fit} men", share), (half + 12, "spirits", morale)):
            meter = pygame.Rect(left + offset, box.bottom - 11, half, 4)
            self._draw_meter(meter, value)
            caption = self.small.render(label, True, FAINT)
            self.screen.blit(caption, (meter.left, meter.top - 18))
        return box.bottom + 7

    def _draw_small_officer(self, post, box: pygame.Rect) -> int:
        stats, fit = self.session.env.unit_stats(post.unit_id), self._fit(post.unit_id)
        pygame.draw.rect(self.screen, CARD, box, border_radius=8)
        pygame.draw.rect(self.screen, LINE, box, 1, border_radius=8)
        medal = (box.left + 20, box.centery)
        color = OFFICER_COLORS[post.officer.wing] if fit else FAINT
        pygame.draw.circle(self.screen, color, medal, 13)
        pygame.draw.circle(self.screen, GOLD, medal, 13, 2)
        letter = self.small.render(post.officer.name[0], True, CREAM)
        self.screen.blit(letter, letter.get_rect(center=medal))
        self._put(post.officer.name, (box.left + 42, box.top + 4), self.text, INK)
        self._put(f"{fit} men", (box.left + 42, box.top + 24), self.small, FAINT)
        left = box.left + 124
        doing = self.session.staff.doing(post) if fit else "His men are gone"
        rows = self._wrap(doing, self.small, box.right - 8 - left)
        self._put(rows[0] + ("..." if len(rows) > 1 else ""), (left, box.top + 6), self.small, INK)
        half = (box.right - 12 - left - 12) // 2
        values = (fit / max(1, stats.total), stats.morale_sum / max(1, stats.alive) if fit else 0.0)
        for offset, value in zip((0, half + 12), values, strict=True):
            self._draw_meter(pygame.Rect(left + offset, box.bottom - 12, half, 4), value)
        return box.bottom + 4

    def _draw_meter(self, meter: pygame.Rect, value: float) -> None:
        tint = GOOD if value > 0.66 else FAIR if value > 0.35 else LOW
        pygame.draw.rect(self.screen, LINE, meter, border_radius=2)
        filled = (meter.x, meter.y, round(meter.width * min(1.0, value)), meter.height)
        pygame.draw.rect(self.screen, tint, filled, border_radius=2)

    def _put(self, text: str, at: tuple[int, int], font, color) -> None:
        self.screen.blit(font.render(text, True, color), at)

    def _wrap(self, text: str, font, width: int) -> list[str]:
        lines, line = [], ""
        for word in text.split(" "):
            longer = f"{line} {word}".strip()
            if line and font.size(longer)[0] > width:
                lines.append(line)
                line = word
            else:
                line = longer
        return [*lines, line]

    def _draw_log(self, top: int, bottom: int) -> None:
        """Newest at the bottom: your orders on the right, reports on the left."""
        area = pygame.Rect(self.panel_rect.left + 14, top, self.panel_rect.width - 26, bottom - top)
        self.screen.set_clip(area)
        colors = {p.officer.name: OFFICER_COLORS[p.officer.wing] for p in self.session.staff.posts}
        wide = area.width - 44
        for line in reversed(self.session.staff.log):
            mine = line.speaker == "You"
            rows = self._wrap(line.report, self.text, wide - 24)
            action = line.action.replace("_", " ").capitalize()
            notes = self._wrap(action, self.small, wide - 24) if action else []
            height = 27 + 19 * len(rows) + 17 * len(notes)
            bottom -= height + 7
            if bottom + height < area.top:
                break
            box = pygame.Rect(area.left + (44 if mine else 0), bottom, wide, height)
            color = SIDE_COLORS[PLAYER] if mine else colors.get(line.speaker, FAINT)
            pygame.draw.rect(self.screen, (246, 224, 206) if mine else CARD, box, border_radius=7)
            edge = pygame.Rect(box.right - 4 if mine else box.left, box.top + 6, 4, height - 12)
            pygame.draw.rect(self.screen, color, edge, border_radius=2)
            self._put(line.speaker, (box.left + 12, box.top + 5), self.small, color)
            clock = f"{int(line.time) // 60}:{int(line.time) % 60:02d}"
            stamp = self.small.render(clock, True, FAINT)
            self.screen.blit(stamp, (box.right - 12 - stamp.get_width(), box.top + 5))
            for i, row in enumerate(rows):
                self._put(row, (box.left + 12, box.top + 22 + 19 * i), self.text, INK)
            for i, note in enumerate(notes):
                at = (box.left + 12, box.top + 23 + 19 * len(rows) + 17 * i)
                self._put(note, at, self.small, FAINT)
        self.screen.set_clip(None)

    def _draw_input(self) -> int:
        panel = self.panel_rect
        box = pygame.Rect(panel.left + 14, panel.bottom - 106, panel.width - 26, 70)
        pygame.draw.rect(self.screen, (255, 252, 242), box, border_radius=8)
        pygame.draw.rect(self.screen, GOLD, box, 2, border_radius=8)
        if self.typed:
            rows = self._wrap(self.typed, self.text, box.width - 28)[-3:]
            for i, row in enumerate(rows):
                self._put(row, (box.left + 12, box.top + 7 + 19 * i), self.text, INK)
            caret = (
                box.left + 13 + self.text.size(rows[-1])[0],
                box.top + 8 + 19 * (len(rows) - 1),
            )
        else:
            self._put("Type an order, General...", (box.left + 16, box.top + 7), self.text, FAINT)
            caret = (box.left + 13, box.top + 8)
        if self.clock_s % 1.0 < 0.55:
            pygame.draw.line(self.screen, INK, caret, (caret[0], caret[1] + 17), 2)
        hint = "Enter send    PgUp/PgDn speed    Home reset map    Esc quit"
        self._put(hint, (box.left + 2, box.bottom + 9), self.small, FAINT)
        return box.top
