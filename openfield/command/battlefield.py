"""Named places. Officers and the player talk about "the riverbank"; only this
module knows it's (110, 95). Places are labels in v1 -- no effect on movement
or combat (see docs/roadmap.md, terrain features)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Place:
    name: str
    x: float
    y: float


@dataclass(frozen=True)
class Battlefield:
    places: tuple[Place, ...]
    headquarters: tuple[float, float]  # where the General starts
    river: tuple[tuple[float, float], ...] = ()  # drawn only
    sight: float = 120.0  # how far anyone sees through the mist, in metres
    # Where the General may ride: least x, most x, least y, most y.
    bounds: tuple[float, float, float, float] = (-150.0, 340.0, -230.0, 230.0)

    def place(self, name: str) -> Place | None:
        return next((p for p in self.places if p.name == name), None)


# The player's army starts around (0, 0) facing +x, so +y is its left.
RIVER_FIELD = Battlefield(
    places=(
        Place("riverbank", 110.0, 95.0),
        Place("hill", 105.0, 0.0),
        Place("farm", 100.0, -95.0),
        Place("camp", -40.0, 0.0),
    ),
    headquarters=(-60.0, 0.0),
    river=((-120.0, 150.0), (0.0, 135.0), (110.0, 112.0), (210.0, 130.0), (360.0, 120.0)),
)


# Ways to go, as an answer spells them: degrees to the left of ahead.
DIRECTIONS = {
    "ahead": 0,
    "ahead_left": 45,
    "left": 90,
    "behind_left": 135,
    "behind": 180,
    "behind_right": -135,
    "right": -90,
    "ahead_right": -45,
}
_OFFSET = re.compile(rf"(\d+)_m_({'|'.join(DIRECTIONS)})_of_(.+)")


def offset_name(metres: int, way: str, anchor: str) -> str:
    """A spot as a place name: "25_m_left_of_enemy_second"."""
    return f"{metres}_m_{way}_of_{anchor}"


def split_offset(place: str) -> tuple[int, str, str] | None:
    """(metres, direction, what it is measured from), if it's such a spot."""
    match = _OFFSET.fullmatch(place)
    return (int(match[1]), match[2], match[3]) if match else None


def step_from(
    spot: tuple[float, float], metres: float, way: str, facing: float
) -> tuple[float, float]:
    angle = facing + math.radians(DIRECTIONS[way])
    return spot[0] + metres * math.cos(angle), spot[1] + metres * math.sin(angle)


def distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def direction(origin: tuple[float, float], target: tuple[float, float], facing: float) -> str:
    """ "ahead", "behind and to the left", ... relative to an army facing `facing`."""
    angle = math.atan2(target[1] - origin[1], target[0] - origin[0]) - facing
    sector = round(math.degrees(angle) / 45.0) % 8
    return (
        "ahead",
        "ahead and to the left",
        "to the left",
        "behind and to the left",
        "behind",
        "behind and to the right",
        "to the right",
        "ahead and to the right",
    )[sector]
