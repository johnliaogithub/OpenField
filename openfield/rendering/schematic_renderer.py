"""Top-down schematic renderer for debug/visualization use.

Reads World state only through the pybind11 accessors (World.units() /
World.soldiers() / World.events()) -- never anything C++-internal -- so a
future batched or per-agent-viewport renderer can replace this without
touching the engine. Not on the training critical path; PIL is fine here
even though it would be far too slow inside a vectorized training loop --
see docs/architecture.md.
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

from openfield import _openfield_core as core

_STATE_COLORS = {
    core.SoldierState.Forming: (60, 140, 220),
    core.SoldierState.Advancing: (120, 180, 250),
    core.SoldierState.Throwing: (230, 180, 60),
    core.SoldierState.Melee: (220, 70, 60),
    core.SoldierState.Routing: (200, 200, 60),
    core.SoldierState.Dead: (90, 90, 90),
}
_DISTRESS_TINT = (215, 210, 120)  # blended in as morale drops, Dead excluded
_BACKGROUND = (245, 240, 225)
_CENTURY_OUTLINE = (60, 60, 60)
_COHORT_OUTLINE = (150, 140, 120)
_HIT_FLASH = (255, 150, 40)
_KILL_FLASH = (230, 30, 30)
_JAVELIN_LINE = (90, 60, 20)


def render_frame(
    world: core.World,
    *,
    width: int = 800,
    height: int = 600,
    meters_per_pixel: float | None = None,
    origin: tuple[float, float] | None = None,
    padding_m: float = 15.0,
    view_filter: tuple[tuple[float, float], float] | None = None,
    draw_formation_outlines: bool = False,
    events: list[core.CombatEvent] | None = None,
) -> Image.Image:
    """Render a single top-down frame of `world`'s current state.

    `view_filter`, if given, is `((center_x, center_y), radius_m)` and drops
    soldiers outside that radius -- the same limited-field-of-view extension
    point the observation accessors expose on the C++ side, kept consistent
    here for when a commander-level cropped view is wired up later.

    `meters_per_pixel`/`origin` default to auto-fitting the current living
    soldiers (or the view_filter circle, if narrower) into the frame; pass
    both explicitly for a fixed camera across a sequence of frames.

    `draw_formation_outlines` draws each Century/Cohort's formation footprint
    as a rectangle; off by default -- soldier dots alone read more clearly at
    the scales v1 battles run at.

    `events` defaults to `world.events()` (only the most recent internal
    tick). Pass `OpenFieldParallelEnv.last_step_events` explicitly when
    rendering once per RL step (e.g. one GIF frame per env.step()) to show
    every hit/kill/pilum-throw from all of that step's internal ticks, not
    just the last one.
    """
    image = Image.new("RGB", (width, height), color=_BACKGROUND)
    draw = ImageDraw.Draw(image)

    center, radius = view_filter if view_filter is not None else (None, None)
    soldiers = [
        s for s in world.soldiers() if center is None or _within(s.position, center, radius)
    ]

    resolved_origin, resolved_scale = _resolve_camera(
        soldiers, width, height, padding_m, origin, meters_per_pixel, center, radius
    )

    def to_pixel(pos: core.Vec2) -> tuple[float, float]:
        px = width / 2 + (pos.x - resolved_origin[0]) / resolved_scale
        py = height / 2 - (pos.y - resolved_origin[1]) / resolved_scale
        return px, py

    if draw_formation_outlines:
        for unit in world.units():
            if not unit.soldiers and not unit.children:
                continue
            outline = _CENTURY_OUTLINE if unit.soldiers else _COHORT_OUTLINE
            corners = [to_pixel(core.Vec2(x, y)) for x, y in _formation_corners(unit)]
            draw.polygon(corners, outline=outline, width=1)

    for soldier in soldiers:
        x, y = to_pixel(soldier.position)
        base = _STATE_COLORS.get(soldier.state, (0, 0, 0))
        color = (
            base
            if soldier.state == core.SoldierState.Dead
            else _tint_for_morale(base, soldier.morale)
        )
        r = 2.5
        draw.ellipse([x - r, y - r, x + r, y + r], fill=color)

    for event in events if events is not None else world.events():
        _draw_event_flash(draw, world, event, to_pixel)

    return image


def _within(position: core.Vec2, center: tuple[float, float], radius: float) -> bool:
    dx = position.x - center[0]
    dy = position.y - center[1]
    return (dx * dx + dy * dy) ** 0.5 <= radius


def _tint_for_morale(base_color: tuple[int, int, int], morale: float) -> tuple[int, int, int]:
    t = (
        max(0.0, min(1.0, 1.0 - morale)) * 0.6
    )  # capped so low morale never fully washes the color out
    return tuple(int(b * (1 - t) + d * t) for b, d in zip(base_color, _DISTRESS_TINT, strict=True))


def _formation_corners(unit: core.Unit) -> list[tuple[float, float]]:
    f = unit.formation
    margin = 2.0 if unit.soldiers else 8.0  # breathing room around the literal footprint
    width = max(f.files, 1) * f.file_spacing + margin
    depth = max(f.ranks, 1) * f.rank_spacing + margin
    local_corners = [(0.0, -width / 2), (0.0, width / 2), (-depth, width / 2), (-depth, -width / 2)]

    cos_f, sin_f = math.cos(f.facing), math.sin(f.facing)
    return [
        (f.anchor.x + lx * cos_f - ly * sin_f, f.anchor.y + lx * sin_f + ly * cos_f)
        for lx, ly in local_corners
    ]


def _draw_event_flash(
    draw: ImageDraw.ImageDraw, world: core.World, event: core.CombatEvent, to_pixel
) -> None:
    defender = world.soldier(event.defender)
    x, y = to_pixel(defender.position)

    if event.was_pilum:
        attacker = world.soldier(event.attacker)
        ax, ay = to_pixel(attacker.position)
        draw.line([ax, ay, x, y], fill=_JAVELIN_LINE, width=2)

    color = _KILL_FLASH if event.was_kill else _HIT_FLASH
    r = 6
    draw.line([x - r, y - r, x + r, y + r], fill=color, width=2)
    draw.line([x - r, y + r, x + r, y - r], fill=color, width=2)


def _resolve_camera(
    soldiers: list[core.Soldier],
    width: int,
    height: int,
    padding_m: float,
    origin: tuple[float, float] | None,
    meters_per_pixel: float | None,
    filter_center: tuple[float, float] | None,
    filter_radius: float | None,
) -> tuple[tuple[float, float], float]:
    if origin is not None and meters_per_pixel is not None:
        return origin, meters_per_pixel

    if filter_center is not None:
        min_x, max_x = filter_center[0] - filter_radius, filter_center[0] + filter_radius
        min_y, max_y = filter_center[1] - filter_radius, filter_center[1] + filter_radius
    elif soldiers:
        xs = [s.position.x for s in soldiers]
        ys = [s.position.y for s in soldiers]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
    else:
        min_x, max_x, min_y, max_y = -10.0, 10.0, -10.0, 10.0

    span_x = max(max_x - min_x, 1.0) + 2 * padding_m
    span_y = max(max_y - min_y, 1.0) + 2 * padding_m

    resolved_origin = origin if origin is not None else ((min_x + max_x) / 2, (min_y + max_y) / 2)
    resolved_scale = (
        meters_per_pixel if meters_per_pixel is not None else max(span_x / width, span_y / height)
    )
    return resolved_origin, resolved_scale
