"""The enemy General. He picks one plan and one starting line per battle, from
the seed, and follows it by rule: no model. The player isn't told which.

A plan is a method that answers, for one wing, "what now?" with a Move. To add
one, write the method and list it in PLANS. Wings are named from the player's
side here too: the enemy "left" wing starts opposite the player's left.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass

from openfield import _openfield_core as core
from openfield.agents import make_agent_id
from openfield.command.battlefield import distance
from openfield.command.officer import BESIDE, WINGS
from openfield.command.staff import AT_ENEMY_M, beside, cohort_action, wing_units
from openfield.env import OpenFieldParallelEnv

FACTION, PLAYER = 1, 0
SPACING_M = 50.0  # between wings in a plain line, as the player starts
DISTANCES_M = (160.0, 260.0)
FIGHTING_M = 28.0  # Cohorts whose middles are this close are fighting
THREAT_M = 40.0  # a waiting wing goes for anyone this near; less than staff.FLANK_OUT_M
RESCUE_M = 75.0  # ... or who is fighting a friend this near
WATCH_M = 100.0  # ... and turns to face anyone this near
TURN_RAD = math.radians(40)  # but not for less than this, or he'd never stand still
DUG_IN_S = 240.0  # how long he waits for you on the hill
BAIT_GAP_M = 60.0  # the bait stops this far from your line
BAIT_STAYS_S = 12.0
BAIT_CHASED_M = 80.0  # you've followed him when you're this near his line
BAIT_PATIENCE_S = 45.0  # once he's back in line and you haven't followed
RESERVE_WAITS_S = 10.0  # from the first fighting until the reserve is sent
EVERYONE_IN_S = 480.0  # whatever the plan, he ends it from here on

HILL_LINE = ((112.0, SPACING_M), (102.0, 0.0), (112.0, -SPACING_M))

Spot = tuple[float, float]


@dataclass(frozen=True)
class EnemySetup:
    plan: str
    line: str
    distance: float = 220.0
    flank: int = 1  # which side a lopsided plan or line favours: +1 the player's left, -1 right
    start_s: float = 25.0

    @staticmethod
    def pick(seed: int, plan: str | None = None) -> EnemySetup:
        rng = random.Random(seed)
        drawn = rng.choice(list(PLANS))
        return EnemySetup(
            plan or drawn,
            rng.choice(list(LINES)),
            rng.uniform(*DISTANCES_M),
            rng.choice((1, -1)),
            rng.uniform(15.0, 40.0),
        )

    @property
    def title(self) -> str:
        return PLANS[self.plan].title

    def spots(self) -> tuple[Spot, Spot, Spot]:
        """Where each wing starts, left to right as the player sees them."""
        if self.plan == "dig_in":
            return HILL_LINE
        if self.plan == "heavy_wing":  # two together on one side, the third hanging back
            near = [(0.0, 80.0), (0.0, 38.0), (40.0, -30.0)]
        else:
            near = LINES[self.line]
        spots = [(self.distance + back, y * self.flank) for back, y in near]
        if self.plan == "reserve":
            spots[1] = (spots[1][0] + 30.0, spots[1][1])
        left, centre, right = sorted(spots, key=lambda spot: -spot[1])
        return left, centre, right


# (how far back, how far to the favoured side) for each wing.
LINES: dict[str, list[Spot]] = {
    "straight": [(0.0, SPACING_M), (0.0, 0.0), (0.0, -SPACING_M)],
    "slanted": [(-25.0, SPACING_M), (0.0, 0.0), (25.0, -SPACING_M)],
    "arrowhead": [(25.0, SPACING_M), (0.0, 0.0), (25.0, -SPACING_M)],
    "bunched": [(0.0, 90.0), (0.0, 46.0), (0.0, 2.0)],
}


@dataclass(frozen=True)
class Move:
    """What one wing does next: stand or march to `spot`, or go for a wing of
    the player's, by one of its sides (BESIDE) if `side` is given."""

    spot: Spot | None = None
    target: str = ""
    side: str = ""


class ScriptedEnemy:
    def __init__(self, env: OpenFieldParallelEnv, setup: EnemySetup) -> None:
        self.setup = setup
        self._env = env
        self._units = wing_units(env, FACTION)
        self._groups = {FACTION: {w: [u] for w, u in self._units.items()}, PLAYER: thirds(env)}
        self._posts = dict(zip(WINGS, setup.spots(), strict=True))
        self._facing = dict.fromkeys(WINGS, math.pi)
        self._charging: set[str] = set()  # wings that have finished going round
        self._first_blood: float | None = None
        self._bait_left: float | None = None  # when the bait turned back
        self._bait_home: float | None = None  # ... and when he got there
        self._sprung = False
        self._weakest = ""  # whom the reserve was sent against

    # -- what he can see -----------------------------------------------------

    @property
    def _now(self) -> float:
        return self._env.world.tick * self._env.dt

    def _men(self, faction: int, wing: str) -> int:
        return sum(self._standing(u) for u in self._groups[faction][wing])

    def _at(self, faction: int, wing: str) -> Spot:
        """Where it is; for a third of an army of Centuries, where its strongest one is."""
        return self._env.fighting_position(max(self._groups[faction][wing], key=self._standing))

    def _standing(self, unit_id: int) -> int:
        stats = self._env.unit_stats(unit_id)
        return stats.alive - stats.routing

    def _living(self, faction: int) -> list[str]:
        return [w for w in WINGS if self._men(faction, w) > 0]

    def _nearest(self, spot: Spot, among: list[str] | None = None) -> tuple[str, float]:
        """The player's wing nearest to `spot`."""
        among = self._living(PLAYER) if among is None else among
        gaps = {w: distance(spot, self._at(PLAYER, w)) for w in among}
        wing = min(gaps, key=gaps.__getitem__, default="")
        return wing, gaps.get(wing, math.inf)

    def _fighting(self, wing: str) -> bool:
        return self._nearest(self._at(FACTION, wing))[1] < FIGHTING_M

    # -- once per env step ---------------------------------------------------

    def orders(self) -> dict[str, dict]:
        wings = self._living(FACTION)
        if not self._living(PLAYER):
            return {}
        if self._first_blood is None and any(self._fighting(w) for w in wings):
            self._first_blood = self._now
        cohorts = sorted(self._units.values())
        actions = {}
        for wing in wings:
            index = cohorts.index(self._units[wing])
            agent = make_agent_id(core.Echelon.Cohort, FACTION, index)
            actions[agent] = self._carry_out(wing, self._decide(wing))
        return actions

    def _decide(self, wing: str) -> Move:
        if self._now < self.setup.start_s:
            return self._wait(wing)
        if self._now > EVERYONE_IN_S:
            return Move(target=self._nearest(self._at(FACTION, wing))[0])
        return PLANS[self.setup.plan].move(self, wing)

    def _carry_out(self, wing: str, move: Move) -> dict:
        me = self._at(FACTION, wing)
        if move.spot is not None:
            return cohort_action(core.OrderType.MoveTo, move.spot, self._face(wing, move.spot))
        target = move.target
        if self._men(PLAYER, target) == 0:  # beaten already: on to the next one
            target = self._nearest(me)[0]
            self._charging.add(wing)
        there = self._at(PLAYER, target)
        bearing = math.atan2(there[1] - me[1], there[0] - me[0])
        if move.side and wing not in self._charging:
            start = beside(there, 0.0, move.side)
            if distance(me, start) > AT_ENEMY_M:
                return cohort_action(core.OrderType.MoveTo, start, bearing)
            self._charging.add(wing)
        return cohort_action(core.OrderType.Engage, there, bearing)

    def _face(self, wing: str, spot: Spot) -> float:
        """Toward whoever is coming, even round the side."""
        near, gap = self._nearest(spot)
        if gap < WATCH_M:
            x, y = self._at(PLAYER, near)
            bearing = math.atan2(y - spot[1], x - spot[0])
            if abs(math.remainder(bearing - self._facing[wing], math.tau)) > TURN_RAD:
                self._facing[wing] = bearing
        return self._facing[wing]

    def _wait(self, wing: str) -> Move:
        """Stand at his post, but fight anyone who comes close or is busy with
        a friend nearby."""
        me = self._at(FACTION, wing)
        near, gap = self._nearest(me)
        if gap < THREAT_M:
            return Move(target=near)
        friends = [self._at(FACTION, w) for w in self._living(FACTION) if w != wing]
        busy = [
            w
            for w in self._living(PLAYER)
            if any(distance(self._at(PLAYER, w), f) < FIGHTING_M for f in friends)
        ]
        near, gap = self._nearest(me, busy)
        return Move(target=near) if gap < RESCUE_M else Move(spot=self._posts[wing])

    # -- the plans -----------------------------------------------------------

    @property
    def _strong(self) -> str:
        return WINGS[0] if self.setup.flank > 0 else WINGS[2]

    @property
    def _weak(self) -> str:
        return WINGS[2] if self.setup.flank > 0 else WINGS[0]

    @staticmethod
    def _outside(wing: str) -> str:
        """The open side of a line's end wing."""
        return BESIDE[0] if wing == WINGS[0] else BESIDE[1]

    def _gang_up(self, wing: str) -> Move:
        """The centre is hit from the front and one side at once."""
        if wing == self._strong:
            return Move(target="centre", side=self._outside(wing))
        return Move(target=wing)

    def _dig_in(self, wing: str) -> Move:
        """The line stands on the hill; if you never come, it comes down to you."""
        return self._wait(wing) if self._now < DUG_IN_S else Move(target=wing)

    def _pincers(self, wing: str) -> Move:
        """The wings go round both ends; the centre stands alone until they strike."""
        if wing != "centre":
            return Move(target=wing, side=self._outside(wing))
        wings = [w for w in self._living(FACTION) if w != "centre"]
        if all(w in self._charging for w in wings):
            return Move(target="centre")
        return self._wait(wing)

    def _heavy_wing(self, wing: str) -> Move:
        if wing == self._weak:
            return self._wait(wing) if self._men(PLAYER, self._strong) else Move(target="centre")
        side = self._outside(wing) if wing == self._strong else ""
        return Move(target=self._strong, side=side)

    def _bait(self, wing: str) -> Move:
        """The centre comes forward, then turns back. Follow it and the wings close in."""
        me = self._at(FACTION, wing)
        chased = any(self._nearest(post)[1] < BAIT_CHASED_M for post in self._posts.values())
        home = distance(self._at(FACTION, "centre"), self._posts["centre"]) < 12.0
        if self._bait_home is None and self._bait_left is not None and home:
            self._bait_home = self._now
        waited = self._bait_home is not None and self._now > self._bait_home + BAIT_PATIENCE_S
        self._sprung = self._sprung or chased or waited or self._men(FACTION, "centre") == 0
        if self._sprung:
            return Move(target=self._nearest(me)[0])
        if wing != "centre":
            return self._wait(wing)
        near, gap = self._nearest(me)
        if self._bait_left is None:
            if gap > BAIT_GAP_M:
                return Move(spot=self._at(PLAYER, near))
            self._bait_left = self._now + BAIT_STAYS_S
        return Move(spot=me if self._now < self._bait_left else self._posts[wing])

    def _reserve(self, wing: str) -> Move:
        """The centre stays back, then goes for whoever is weakest."""
        if wing != "centre":
            return Move(target=wing)
        if self._first_blood is None or self._now < self._first_blood + RESERVE_WAITS_S:
            return self._wait(wing)
        if self._men(PLAYER, self._weakest) == 0 if self._weakest else True:
            self._weakest = min(self._living(PLAYER), key=lambda w: self._men(PLAYER, w))
        inside = BESIDE[1] if self._weakest == WINGS[0] else BESIDE[0]
        return Move(target=self._weakest, side=inside)


def thirds(env: OpenFieldParallelEnv) -> dict[str, list[int]]:
    """The player's Cohorts as he sees them: left, centre and right."""
    cohorts = [u for u in env.units if u.echelon == core.Echelon.Cohort and u.faction_id == PLAYER]
    cohorts.sort(key=lambda u: -u.y)
    size = len(cohorts) // len(WINGS)
    return {w: [u.id for u in cohorts[i * size : (i + 1) * size]] for i, w in enumerate(WINGS)}


@dataclass(frozen=True)
class Plan:
    title: str  # shown to the player once it's over
    move: Callable[[ScriptedEnemy, str], Move]


PLANS = {
    "gang_up": Plan("two wings against your centre", ScriptedEnemy._gang_up),
    "dig_in": Plan("dig in on the hill and let you come", ScriptedEnemy._dig_in),
    "pincers": Plan("both wings round your ends", ScriptedEnemy._pincers),
    "heavy_wing": Plan("everything against one of your wings", ScriptedEnemy._heavy_wing),
    "bait": Plan("draw you out, then close in", ScriptedEnemy._bait),
    "reserve": Plan("keep a reserve for your weakest wing", ScriptedEnemy._reserve),
}
