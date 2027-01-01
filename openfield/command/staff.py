"""The player's staff: sends riders, asks officers, turns answers into orders.

Timing rule, for orders and reports alike: a model starts thinking when the
rider *leaves*, and its answer takes effect when the rider *arrives* or when
the model finishes, whichever is later. Riding time hides thinking time.

`wait_for_model` picks what happens when the model is the slower of the two:
- False (live game): the battle carries on and the officer acts late.
- True (training, tests): the simulation waits, so the same answers always
  produce the same battle however fast the hardware is.
"""

from __future__ import annotations

import json
import math
from concurrent.futures import Future
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from openfield import _openfield_core as core
from openfield.agents import make_agent_id
from openfield.command import centurion
from openfield.command.backends import Answer, Backend
from openfield.command.battlefield import (
    DIRECTIONS,
    Battlefield,
    direction,
    distance,
    offset_name,
    split_offset,
    step_from,
)
from openfield.command.officer import (
    ARRIVED,
    BESIDE,
    FIGHTING,
    HERE,
    HOLD_HERE,
    NOTHING,
    TIMERS,
    WINGS,
    Decision,
    DecisionRequest,
    Force,
    Officer,
    Situation,
    Trigger,
    addressed_wings,
    build_request,
    force_name,
    in_words,
    is_at_enemy,
    is_friend,
    parse_decision,
    sensible,
)
from openfield.env import OpenFieldParallelEnv

RIDER_SPEED = 8.0  # m/s, a canter
REACTION_S = 3.0  # an officer noticing something himself, no rider involved
CONTACT_M = 60.0
# "left_of_enemy_centre" is this far out from him: beyond the reach of his
# Centurions (line_centurion.FIGHT_M), close enough to charge.
SETTLE_M = 70.0  # this near an enemy, the ground beside him stops moving with him
FLANK_OUT_M = 45.0
AT_ENEMY_M = 14.0
BESIDE_M = 35.0  # room for one Cohort in the line: wings sharing a place stand this far apart
CROWDED_M = 25.0  # a spot this close to a friend is taken
ARRIVED_M = 8.0


@dataclass(frozen=True)
class Room:
    """Distances that depend on how big a force one officer has."""

    beside: float  # friends sharing a place stand this far apart
    crowded: float  # a spot this close to a friend is taken
    flank: float  # how far out from an enemy's middle the ground beside him is


WING_ROOM = Room(BESIDE_M, CROWDED_M, FLANK_OUT_M)
CENTURY_ROOM = Room(17.0, 12.0, 26.0)  # just outside line_centurion.FIGHT_M

WAKE_GAP_S = 10.0  # an officer's own alarms never ring sooner than this after he decides
ALREADY_THERE_WAKE = "after_30_seconds"
FIGHTING_SHARE = 0.05  # of a wing's men in melee, for friends to call it fighting
PURSUE_M = 120.0  # fleeing men further off than this, or off the field, have got away
NEAREST_RUNNERS = 10  # a pursuit heads for the middle of this many
RUNS_M = 80.0  # an officer sees men running away this near
RUNS_SHARE = 1 / 3  # ...once this much of their wing is
BLOWS_S = 6.0  # two units who struck each other this lately are fighting
LOSS_STEPS = (0.75, 0.5, 0.3)  # fractions of starting strength worth a rethink


@dataclass(frozen=True)
class Report:
    """What the General knows of a wing: how it stood at `time`."""

    time: float
    force: Force
    doing: str
    action: str
    target: tuple[float, float] | None


@dataclass
class Rider:
    """`wing` is who the rider is going to, or coming from. One with a report
    follows the General wherever he has ridden, so `arrives_at` can change."""

    wing: str
    text: str
    left_at: float
    arrives_at: float
    outbound: bool
    start: tuple[float, float]
    position: tuple[float, float]
    action: str = ""  # with a report: the decision it describes
    news: Report | None = None  # with a report: how the wing stood when he left
    moved_at: float = 0.0
    unasked: bool = False  # with a report: he acted without an order
    obeys: bool = True
    changed: bool = True  # with a report: he does something new
    line: int = -1  # which line of the log the order was, for a tick beside it

    @property
    def confirms(self) -> bool:
        """Nothing but a yes to an order."""
        return not self.outbound and not self.unasked and self.obeys and not self.text


@dataclass
class _Thought:
    sequence: int
    trigger: Trigger
    request: DecisionRequest
    answer: Future[Answer]
    due: float
    line: int = -1  # of the log, if it was the General's own order
    facts: tuple[str, ...] = ()  # what the General must hear with the answer


@dataclass
class _Post:
    """One officer's running state."""

    officer: Officer
    agent: str
    unit_id: int
    decision: Decision = HOLD_HERE
    stands_at: tuple[float, float] | None = None  # where he was when he began to hold
    flank_spot: tuple[float, float] | None = None  # settled once he's near the enemy
    target_facing: float = 0.0
    decided_at: float = 0.0
    order_sequence: int = -1  # the newest order from the General he has acted on
    slot: int = 0  # place in line at a shared destination: 0 on it, +1 next on the left, ...
    last_order: str = ""
    thoughts: list[_Thought] = field(default_factory=list)
    applied_sequence: int = -1
    in_contact: bool = False
    free: bool = True  # nobody has come to blows with him since he last decided
    seen_running: set[str] = field(default_factory=set)  # enemy wings he's been asked about
    loss_steps_seen: int = 0
    kills: int = 0
    losses: int = 0
    open_record: dict[str, Any] | None = None
    last_report: Report | None = None


@dataclass(frozen=True)
class LogLine:
    time: float
    speaker: str
    report: str
    action: str = ""  # what an officer actually decided, e.g. "attack enemy_left"

    @property
    def text(self) -> str:
        return f"{self.report} [{self.action}]" if self.action else self.report


class CommandStaff:
    superior = "the General"  # who the officers answer to, in their prompts

    def __init__(
        self,
        env: OpenFieldParallelEnv,
        battlefield: Battlefield,
        officers: tuple[Officer, ...],
        backend: Backend,
        faction: int = 0,
        wait_for_model: bool = False,
        record_to: Path | None = None,
        planning: bool = False,
    ) -> None:
        """While `planning`, the officers stand beside the General: orders and
        answers need no rider."""
        self.env = env
        self.battlefield = battlefield
        self.backend = backend
        self.wait_for_model = wait_for_model
        self.record_to = record_to
        self.facing = 0.0 if faction == 0 else math.pi
        names = tuple(o.wing for o in officers)
        self.own_ids = wing_units(env, faction, names)
        self.enemy_ids = wing_units(env, 1 - faction, names)
        self.room = WING_ROOM if officers[0].unit == "wing" else CENTURY_ROOM
        self.posts = [
            _Post(o, make_agent_id(core.Echelon.Cohort, faction, i), self.own_ids[o.wing])
            for o in officers
            for i in [_cohort_index(env, faction, self.own_ids[o.wing])]
        ]
        self.planning = planning
        self.general = battlefield.headquarters
        self.riders: list[Rider] = []
        self.log: list[LogLine] = []
        self.confirmed: list[tuple[int, str]] = []  # (line of `log`, who said yes to it)
        self._sequence = 0
        self._blows: dict[tuple[int, int], float] = {}  # (striker, struck) -> when last
        for post in self.posts:
            post.last_report = self._report_on(post)

    @property
    def now(self) -> float:
        return self.env.world.tick * self.env.dt

    # -- the player's side ---------------------------------------------------

    def ride_to(self, x: float, y: float) -> None:
        """The General is here now. Riders leave from him and look for him."""
        least_x, most_x, least_y, most_y = self.battlefield.bounds
        self.general = (min(max(x, least_x), most_x), min(max(y, least_y), most_y))

    def in_sight(self, position: tuple[float, float], margin: float = 0.0) -> bool:
        """Can the General see this spot, or could he from `margin` metres nearer?"""
        return distance(self.general, position) <= self.battlefield.sight + margin

    def known(self, post: _Post) -> Report:
        """What the General knows of a wing: what he sees, or was last told."""
        if self.planning or self.in_sight(self.env.fighting_position(post.unit_id)):
            post.last_report = self._report_on(post)
        return post.last_report

    def _report_on(self, post: _Post) -> Report:
        return Report(
            self.now,
            self._force("", post.unit_id),
            self._busy_with(post),
            post.decision.action,
            self.standing_at(post),
        )

    def send_order(self, text: str) -> None:
        line = len(self.log)
        self.log.append(LogLine(self.now, "You", text))
        wings = addressed_wings(text, tuple(p.officer for p in self.posts))
        for post in self.posts:
            if post.officer.wing not in wings:
                continue
            if self._force("", post.unit_id).men == 0:
                self.log.append(
                    LogLine(
                        self.now,
                        "Staff",
                        f"The {post.officer.label.replace('_', ' ')} is gone, General.",
                    )
                )
                continue
            self._send_to(post, text, line)

    def _send_to(self, post: _Post, text: str, line: int = -1) -> None:
        """An order leaves for this officer, who starts thinking at once (see above)."""
        arrives, start = self.now + self._ride_time(post), self._superior_at()
        self.riders.append(
            Rider(
                post.officer.wing,
                text,
                self.now,
                arrives,
                outbound=True,
                start=start,
                position=start,
            )
        )
        self._think(post, Trigger.ORDER, text, arrives, line=line)

    def _superior_at(self) -> tuple[float, float]:
        """Where the officers' orders come from and their reports go."""
        return self.general

    # -- once per env step ---------------------------------------------------

    def orders(self) -> dict[str, dict[str, Any]]:
        """This step's action for each officer's Cohort."""
        self._notice_events()
        for post in self.posts:
            self._apply_ready(post)
        self._deliver_reports()
        return {post.agent: self._to_action(post) for post in self.posts}

    def observe_combat(self) -> None:
        """Call after env.step(): credits kills and losses to whoever is in command."""
        by_unit = {post.unit_id: post for post in self.posts}
        sides = {*self.own_ids.values(), *self.enemy_ids.values()}
        for event in self.env.last_step_events:
            if not event.was_pilum:
                pair = (self.env.chain_of(event.attacker), self.env.chain_of(event.defender))
                striker, struck = (next((u for u in c if u in sides), None) for c in pair)
                if striker is not None and struck is not None:
                    self._blows[striker, struck] = self.now
            if not event.was_kill:
                continue
            for unit_id in self.env.chain_of(event.attacker):
                if unit_id in by_unit:
                    by_unit[unit_id].kills += 1
            for unit_id in self.env.chain_of(event.defender):
                if unit_id in by_unit:
                    by_unit[unit_id].losses += 1

    def finish(self) -> None:
        for post in self.posts:
            self._close_record(post)

    # -- thinking ------------------------------------------------------------

    def situation(self, post: _Post) -> Situation:
        """Everything this officer knows. Limited vision goes here."""
        own = self._force(post.officer.label, post.unit_id, post.officer.name)
        return Situation(
            facing=self.facing,
            own=self._engaged(own, post.unit_id),
            friends=tuple(self._friend(p) for p in self.posts if p is not post),
            enemies=tuple(
                self._engaged(self._enemy(wing, post), unit_id)
                for wing, unit_id in self.enemy_ids.items()
            ),
        )

    def _friend(self, post: _Post) -> Force:
        force = self._force(
            post.officer.label,
            post.unit_id,
            post.officer.name,
            post.decision.order,
            self.is_fighting(post),
        )
        return self._engaged(force, post.unit_id)

    def _engaged(self, force: Force, unit_id: int) -> Force:
        """With the way his men look, and who he is exchanging blows with."""
        table = self.env.soldier_table
        men = np.isin(table[:, 5], self._centuries(unit_id))
        men &= table[:, 2] < int(core.SoldierState.Routing)
        looks = table[men, 6]
        facing = math.atan2(np.sin(looks).sum(), np.cos(looks).sum()) if len(looks) else 0.0
        return replace(force, facing=facing, foes=self._foes(unit_id))

    def _foes(self, unit_id: int) -> tuple[str, ...]:
        names = {p.unit_id: p.officer.name for p in self.posts}
        names |= {unit: f"enemy_{wing}" for wing, unit in self.enemy_ids.items()}
        lately = [pair for pair, when in self._blows.items() if self.now - when <= BLOWS_S]
        foes = {a if b == unit_id else b for a, b in lately if unit_id in (a, b)}
        return tuple(names[u] for u in sorted(foes) if self._force("", u).men > 0)

    def _caught(self, post: _Post) -> str:
        """Who has stopped a centurion on his way to something else, in words."""
        action, place = post.decision.action, post.decision.place
        if post.officer.unit != "century" or not post.free or action == "hold":
            return ""
        foes = self._foes(post.unit_id)
        if not foes or self._arrived(post) or (action in ("attack", "pursue") and place in foes):
            return ""
        men = sum(self._force("", self.enemy_ids[f.removeprefix("enemy_")]).men for f in foes)
        mine = self._force("", post.unit_id).men
        return f"{' and '.join(foes)}, {men} men, against your {mine}"

    def _enemy(self, wing: str, post: _Post) -> Force:
        force = self._force(f"enemy_{wing}", self.enemy_ids[wing])
        runners = self._runners(wing, post)
        if force.men == 0 and len(runners):
            x, y = runners[:NEAREST_RUNNERS].mean(axis=0)
            force = replace(force, x=float(x), y=float(y))
        return replace(force, running=len(runners))

    def _centuries(self, unit_id: int) -> list[int]:
        """The units its soldiers belong to: itself, if it's a Century."""
        return list(self.env.units[unit_id].children) or [unit_id]

    def _runners(self, wing: str, post: _Post) -> np.ndarray:
        """Where this enemy wing's fleeing men are, nearest to him first. Only
        those on the field and near enough to catch."""
        table = self.env.soldier_table
        theirs = np.isin(table[:, 5], self._centuries(self.enemy_ids[wing]))
        spots = table[theirs & (table[:, 2] == int(core.SoldierState.Routing)), :2]
        least_x, most_x, least_y, most_y = self.battlefield.bounds
        x, y = spots[:, 0], spots[:, 1]
        spots = spots[(x > least_x) & (x < most_x) & (y > least_y) & (y < most_y)]
        away = np.hypot(*(spots - self.env.fighting_position(post.unit_id)).T)
        order = np.argsort(away, kind="stable")
        return spots[order[away[order] < PURSUE_M]]

    def _newly_running(self, post: _Post) -> str:
        """The nearest enemy wing breaking near him that he hasn't been asked about
        yet, in words."""
        here = self.env.fighting_position(post.unit_id)
        breaking = []
        for wing in self.enemy_ids:
            runners = self._runners(wing, post)
            if wing in post.seen_running or not len(runners):
                continue
            men = self._force("", self.enemy_ids[wing]).men
            gap = distance(here, tuple(runners[0]))
            if gap < RUNS_M and len(runners) >= RUNS_SHARE * (men + len(runners)):
                where = direction(here, tuple(runners[0]), self.facing)
                breaking.append(
                    (gap, wing, f"{len(runners)} men of enemy_{wing}, {gap:.0f} m {where}")
                )
        if not breaking:
            return ""
        _gap, wing, words = min(breaking)
        post.seen_running.add(wing)
        return f"{words}. You can pursue enemy_{wing}, or let them go and carry on"

    def strength(self, unit_id: int) -> Force:
        return self._force("", unit_id)

    def _force(
        self,
        label: str,
        unit_id: int,
        commander: str = "",
        doing: str = "",
        fighting: bool = False,
    ) -> Force:
        stats = self.env.unit_stats(unit_id)
        x, y = self.env.fighting_position(unit_id)
        living = max(stats.alive, 1)
        return Force(
            label,
            x,
            y,
            stats.alive - stats.routing,
            stats.total,
            stats.morale_sum / living,
            stats.fatigue_sum / living,
            commander,
            doing,
            fighting,
        )

    def is_fighting(self, post: _Post) -> bool:
        """Swords out, not just javelins or an enemy in sight."""
        table = self.env.soldier_table
        mine = np.isin(table[:, 5], self._centuries(post.unit_id))
        in_melee = np.count_nonzero(mine & (table[:, 2] == int(core.SoldierState.Melee)))
        return bool(in_melee > FIGHTING_SHARE * np.count_nonzero(mine))

    def _think(
        self,
        post: _Post,
        trigger: Trigger,
        order_text: str,
        due: float,
        happened: str = "",
        line: int = -1,
    ) -> None:
        asked = (
            post.officer,
            tuple(p.officer for p in self.posts),
            trigger,
            order_text,
            post.decision,
            self.battlefield,
            self.situation(post),
            happened,
        )
        if post.officer.unit == "century":
            request = centurion.build_request(*asked, self.superior)
        else:
            request = build_request(*asked)
        answer = self.backend.submit(request)
        post.thoughts.append(_Thought(self._sequence, trigger, request, answer, due, line))
        self._sequence += 1

    def _notice_events(self) -> None:
        for post in self.posts:
            own = self._force("", post.unit_id)
            if own.men == 0:
                continue
            enemies = [self._force("", uid) for uid in self.enemy_ids.values()]
            near = any(e.men and distance(own.position, e.position) < CONTACT_M for e in enemies)
            steps = sum(own.men / own.total < step for step in LOSS_STEPS)
            trigger, happened = None, ""
            if steps > post.loss_steps_seen:
                trigger = Trigger.LOSSES
            elif near and not post.in_contact:
                trigger = Trigger.CONTACT
            elif self._target_gone(post):
                chasing = post.decision.action == "pursue"
                trigger = Trigger.CHASE_OVER if chasing else Trigger.TARGET_GONE
            elif happened := self._awaited(post):
                trigger = Trigger.AWAITED
            thinking = any(t.trigger is not Trigger.ORDER for t in post.thoughts)
            if trigger is None and not thinking and (happened := self._caught(post)):
                trigger = Trigger.CAUGHT
            if trigger is None and not thinking and (happened := self._newly_running(post)):
                trigger = Trigger.ENEMY_RUNS
            post.free = post.free and trigger is not Trigger.CAUGHT
            post.in_contact = near
            post.loss_steps_seen = max(post.loss_steps_seen, steps)
            if trigger is not None and not thinking:
                self._think(post, trigger, post.last_order, self.now + REACTION_S, happened)

    def _arrived(self, post: _Post) -> bool:
        spot = self.standing_at(post)
        reach = AT_ENEMY_M if is_at_enemy(post.decision.place) else ARRIVED_M
        return spot is not None and distance(self.env.fighting_position(post.unit_id), spot) < reach

    def _target_gone(self, post: _Post) -> bool:
        place = post.decision.place
        if not is_at_enemy(place) or self.now - post.decided_at < WAKE_GAP_S:
            return False
        wing = place.rsplit("_", 1)[1]
        if post.decision.action == "pursue":
            return len(self._runners(wing, post)) == 0
        return self._force("", self.enemy_ids[wing]).men == 0

    def _awaited(self, post: _Post) -> str:
        """What he asked to be woken for, in words, once it has happened."""
        wake, waited = post.decision.wake, self.now - post.decided_at
        if wake == NOTHING or waited < WAKE_GAP_S:
            return ""
        if wake in TIMERS:
            return f"{TIMERS[wake]:.0f} seconds have passed" if waited >= TIMERS[wake] else ""
        if wake == ARRIVED:
            return f"you have arrived at {post.decision.place}" if self._arrived(post) else ""
        friend = next(p for p in self.posts if f"{p.officer.label}{FIGHTING}" == wake)
        return f"{friend.officer.name} is now fighting" if self.is_fighting(friend) else ""

    def _apply_ready(self, post: _Post) -> None:
        for thought in list(post.thoughts):
            if self.now < thought.due or not (self.wait_for_model or thought.answer.done()):
                continue
            if thought not in post.thoughts:
                continue  # dropped just now, by the order below
            post.thoughts.remove(thought)
            if thought.trigger is Trigger.ORDER:
                # Only a newer order beats an order. Whatever he was mulling
                # over by himself was thought before he knew of it: drop that.
                if thought.sequence < post.order_sequence:
                    continue
                post.order_sequence = thought.sequence
                post.thoughts = [t for t in post.thoughts if t.trigger is Trigger.ORDER]
            elif thought.sequence < post.applied_sequence:
                continue
            post.applied_sequence = max(post.applied_sequence, thought.sequence)
            self._apply(post, thought)

    def _apply(self, post: _Post, thought: _Thought) -> None:
        if thought.trigger is Trigger.ORDER:
            post.last_order = thought.request.order_text
        try:
            raw, model = thought.answer.result()
            places = thought.request.schema["properties"]["place"]["enum"]
            if post.officer.unit == "century":
                decision = self._fixed(post, centurion.parse(raw, places))
            else:
                decision = parse_decision(raw, places)
            # Checked against where everyone is now, not when he was asked.
            decision = sensible(
                decision,
                self.battlefield,
                self.situation(post),
                post.last_order,
                self.locate(decision.place) if decision.place != HERE else None,
            )
        except (OSError, ValueError, KeyError) as error:
            # A dead server or a garbled answer: he keeps doing what he was
            # doing, and the player is told why nothing happened.
            post.decided_at = self.now  # his alarm may ring again, but not at once
            self.log.append(LogLine(self.now, post.officer.name, f"[no answer: {error}]"))
            return
        self._close_record(post)
        post.open_record = {
            "time": self.now,
            "officer": post.officer.name,
            "model": model,
            "trigger": thought.trigger.name,
            "messages": list(thought.request.messages),
            "answer": raw,
            "decision": asdict(decision),
        }
        post.kills = post.losses = 0
        if decision.place != post.decision.place:
            post.slot = self._free_slot(post, decision.place)
        changed = decision.order != post.decision.order
        post.decided_at = self.now
        if decision.place != post.decision.place:
            post.flank_spot = None
        post.decision = decision
        post.free = not self._foes(post.unit_id)
        if decision.wake == ARRIVED and (
            decision.action in ("attack", "pursue") or decision.place == HERE
        ):
            post.decision = replace(decision, wake=NOTHING)  # he isn't going anywhere
        elif decision.wake == ARRIVED and self._arrived(post):
            post.decision = replace(decision, wake=ALREADY_THERE_WAKE)  # or it'd ring forever
        post.target_facing = self._facing_at(post)
        by_order = thought.trigger is Trigger.ORDER
        quiet = (Trigger.AWAITED, Trigger.ENEMY_RUNS)
        has_news = (
            decision.report if post.officer.unit == "century" else thought.trigger not in quiet
        )
        if not by_order and not changed and not has_news:
            return  # carrying on as before is nothing to send a rider about
        here = self.env.fighting_position(post.unit_id)
        self.riders.append(
            Rider(
                post.officer.wing,
                decision.report,
                self.now,
                self.now + self._ride_time(post),
                outbound=False,
                start=here,
                position=here,
                action=self._in_words(decision),
                news=self._report_on(post),
                moved_at=self.now,
                unasked=not by_order,
                obeys=decision.obeys,
                changed=changed,
                line=thought.line,
            )
        )

    def _fixed(self, post: _Post, decision: Decision) -> Decision:
        """A spot measured from where he is now mustn't move along with him."""
        offset = split_offset(decision.place)
        if offset is None or offset[2] != HERE:
            return decision
        x, y = self.env.fighting_position(post.unit_id)
        return replace(decision, place=offset_name(*offset[:2], f"({x:.0f},{y:.0f})"))

    def _close_record(self, post: _Post) -> None:
        """One training example: what he was told, what he answered, and what
        it led to before his next decision."""
        if post.open_record is None:
            return
        record = (
            {"type": "decision"}
            | post.open_record
            | {
                "until": self.now,
                "kills": post.kills,
                "losses": post.losses,
            }
        )
        post.open_record = None
        if self.record_to is not None:
            with self.record_to.open("a") as file:
                file.write(json.dumps(record) + "\n")

    def _deliver_reports(self) -> None:
        for rider in self.riders:
            self._ride(rider)
        arrived = [r for r in self.riders if r.arrives_at <= self.now]
        self.riders = [r for r in self.riders if r.arrives_at > self.now]
        for rider in arrived:
            if not rider.outbound:
                self._hear(rider)

    def _hear(self, rider: Rider) -> None:
        """A report has arrived."""
        post = self._post_of(rider.wing)
        if rider.confirms:
            self.confirmed.append((rider.line, post.officer.name))
        else:
            self.log.append(LogLine(self.now, post.officer.name, rider.text, rider.action))
        if rider.news.time >= post.last_report.time:  # he may have seen for himself
            post.last_report = rider.news

    def _post_of(self, wing: str) -> _Post:
        return next(p for p in self.posts if p.officer.wing == wing)

    def _goal(self, rider: Rider) -> tuple[float, float]:
        """Whoever he is riding to, where that man is now."""
        if rider.outbound:
            return self.env.fighting_position(self.own_ids[rider.wing])
        return self._superior_at()

    def _ride(self, rider: Rider) -> None:
        """Move a rider up to now. An order's arrival was fixed when it left,
        because the officer's answer is timed by it; a report chases its receiver."""
        goal = self._goal(rider)
        if rider.outbound:
            ride = max(rider.arrives_at - rider.left_at, 1e-6)
            rider.position = _between(rider.start, goal, (self.now - rider.left_at) / ride)
            return
        if self.planning:
            rider.arrives_at = self.now
            return
        left = distance(rider.position, goal)
        ridden = RIDER_SPEED * (self.now - rider.moved_at)
        rider.position = _between(rider.position, goal, ridden / max(left, 1e-6))
        rider.moved_at = self.now
        rider.arrives_at = self.now + max(0.0, left - ridden) / RIDER_SPEED

    # -- decisions to coordinates --------------------------------------------

    def _ride_time(self, post: _Post) -> float:
        if self.planning:
            return 0.0
        here = self.env.fighting_position(post.unit_id)
        return distance(self._superior_at(), here) / RIDER_SPEED

    def locate(self, place: str) -> tuple[float, float] | None:
        """A named place's position *now*: "enemy_left" keeps moving, which is
        why decisions store the name and never the coordinates."""
        fixed = self.battlefield.place(place)
        if fixed is not None:
            return fixed.x, fixed.y
        if place.startswith("("):
            x, y = map(float, place.strip("()").split(","))
            return x, y
        if offset := split_offset(place):
            metres, way, anchor = offset
            origin = self.locate(anchor)
            return step_from(origin, metres, way, self.facing) if origin else None
        for side in BESIDE:
            if place.startswith(side):
                enemy = self.locate(place.removeprefix(side))
                return beside(enemy, self.facing, side, self.room.flank) if enemy else None
        side, wing = (
            (self.enemy_ids, place.removeprefix("enemy_"))
            if place.startswith("enemy_")
            else (self.own_ids, force_name(place))
        )
        return self.env.fighting_position(side[wing]) if wing in side else None

    def _target(self, post: _Post) -> tuple[float, float] | None:
        """Where his decision sends him. The ground beside an enemy moves with
        that enemy, but only until he's near: beside someone who is chasing you,
        it would stay out of reach for ever."""
        place = post.decision.place
        if post.decision.action == "pursue":
            runners = self._runners(place.rsplit("_", 1)[1], post)[:NEAREST_RUNNERS]
            return tuple(map(float, runners.mean(axis=0))) if len(runners) else None
        spot = self.locate(place) if place != HERE else None
        beside_enemy = place.startswith(BESIDE) or (split_offset(place) and is_at_enemy(place))
        if spot is None or not beside_enemy:
            return spot
        if post.flank_spot is None:
            enemy = self.locate(place.split("_of_", 1)[1])
            if distance(self.env.fighting_position(post.unit_id), enemy) > SETTLE_M:
                return spot
            post.flank_spot = spot
        return post.flank_spot

    def _facing_at(self, post: _Post) -> float:
        """Face the nearest living enemy from where he's going, or whatever he chose."""
        if post.decision.face in DIRECTIONS:
            return self.facing + math.radians(DIRECTIONS[post.decision.face])
        here = self.env.fighting_position(post.unit_id)
        target = self.locate(post.decision.place)
        if post.decision.action == "pursue" and (runners := self._target(post)):
            return math.atan2(runners[1] - here[1], runners[0] - here[0])
        if target is None:
            target = here
        enemies = [self._force("", uid) for uid in self.enemy_ids.values()]
        living = [e.position for e in enemies if e.men > 0]
        if not living:
            return self.facing
        chosen = self.enemy_ids.get(post.decision.face.removeprefix("enemy_"))
        if chosen is not None and self._force("", chosen).men > 0:
            living = [self.env.fighting_position(chosen)]
        x, y = min(living, key=lambda position: distance(target, position))
        if distance(target, (x, y)) < 5.0:  # already on top of it; bearing means nothing
            target = self.env.fighting_position(post.unit_id)
        return math.atan2(y - target[1], x - target[0])

    def _in_line(self, centre: tuple[float, float], slot: int) -> tuple[float, float]:
        """The spot `slot` places to the left of `centre` in the battle line."""
        shift = self.room.beside * slot
        return (
            centre[0] - shift * math.sin(self.facing),
            centre[1] + shift * math.cos(self.facing),
        )

    def _free_slot(self, post: _Post, place: str) -> int:
        """Where to stand so that wings sent to one place line up instead of
        piling onto the same spot. Whoever got there first keeps his ground;
        later ones stand as close as they can, with left still on the left.
        Attacks aren't spread: closing in on one enemy is the point.
        """
        centre = self.locate(place)
        if centre is None or is_at_enemy(place):
            return 0
        friends = [p for p in self.posts if p is not post and self._force("", p.unit_id).men > 0]

        def taken(slot: int) -> bool:
            spot = self._in_line(centre, slot)
            return any(
                (f.decision.place, f.slot) == (place, slot)
                or distance(self._destination(f), spot) < self.room.crowded
                for f in friends
            )

        joins = is_friend(place) and not split_offset(place)
        if not friends or (not joins and not taken(0)):
            return 0
        holder = min(friends, key=lambda f: distance(self._destination(f), centre))
        proper_side = 1 if self.posts.index(post) < self.posts.index(holder) else -1
        beside = [slot for slot in (1, -1, 2, -2, 3, -3) if not taken(slot)]
        return min(beside, key=lambda slot: (abs(slot), slot * proper_side < 0))

    def doing(self, post: _Post) -> str:
        """What an officer is up to, in a few words for the player."""
        return self._busy_with(post) + self._rider_note(post)

    def _busy_with(self, post: _Post) -> str:
        if any(t.due <= self.now for t in post.thoughts):
            return "Deciding"
        words = in_words(post.decision.order)
        return "Holding" if words == "hold here" else words.capitalize()

    def _rider_note(self, post: _Post) -> str:
        sent = any(r.outbound and r.wing == post.officer.wing for r in self.riders)
        return ", rider on the way" if sent else ""

    def last_doing(self, post: _Post) -> str:
        """As doing(), but only as far as the General knows."""
        return self.known(post).doing + self._rider_note(post)

    def standing_at(self, post: _Post) -> tuple[float, float] | None:
        """The spot his current decision takes him to, for drawing."""
        target = self._target(post)
        if target is None:
            return None
        if is_at_enemy(post.decision.place):
            return target
        return self._in_line(target, post.slot)

    def _in_words(self, decision: Decision) -> str:
        """For the player: "move left of enemy centre, until Titus is fighting"."""
        words = in_words(decision.order)
        if decision.wake in TIMERS:
            return f"{words} for {TIMERS[decision.wake]:.0f} seconds"
        for post in self.posts:
            if decision.wake == f"{post.officer.label}{FIGHTING}":
                return f"{words} until {post.officer.name} is fighting"
        return words

    def _destination(self, post: _Post) -> tuple[float, float]:
        """Where a wing will end up, as far as anyone can say."""
        place = post.decision.place
        anchor = centurion.anchor(place)
        if self.battlefield.place(anchor) is None and not anchor.startswith("("):
            return self.env.fighting_position(post.unit_id)
        return self._in_line(self.locate(place), post.slot)

    def _front_of(self, post: _Post) -> tuple[float, float]:
        """The middle of his front rank. Orders place the front rank, so sending
        a block to its own middle would march it backwards by half its depth."""
        x, y = self.env.fighting_position(post.unit_id)
        force = self._force("", post.unit_id)
        century = next(u for u in self.env.units if u.parent == post.unit_id)
        formation = self.env.world.unit(century.id).formation
        ranks_left = math.ceil(formation.ranks * force.men / max(1, force.total))
        depth = max(0, ranks_left - 1) * formation.rank_spacing / 2
        facing = post.target_facing
        return x + depth * math.cos(facing), y + depth * math.sin(facing)

    def _to_action(self, post: _Post) -> dict[str, Any]:
        """`hold` at a named place means the same as `move` there."""
        action, place = post.decision.action, post.decision.place
        target = self._target(post)
        if target is not None and not is_at_enemy(place):
            target = self._in_line(target, post.slot)
            # Joining a friend: stop once beside him, or two wings joining
            # each other would chase one another across the field.
            if is_friend(place) and (
                distance(self.env.fighting_position(post.unit_id), target) < ARRIVED_M
            ):
                target = None
        if target is None:
            # A fixed spot, not "wherever you are now", or a pressed line drifts.
            post.stands_at = post.stands_at or self._front_of(post)
            return cohort_action(core.OrderType.MoveTo, post.stands_at, post.target_facing)
        post.stands_at = None
        if action == "pursue":
            facing = self._facing_at(post)
            return cohort_action(core.OrderType.Engage, target, facing, aggression=1.0)
        if action == "attack":
            order_type = core.OrderType.Engage
        elif action == "retreat":
            order_type = core.OrderType.Retreat
        else:
            order_type = core.OrderType.MoveTo
        return cohort_action(order_type, target, post.target_facing)


def _between(a: tuple[float, float], b: tuple[float, float], share: float) -> tuple[float, float]:
    share = min(max(share, 0.0), 1.0)
    return a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share


def beside(
    enemy: tuple[float, float], facing: float, side: str, away: float = FLANK_OUT_M
) -> tuple[float, float]:
    """The ground to one side (see BESIDE) of an enemy, for an army facing `facing`."""
    out = away if side == BESIDE[0] else -away
    return enemy[0] - out * math.sin(facing), enemy[1] + out * math.cos(facing)


def cohort_action(
    order_type: core.OrderType,
    target: tuple[float, float],
    facing: float,
    aggression: float = 0.6,
) -> dict[str, Any]:
    """An env action for a Cohort agent (spaces.unit_order_space)."""
    return {
        "order_type": int(order_type),
        "target_position": np.array(target, dtype=np.float32),
        "target_facing": np.array([facing], dtype=np.float32),
        "formation_type": int(core.FormationType.Line),
        "engage_target": 0,
        "aggression": np.array([aggression], dtype=np.float32),
    }


def wing_units(
    env: OpenFieldParallelEnv, faction: int, names: tuple[str, ...] = WINGS
) -> dict[str, int]:
    """Name -> unit id, left to right as the *player* sees the field (+y is left),
    for either side: its Cohorts, or its Centuries if that's how many names there are."""
    for echelon in (core.Echelon.Cohort, core.Echelon.Century):
        units = [u for u in env.units if u.echelon == echelon and u.faction_id == faction]
        if len(units) == len(names):
            units.sort(key=lambda u: -u.y)
            return {name: unit.id for name, unit in zip(names, units, strict=True)}
    raise ValueError(f"side {faction} has neither {len(names)} cohorts nor {len(names)} centuries")


def _cohort_index(env: OpenFieldParallelEnv, faction: int, unit_id: int) -> int:
    ids = [u.id for u in env.units if u.echelon == core.Echelon.Cohort and u.faction_id == faction]
    return ids.index(unit_id)
