"""Drawn artwork for the game window: the painted ground and the soldiers.

Everything is generated in code, so there are no image files to ship. The
scenery is decoration: a hill gives no advantage and trees block nobody (see
docs/roadmap.md). Screen directions follow CommandViewer: the world's +x is up
the screen and +y is left.
"""

from __future__ import annotations

import math

import numpy as np
import pygame

from openfield.command.battlefield import Battlefield, Place

Color = tuple[int, int, int]

GRASS_DARK = (112, 124, 78)
GRASS_LIGHT = (152, 154, 102)
SAND = (184, 170, 126)
WATER = (84, 124, 138)
WATER_LIGHT = (122, 160, 168)
EARTH = (136, 116, 82)
SHADOW = (40, 44, 26)

EXTENT_M = 1000.0  # the painted square; beyond it is plain grass
PIXELS_PER_M = 2.0
HEADINGS = 24


class Ground:
    """The whole field painted once, then cut and scaled to the camera."""

    def __init__(self, field: Battlefield, centre: tuple[float, float]) -> None:
        self.centre = centre
        self._size = int(EXTENT_M * PIXELS_PER_M)
        self._image = self._paint(field)
        self.plain = pygame.transform.average_color(self._image)[:3]
        self._view: pygame.Surface | None = None
        self._view_key: tuple | None = None

    def _at(self, x: float, y: float) -> tuple[float, float]:
        middle = self._size / 2
        return (
            middle - (y - self.centre[1]) * PIXELS_PER_M,
            middle - (x - self.centre[0]) * PIXELS_PER_M,
        )

    def view(self, size: tuple[int, int], centre, metres_per_pixel: float) -> pygame.Surface:
        key = (size, tuple(centre), metres_per_pixel)
        if key != self._view_key:
            self._view, self._view_key = self._cut(size, centre, metres_per_pixel), key
        return self._view

    def _cut(self, size: tuple[int, int], centre, metres_per_pixel: float) -> pygame.Surface:
        scale = metres_per_pixel * PIXELS_PER_M  # painted pixels per screen pixel
        u, v = self._at(*centre)
        left, top = u - size[0] * scale / 2, v - size[1] * scale / 2
        # Whole painted pixels only, then shift by the remainder, so dragging
        # the map is smooth and soldiers stay put relative to the ground.
        want = pygame.Rect(
            math.floor(left),
            math.floor(top),
            math.ceil(size[0] * scale) + 2,
            math.ceil(size[1] * scale) + 2,
        )
        have = want.clip(self._image.get_rect())
        view = pygame.Surface(size)
        view.fill(self.plain)
        if have.width > 0 and have.height > 0:
            shape = (max(1, round(have.width / scale)), max(1, round(have.height / scale)))
            piece = pygame.transform.smoothscale(self._image.subsurface(have), shape)
            view.blit(piece, (round((have.left - left) / scale), round((have.top - top) / scale)))
        return view

    # -- painting ------------------------------------------------------------

    def _paint(self, field: Battlefield) -> pygame.Surface:
        rng = np.random.default_rng(7)
        height = _noise(rng, self._size, ((160, 1.0), (60, 0.5), (18, 0.3), (5, 0.22)))
        image = _blend(GRASS_DARK, GRASS_LIGHT, height)
        for place in field.places:
            if place.name == "hill":
                image *= self._relief(place)[..., None]
        surface = pygame.surfarray.make_surface(np.clip(image, 0, 255).astype(np.uint8))
        if field.river:
            self._paint_river(surface, field.river, rng)
        for place in field.places:
            if place.name == "farm":
                self._paint_farm(surface, place)
            elif place.name == "camp":
                self._paint_camp(surface, place)
        self._paint_trees(surface, field, rng)
        return surface

    def _relief(self, hill: Place) -> np.ndarray:
        """Brightness of a rise lit from the upper left, with faint contours."""
        u, v = self._at(hill.x, hill.y)
        across, down = np.ogrid[: self._size, : self._size]
        dx, dy = (across - u) / PIXELS_PER_M, (down - v) / PIXELS_PER_M
        rise = np.exp(-((dx / 44) ** 2 + (dy / 30) ** 2))
        slope = (dx / 44 + dy / 30) * rise
        steps = rise * 5
        contour = np.exp(-(((steps - np.round(steps)) / 0.05) ** 2)) * (rise > 0.08)
        return 1.0 - 0.42 * slope + 0.10 * rise - 0.10 * contour

    def _paint_river(self, surface: pygame.Surface, river, rng: np.random.Generator) -> None:
        points = [self._at(x, y) for x, y in _smooth(river)]
        for width_m, color in (
            (26, _mix(SAND, GRASS_DARK, 0.55)),
            (22, SAND),
            (17, _mix(WATER, (30, 60, 70), 0.35)),
            (15, WATER),
        ):
            _thick_line(surface, points, width_m * PIXELS_PER_M, color)
        for _ in range(420):  # ripples along the current
            i = int(rng.integers(0, len(points) - 1))
            (ax, ay), (bx, by) = points[i], points[i + 1]
            length = math.hypot(bx - ax, by - ay) or 1.0
            ux, uy = (bx - ax) / length, (by - ay) / length
            along, aside = rng.uniform(0, length), rng.uniform(-6.0, 6.0) * PIXELS_PER_M
            x, y = ax + ux * along - uy * aside, ay + uy * along + ux * aside
            reach = rng.uniform(3, 9)
            end = (x + ux * reach, y + uy * reach)
            pygame.draw.aaline(surface, WATER_LIGHT, (x, y), end)

    def _paint_farm(self, surface: pygame.Surface, farm: Place) -> None:
        plots = ((-24, 8, 26, 22, (166, 148, 84)), (6, 12, 30, 18, (128, 122, 66)))
        plots += ((-22, -24, 22, 24, (146, 120, 80)),)
        for dx, dy, width, depth, color in plots:
            u, v = self._at(farm.x + dy + depth, farm.y - dx)
            rect = pygame.Rect(u, v, width * PIXELS_PER_M, depth * PIXELS_PER_M)
            pygame.draw.rect(surface, color, rect)
            for x in range(rect.left + 2, rect.right, 5):
                furrow = _mix(color, SHADOW, 0.22)
                pygame.draw.line(surface, furrow, (x, rect.top), (x, rect.bottom - 1), 2)
            pygame.draw.rect(surface, _mix(color, SHADOW, 0.45), rect, 1)
        for dx, dy, width, depth in ((10, -12, 14, 8), (28, -8, 8, 11), (14, -24, 9, 7)):
            u, v = self._at(farm.x + dy, farm.y - dx)
            self._paint_roof(surface, u, v, width * PIXELS_PER_M, depth * PIXELS_PER_M)

    def _paint_roof(self, surface, u: float, v: float, width: float, depth: float) -> None:
        _soft_shadow(surface, pygame.Rect(u + 3, v + 4, width, depth))
        rect = pygame.Rect(u, v, width, depth)
        pygame.draw.rect(surface, (158, 84, 56), rect)
        if width > depth:
            pygame.draw.rect(surface, (190, 108, 74), (u, v, width, depth / 2))
        else:
            pygame.draw.rect(surface, (190, 108, 74), (u, v, width / 2, depth))
        pygame.draw.rect(surface, (92, 48, 34), rect, 1)

    def _paint_camp(self, surface: pygame.Surface, camp: Place) -> None:
        # Behind the front line, where the General and the riders wait.
        u, v = self._at(camp.x - 12, camp.y)
        width, depth = 88 * PIXELS_PER_M, 34 * PIXELS_PER_M
        yard = pygame.Rect(u - width / 2, v - depth / 2, width, depth)
        worn = pygame.Surface(yard.size, pygame.SRCALPHA)
        pygame.draw.rect(worn, (*EARTH, 120), worn.get_rect(), border_radius=14)
        surface.blit(worn, yard)
        pygame.draw.rect(surface, _mix(EARTH, SHADOW, 0.5), yard, 3, border_radius=14)
        gate = pygame.Rect(0, 0, 20 * PIXELS_PER_M, 8)
        gate.center = yard.midtop
        pygame.draw.rect(surface, _mix(EARTH, GRASS_LIGHT, 0.4), gate)
        for column in (-36, -28, -20, 20, 28, 36):
            for row in (-9, 0, 9):
                x, y = u + column * PIXELS_PER_M, v + row * PIXELS_PER_M
                _soft_shadow(surface, pygame.Rect(x - 5, y - 4, 12, 11))
                tent = [(x - 6, y + 5), (x - 6, y - 5), (x + 6, y - 5), (x + 6, y + 5)]
                pygame.draw.polygon(surface, (206, 194, 160), tent)
                pygame.draw.polygon(
                    surface, (232, 222, 192), [(x - 6, y - 5), (x + 6, y - 5), (x, y)]
                )
                pygame.draw.polygon(surface, (120, 104, 76), tent, 1)

    def _paint_trees(self, surface, field: Battlefield, rng: np.random.Generator) -> None:
        """Woods around the edges only, well clear of where anyone fights."""
        river = _smooth(field.river) if field.river else []
        groves = [(-120, 185), (40, 190), (190, 185), (330, 175), (-140, -160), (-30, -185)]
        groves += [(90, -180), (230, -165), (330, -95), (360, 20), (-190, 40), (-200, -70)]
        spots = []
        for x, y in groves:
            for _ in range(46):
                spots.append((x + rng.normal(0, 24), y + rng.normal(0, 13)))
        for x, y in sorted(spots, reverse=True):
            if any(math.hypot(x - a, y - b) < 19 for a, b in river):
                continue
            u, v = self._at(x, y)
            radius = rng.uniform(2.0, 4.2) * PIXELS_PER_M
            _soft_shadow(
                surface, pygame.Rect(u - radius + 3, v - radius + 4, 2 * radius, 2 * radius)
            )
            green = _mix((62, 82, 46), (92, 106, 56), rng.uniform(0, 1))
            pygame.draw.circle(surface, _mix(green, SHADOW, 0.35), (u, v), radius)
            pygame.draw.circle(surface, green, (u - 1, v - 1), radius * 0.82)
            light = _mix(green, GRASS_LIGHT, 0.45)
            pygame.draw.circle(surface, light, (u - radius * 0.3, v - radius * 0.35), radius * 0.38)


class SoldierSprites:
    """Little men seen from above, drawn large, shrunk to the current zoom and
    kept for each heading. Facing up the screen is heading 0."""

    def __init__(self) -> None:
        self._cache: dict[tuple, pygame.Surface] = {}
        self._size = 0

    def set_scale(self, pixels_per_metre: float) -> None:
        size = max(4, min(40, round(1.7 * pixels_per_metre)))
        if size != self._size:
            self._size = size
            self._cache.clear()

    @property
    def offset(self) -> float:
        return self._size / 2

    def get(self, kind: str, color: Color, heading: int) -> pygame.Surface:
        key = (kind, color, heading)
        sprite = self._cache.get(key)
        if sprite is None:
            big = _draw_soldier(kind, color, simple=self._size < 9)
            turned = pygame.transform.rotate(big, heading * 360 / HEADINGS)
            box = turned.get_rect(center=(48, 48))
            square = pygame.Surface((96, 96), pygame.SRCALPHA)
            square.blit(turned, box)
            sprite = pygame.transform.smoothscale(square, (self._size, self._size)).convert_alpha()
            self._cache[key] = sprite
        return sprite


def _draw_soldier(kind: str, color: Color, simple: bool = False) -> pygame.Surface:
    """`simple` drops the details that only turn to grey mush a few pixels wide."""
    image = pygame.Surface((96, 96), pygame.SRCALPHA)
    dark, light = _mix(color, (0, 0, 0), 0.45), _mix(color, (255, 255, 255), 0.35)
    if simple:
        if kind == "dead":
            pygame.draw.ellipse(image, _mix(color, (50, 42, 30), 0.65), (14, 30, 68, 36))
        elif kind == "routing":
            pygame.draw.circle(image, _mix(color, (240, 226, 180), 0.55), (48, 48), 30)
        else:
            pygame.draw.ellipse(image, dark, (6, 14, 84, 72))
            pygame.draw.ellipse(image, _mix(color, light, 0.35), (12, 14, 72, 52))
        return image
    if kind == "dead":
        faded = _mix(color, (96, 88, 66), 0.55)
        pygame.draw.ellipse(image, (*SHADOW, 90), (20, 34, 60, 34))
        pygame.draw.ellipse(image, faded, (26, 38, 40, 22))
        pygame.draw.circle(image, _mix(faded, (190, 160, 120), 0.5), (70, 49), 9)
        return image
    pygame.draw.ellipse(image, (*SHADOW, 110), (18, 26, 66, 58))
    if kind == "routing":  # threw away his shield
        pygame.draw.ellipse(image, dark, (24, 32, 48, 32))
        pygame.draw.ellipse(image, _mix(color, (222, 206, 150), 0.5), (28, 35, 40, 26))
        pygame.draw.circle(image, (214, 176, 132), (48, 46), 12)
        return image
    pygame.draw.line(image, (92, 74, 48), (74, 74), (74, 6), 5)  # spear
    pygame.draw.polygon(image, (222, 222, 214), [(69, 12), (74, 0), (79, 12)])
    pygame.draw.ellipse(image, dark, (18, 34, 60, 34))
    pygame.draw.ellipse(image, color, (22, 37, 52, 28))
    pygame.draw.rect(image, dark, (14, 16, 48, 17), border_radius=7)  # shield, in front
    pygame.draw.rect(image, light, (17, 18, 42, 11), border_radius=5)
    pygame.draw.circle(image, (236, 206, 120), (38, 24), 5)
    pygame.draw.circle(image, (112, 100, 74), (48, 49), 14)  # helmet
    pygame.draw.circle(image, (206, 188, 134), (46, 46), 10)
    return image


def rider_sprite(color: Color, carrying_report: bool) -> pygame.Surface:
    """A horse and rider facing up the screen."""
    image = pygame.Surface((96, 96), pygame.SRCALPHA)
    coat = (240, 232, 214) if carrying_report else (112, 72, 44)
    edge = (40, 30, 22)
    for grow, shade in ((4, edge), (0, coat)):
        pygame.draw.ellipse(image, shade, (32 - grow, 26 - grow, 32 + 2 * grow, 58 + 2 * grow))
        pygame.draw.ellipse(image, shade, (38 - grow, 4 - grow, 20 + 2 * grow, 34 + 2 * grow))
    pygame.draw.line(image, edge, (48, 82), (48, 94), 5)
    pygame.draw.ellipse(image, edge, (24, 42, 48, 26))
    pygame.draw.ellipse(image, color, (27, 45, 42, 20))
    pygame.draw.circle(image, (222, 186, 140), (48, 54), 9)
    return image


# -- helpers -------------------------------------------------------------------


def _mix(a: Color, b: Color, share: float) -> Color:
    return tuple(int(p + (q - p) * share) for p, q in zip(a, b, strict=True))


def _blend(low: Color, high: Color, amount: np.ndarray) -> np.ndarray:
    a, b = np.array(low, dtype=np.float32), np.array(high, dtype=np.float32)
    return a + (b - a) * amount[..., None]


def _noise(rng: np.random.Generator, size: int, octaves) -> np.ndarray:
    """Smooth blotches between 0 and 1. `octaves` are (blotch pixels, weight)."""
    total = np.zeros((size, size), dtype=np.float32)
    for blotch, weight in octaves:
        cells = size // blotch + 2
        small = np.repeat(rng.integers(0, 256, (cells, cells, 1), dtype=np.uint8), 3, axis=2)
        grown = pygame.transform.smoothscale(pygame.surfarray.make_surface(small), (size, size))
        total += pygame.surfarray.pixels3d(grown)[..., 0].astype(np.float32) / 255 * weight
    total /= sum(weight for _blotch, weight in octaves)
    return np.clip((total - 0.5) * 1.5 + 0.5, 0.0, 1.0)


def _smooth(points, rounds: int = 4) -> list[tuple[float, float]]:
    """Rounds off corners (Chaikin), and runs the ends off the painted field."""
    line = [np.array(p, dtype=float) for p in points]
    line.insert(0, line[0] + (line[0] - line[1]) * 6)
    line.append(line[-1] + (line[-1] - line[-2]) * 4)
    for _ in range(rounds):
        cut = [line[0]]
        for a, b in zip(line, line[1:], strict=False):
            cut += [a * 0.75 + b * 0.25, a * 0.25 + b * 0.75]
        line = [*cut, line[-1]]
    return [(float(p[0]), float(p[1])) for p in line]


def _thick_line(surface: pygame.Surface, points, width: float, color: Color) -> None:
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        length = math.hypot(bx - ax, by - ay)
        if length == 0:
            continue
        nx, ny = -(by - ay) / length * width / 2, (bx - ax) / length * width / 2
        quad = [(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]
        pygame.draw.polygon(surface, color, quad)
        pygame.draw.circle(surface, color, (bx, by), width / 2)


def _soft_shadow(surface: pygame.Surface, rect: pygame.Rect) -> None:
    shade = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.ellipse(shade, (*SHADOW, 90), shade.get_rect())
    surface.blit(shade, rect)
