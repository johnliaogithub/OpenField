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
import re
from concurrent.futures import Future
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from openfield import _openfield_core as core
from openfield.agents import make_agent_id
from openfield.command.backends import Backend
from openfield.command.battlefield import Battlefield, distance
from openfield.command.officer import (
    HERE,
    HOLD_HERE,
    WINGS,
    Decision,
    DecisionRequest,
    Force,
    Officer,
    Situation,
    Trigger,
    build_request,
    parse_decision,
)
from openfield.env import OpenFieldParallelEnv

RIDER_SPEED = 8.0  # m/s, a canter
REACTION_S = 3.0  # an officer noticing something himself, no rider involved
CONTACT_M = 60.0
LOSS_STEPS = (0.75, 0.5, 0.3)  # fractions of starting strength worth a rethink


@dataclass
class Rider:
    """`wing` is who the rider is going to, or coming from."""

    wing: str
    text: str
    left_at: float
    arrives_at: float
    outbound: bool


@dataclass
class _Thought:
    sequence: int
    trigger: Trigger
    request: DecisionRequest
    answer: Future[str]
    due: float


@dataclass
class _Post:
    """One officer's running state."""

    officer: Officer
    agent: str
    unit_id: int
    decision: Decision = HOLD_HERE
    target_facing: float = 0.0
    last_order: str = ""
    thoughts: list[_Thought] = field(default_factory=list)
    applied_sequence: int = -1
    in_contact: bool = False
    loss_steps_seen: int = 0
    kills: int = 0
    losses: int = 0
    open_record: dict[str, Any] | None = None


@dataclass(frozen=True)
class LogLine:
    time: float
    speaker: str
    text: str


def addressed_wings(text: str, officers: tuple[Officer, ...]) -> list[str]:
    """Who a rider is sent to: every officer the order names, or all of them
    if it names nobody. Someone who is only being helped ("Gaius, support
    Titus") gets no rider. It's a rough sort -- each officer still judges for
    himself which part of the order is his."""
    lowered = text.lower().replace("center", "centre")
    if re.search(r"\b(all|everyone|everybody|whole army)\b", lowered):
        return [o.wing for o in officers]
    who = "|".join(name for o in officers for name in (o.wing, o.name.lower()))
    helped = rf"\b(support|help|join|follow|reinforce|relieve|cover)\s+(the\s+)?({who})\b"
    lowered = re.sub(helped + rf"(\s+on\s+the\s+({who})\b)?", " ", lowered)
    named = [o.wing for o in officers if re.search(rf"\b({o.wing}|{o.name.lower()})\b", lowered)]
    return named or [o.wing for o in officers]


class CommandStaff:
    def __init__(
        self,
        env: OpenFieldParallelEnv,
        battlefield: Battlefield,
        officers: tuple[Officer, ...],
        backend: Backend,
        faction: int = 0,
        wait_for_model: bool = False,
        record_to: Path | None = None,
    ) -> None:
        self.env = env
        self.battlefield = battlefield
        self.backend = backend
        self.wait_for_model = wait_for_model
        self.record_to = record_to
        self.facing = 0.0 if faction == 0 else math.pi
        self.own_ids = wing_units(env, faction)
        self.enemy_ids = wing_units(env, 1 - faction)
        self.posts = [
            _Post(o, make_agent_id(core.Echelon.Cohort, faction, i), self.own_ids[o.wing])
            for o in officers
            for i in [_cohort_index(env, faction, self.own_ids[o.wing])]
        ]
        self.riders: list[Rider] = []
        self.log: list[LogLine] = []
        self._sequence = 0

    @property
    def now(self) -> float:
        return self.env.world.tick * self.env.dt

    # -- the player's side ---------------------------------------------------

    def send_order(self, text: str) -> None:
        self.log.append(LogLine(self.now, "You", text))
        wings = addressed_wings(text, tuple(p.officer for p in self.posts))
        for post in self.posts:
            if post.officer.wing not in wings:
                continue
            if self._force("", post.unit_id).men == 0:
                self.log.append(
                    LogLine(self.now, "Staff", f"The {post.officer.wing} wing is gone, General.")
                )
                continue
            arrives = self.now + self._ride_time(post)
            self.riders.append(Rider(post.officer.wing, text, self.now, arrives, outbound=True))
            self._think(post, Trigger.ORDER, text, arrives)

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
        for event in self.env.last_step_events:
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
        wing = post.officer.wing
        return Situation(
            facing=self.facing,
            own=self._force(f"{wing}_wing", post.unit_id),
            friends=tuple(self._force(f"{w}_wing", self.own_ids[w]) for w in WINGS if w != wing),
            enemies=tuple(self._force(f"enemy_{w}", self.enemy_ids[w]) for w in WINGS),
        )

    def _force(self, label: str, unit_id: int) -> Force:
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
        )

    def _think(self, post: _Post, trigger: Trigger, order_text: str, due: float) -> None:
        request = build_request(
            post.officer,
            tuple(p.officer for p in self.posts),
            trigger,
            order_text,
            post.decision,
            self.battlefield,
            self.situation(post),
        )
        answer = self.backend.submit(request)
        post.thoughts.append(_Thought(self._sequence, trigger, request, answer, due))
        self._sequence += 1

    def _notice_events(self) -> None:
        for post in self.posts:
            own = self._force("", post.unit_id)
            if own.men == 0:
                continue
            enemies = [self._force("", uid) for uid in self.enemy_ids.values()]
            near = any(e.men and distance(own.position, e.position) < CONTACT_M for e in enemies)
            steps = sum(own.men / own.total < step for step in LOSS_STEPS)
            trigger = None
            if steps > post.loss_steps_seen:
                trigger = Trigger.LOSSES
            elif near and not post.in_contact:
                trigger = Trigger.CONTACT
            post.in_contact = near
            post.loss_steps_seen = max(post.loss_steps_seen, steps)
            thinking = any(t.trigger is not Trigger.ORDER for t in post.thoughts)
            if trigger is not None and not thinking:
                self._think(post, trigger, post.last_order, self.now + REACTION_S)

    def _apply_ready(self, post: _Post) -> None:
        for thought in list(post.thoughts):
            if self.now < thought.due or not (self.wait_for_model or thought.answer.done()):
                continue
            post.thoughts.remove(thought)
            if thought.sequence > post.applied_sequence:  # else overtaken by a newer one
                post.applied_sequence = thought.sequence
                self._apply(post, thought)

    def _apply(self, post: _Post, thought: _Thought) -> None:
        if thought.trigger is Trigger.ORDER:
            post.last_order = thought.request.order_text
        raw = ""
        try:
            raw = thought.answer.result()
            places = thought.request.schema["properties"]["place"]["enum"]
            decision = parse_decision(raw, places)
        except (OSError, ValueError, KeyError) as error:
            # A dead server or a garbled answer: he keeps doing what he was
            # doing, and the player is told why nothing happened.
            self.log.append(LogLine(self.now, post.officer.name, f"[no answer: {error}]"))
            return
        self._close_record(post)
        post.open_record = {
            "time": self.now,
            "officer": post.officer.name,
            "model": post.officer.model,
            "trigger": thought.trigger.name,
            "messages": list(thought.request.messages),
            "answer": raw,
            "decision": asdict(decision),
        }
        post.kills = post.losses = 0
        post.decision = decision
        post.target_facing = self._facing_at(post)
        self.riders.append(
            Rider(
                post.officer.wing,
                f"{decision.report} [{decision.action} {decision.place}]",
                self.now,
                self.now + self._ride_time(post),
                outbound=False,
            )
        )

    def _close_record(self, post: _Post) -> None:
        """One training example: what he was told, what he answered, and what
        it led to before his next decision."""
        if post.open_record is None:
            return
        record = post.open_record | {
            "until": self.now,
            "kills": post.kills,
            "losses": post.losses,
        }
        post.open_record = None
        if self.record_to is not None:
            with self.record_to.open("a") as file:
                file.write(json.dumps(record) + "\n")

    def _deliver_reports(self) -> None:
        arrived = [r for r in self.riders if r.arrives_at <= self.now]
        self.riders = [r for r in self.riders if r.arrives_at > self.now]
        names = {p.officer.wing: p.officer.name for p in self.posts}
        for rider in arrived:
            if not rider.outbound:
                self.log.append(LogLine(self.now, names[rider.wing], rider.text))

    # -- decisions to coordinates --------------------------------------------

    def _ride_time(self, post: _Post) -> float:
        position = self.env.fighting_position(post.unit_id)
        return distance(self.battlefield.headquarters, position) / RIDER_SPEED

    def locate(self, place: str) -> tuple[float, float] | None:
        """A named place's position *now*: "enemy_left" keeps moving, which is
        why decisions store the name and never the coordinates."""
        fixed = self.battlefield.place(place)
        if fixed is not None:
            return fixed.x, fixed.y
        side, wing = (
            (self.enemy_ids, place.removeprefix("enemy_"))
            if place.startswith("enemy_")
            else (self.own_ids, place.removesuffix("_wing"))
        )
        return self.env.fighting_position(side[wing]) if wing in side else None

    def _facing_at(self, post: _Post) -> float:
        """Face the nearest living enemy from where he's going."""
        target = self.locate(post.decision.place)
        if target is None:
            target = self.env.fighting_position(post.unit_id)
        enemies = [self._force("", uid) for uid in self.enemy_ids.values()]
        living = [e.position for e in enemies if e.men > 0]
        if not living:
            return self.facing
        x, y = min(living, key=lambda position: distance(target, position))
        if distance(target, (x, y)) < 5.0:  # already on top of it; bearing means nothing
            target = self.env.fighting_position(post.unit_id)
        return math.atan2(y - target[1], x - target[0])

    def _to_action(self, post: _Post) -> dict[str, Any]:
        """`hold` at a named place means the same as `move` there."""
        action, place = post.decision.action, post.decision.place
        target = self.locate(place) if place != HERE else None
        if target is None:
            order_type, target = core.OrderType.Hold, (0.0, 0.0)  # Hold ignores the position
        elif action == "attack":
            order_type = core.OrderType.Engage
        elif action == "retreat":
            order_type = core.OrderType.Retreat
        else:
            order_type = core.OrderType.MoveTo
        return cohort_action(order_type, target, post.target_facing)


def cohort_action(
    order_type: core.OrderType, target: tuple[float, float], facing: float
) -> dict[str, Any]:
    """An env action for a Cohort agent (spaces.unit_order_space)."""
    return {
        "order_type": int(order_type),
        "target_position": np.array(target, dtype=np.float32),
        "target_facing": np.array([facing], dtype=np.float32),
        "formation_type": int(core.FormationType.Line),
        "engage_target": 0,
        "aggression": np.array([0.6], dtype=np.float32),
    }


def wing_units(env: OpenFieldParallelEnv, faction: int) -> dict[str, int]:
    """Wing name -> Cohort unit id, left to right as the *player* sees the
    field (+y is left), for either side."""
    cohorts = [u for u in env.units if u.echelon == core.Echelon.Cohort and u.faction_id == faction]
    if len(cohorts) != len(WINGS):
        raise ValueError(f"need exactly {len(WINGS)} cohorts per side, got {len(cohorts)}")
    cohorts.sort(key=lambda u: -u.y)
    return {wing: unit.id for wing, unit in zip(WINGS, cohorts, strict=True)}


def _cohort_index(env: OpenFieldParallelEnv, faction: int, unit_id: int) -> int:
    ids = [u.id for u in env.units if u.echelon == core.Echelon.Cohort and u.faction_id == faction]
    return ids.index(unit_id)
