"""Three levels of command: the General, one officer over the cohort, six centurions.

The player's orders all go to the commander. He turns each into one sentence for
every century he wants to do something, and riders carry those on from where he is.
Each centurion then decides for himself, as in staff.py, and reports to the commander.
Only the commander's own reports reach the General.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from openfield.command.battlefield import direction, distance
from openfield.command.officer import (
    HOLD_HERE,
    MAX_MEMORY_CHARS,
    NOTHING,
    TIMERS,
    DecisionRequest,
    Force,
    Officer,
    Situation,
    Trigger,
    _words,
)
from openfield.command.staff import (
    CONTACT_M,
    LOSS_STEPS,
    REACTION_S,
    RIDER_SPEED,
    CommandStaff,
    LogLine,
    Report,
    Rider,
    _Post,
    _Thought,
)

MAX_ORDER_CHARS = 140
MAX_REPORT_CHARS = 140
WORD_GAP_S = 20.0  # what his centurions do by themselves reaches him in batches
ANSWER_TOKENS = 1200  # six orders, and a model's reasoning about them


@dataclass
class CohortRider(Rider):
    """Between the General and the commander. `wing` is the commander's."""

    carried: dict[str, Report] = field(default_factory=dict)  # how each century stood


@dataclass
class _Command:
    """The commander's running state."""

    last_order: str = ""  # from the General
    memory: str = ""
    wake: str = NOTHING
    decided_at: float = 0.0
    asked_at: float = 0.0
    order_sequence: int = -1
    applied_sequence: int = -1
    in_contact: bool = False
    loss_steps_seen: int = 0
    thoughts: list[_Thought] = field(default_factory=list)
    told: dict[str, str] = field(default_factory=dict)  # his last order to each century
    heard: dict[str, tuple[float, str]] = field(default_factory=dict)  # each one's last report
    acted: list[str] = field(default_factory=list)  # who moved without orders since he last thought
    kills: int = 0
    losses: int = 0
    open_record: dict[str, Any] | None = None


class CohortStaff(CommandStaff):
    def __init__(self, *args: Any, commander: Officer, **settings: Any) -> None:
        self.commander = commander
        self.superior = commander.name
        self.command = _Command()
        # What he and his centurions tell each other. The General never hears it.
        self.inner_log: list[LogLine] = []
        super().__init__(*args, **settings)

    # -- the General and the commander ---------------------------------------

    def send_order(self, text: str) -> None:
        self.log.append(LogLine(self.now, "You", text))
        ride = 0.0 if self.planning else distance(self.general, self._superior_at()) / RIDER_SPEED
        self.riders.append(
            CohortRider(
                self.commander.wing,
                text,
                self.now,
                self.now + ride,
                outbound=True,
                start=self.general,
                position=self.general,
            )
        )
        self._ask(Trigger.ORDER, text, self.now + ride)

    def _report_up(self, text: str) -> None:
        here = self._superior_at()
        self.riders.append(
            CohortRider(
                self.commander.wing,
                text,
                self.now,
                self.now + distance(here, self.general) / RIDER_SPEED,
                outbound=False,
                start=here,
                position=here,
                moved_at=self.now,
                carried={p.officer.wing: self._report_on(p) for p in self.posts},
            )
        )

    # -- riders --------------------------------------------------------------

    def _superior_at(self) -> tuple[float, float]:
        """The commander stays in the middle of the centuries he has left."""
        alive = self._alive() or self.posts
        spots = [self.env.fighting_position(p.unit_id) for p in alive]
        return sum(x for x, _ in spots) / len(spots), sum(y for _, y in spots) / len(spots)

    def _goal(self, rider: Rider) -> tuple[float, float]:
        if isinstance(rider, CohortRider):
            return self._superior_at() if rider.outbound else self.general
        return super()._goal(rider)

    def _hear(self, rider: Rider) -> None:
        if isinstance(rider, CohortRider):
            self.log.append(LogLine(self.now, self.commander.name, rider.text))
            for post in self.posts:
                news = rider.carried[post.officer.wing]
                if news.time >= post.last_report.time:
                    post.last_report = news
            return
        post = self._post_of(rider.wing)
        self.inner_log.append(LogLine(self.now, post.officer.name, rider.text, rider.action))
        self.command.heard[rider.wing] = (rider.left_at, rider.text)
        if rider.unasked:
            self.command.acted.append(f"{post.officer.name}: {rider.action}")

    # -- once per env step ---------------------------------------------------

    def orders(self) -> dict[str, dict[str, Any]]:
        self._notice_for_commander()
        self._apply_commander()
        return super().orders()

    def observe_combat(self) -> None:
        super().observe_combat()
        mine = set(self.own_ids.values())
        for event in self.env.last_step_events:
            if event.was_kill:
                self.command.kills += bool(mine & set(self.env.chain_of(event.attacker)))
                self.command.losses += bool(mine & set(self.env.chain_of(event.defender)))

    def finish(self) -> None:
        super().finish()
        self._close_record(self.command)

    # -- the commander's thinking --------------------------------------------

    def _alive(self) -> list[_Post]:
        return [p for p in self.posts if self._force("", p.unit_id).men > 0]

    def _notice_for_commander(self) -> None:
        command = self.command
        mine = [self._force("", p.unit_id) for p in self.posts]
        enemies = [self._force("", uid) for uid in self.enemy_ids.values()]
        share = sum(f.men for f in mine) / sum(f.total for f in mine)
        steps = sum(share < step for step in LOSS_STEPS)
        near = any(
            f.men and e.men and distance(f.position, e.position) < CONTACT_M
            for f in mine
            for e in enemies
        )
        waited = self.now - command.decided_at
        trigger, happened = None, ""
        if steps > command.loss_steps_seen:
            trigger = Trigger.LOSSES
        elif near and not command.in_contact:
            trigger = Trigger.CONTACT
        elif command.wake in TIMERS and waited >= TIMERS[command.wake]:
            trigger = Trigger.AWAITED
            happened = f"{TIMERS[command.wake]:.0f} seconds have passed"
        elif command.acted and self.now - command.asked_at >= WORD_GAP_S:
            trigger, happened = Trigger.WORD, "; ".join(command.acted)
        if trigger is None or command.thoughts or not self._alive():
            return  # busy: what he hasn't been asked about yet still will be
        command.in_contact = command.in_contact or near
        command.loss_steps_seen = max(command.loss_steps_seen, steps)
        self._ask(trigger, command.last_order, self.now + REACTION_S, happened)

    def _ask(self, trigger: Trigger, order: str, due: float, happened: str = "") -> None:
        command, posts = self.command, self._alive()
        if not posts:
            return
        command.asked_at = self.now
        command.acted = []
        request = DecisionRequest(
            officer=self.commander,
            trigger=trigger,
            order_text=order,
            situation=self._cohort_situation(),
            current=HOLD_HERE,
            messages=(
                {"role": "system", "content": self._system_prompt()},
                {"role": "user", "content": self._situation_prompt(trigger, order, happened)},
            ),
            schema=_schema([p.officer.wing for p in posts]),
            max_tokens=ANSWER_TOKENS,
        )
        answer = self.backend.submit(request)
        command.thoughts.append(_Thought(self._sequence, trigger, request, answer, due))
        self._sequence += 1

    def _apply_commander(self) -> None:
        command = self.command
        for thought in list(command.thoughts):
            if self.now < thought.due or not (self.wait_for_model or thought.answer.done()):
                continue
            if thought not in command.thoughts:
                continue  # dropped just now, by the order below
            command.thoughts.remove(thought)
            if thought.sequence < command.applied_sequence:
                continue
            command.applied_sequence = thought.sequence
            if thought.trigger is Trigger.ORDER:
                command.last_order = thought.request.order_text
                command.thoughts = [t for t in command.thoughts if t.trigger is Trigger.ORDER]
            self._carry_out(thought)

    def _carry_out(self, thought: _Thought) -> None:
        command = self.command
        command.decided_at = self.now
        try:
            raw, model = thought.answer.result()
            answer = json.loads(raw)
            if not isinstance(answer, dict):
                raise ValueError(f"expected an object, got {raw!r}")
        except (OSError, ValueError, KeyError) as error:
            self.log.append(LogLine(self.now, self.commander.name, f"[no answer: {error}]"))
            return
        self._close_record(command)
        command.open_record = {
            "time": self.now,
            "officer": self.commander.name,
            "model": model,
            "trigger": thought.trigger.name,
            "messages": list(thought.request.messages),
            "answer": raw,
        }
        command.kills = command.losses = 0
        command.wake = answer.get("wake") if answer.get("wake") in TIMERS else NOTHING
        command.memory = _text(answer, "memory", MAX_MEMORY_CHARS)
        by_order = thought.trigger is Trigger.ORDER
        for post in self._alive():
            wing = post.officer.wing
            text = _text(answer, wing, MAX_ORDER_CHARS)
            # Saying the same again changes nothing, unless the General has spoken.
            if not text or (text == command.told.get(wing) and not by_order):
                continue
            command.told[wing] = text
            speaker = f"{self.commander.name} to {post.officer.name}"
            self.inner_log.append(LogLine(self.now, speaker, text))
            self._send_to(post, text)
        report = _text(answer, "report", MAX_REPORT_CHARS)
        if report:
            self._report_up(report)

    # -- what he is told -----------------------------------------------------

    def _cohort_situation(self) -> Situation:
        """Like his centurions he sees the whole field for now."""
        total = [self._force("", p.unit_id) for p in self.posts]
        men = sum(f.men for f in total)
        x, y = self._superior_at()
        own = Force(
            self.commander.label,
            x,
            y,
            men,
            sum(f.total for f in total),
            _average(total, lambda f: f.morale),
            _average(total, lambda f: f.fatigue),
        )
        mine = tuple(
            self._force(
                p.officer.label,
                p.unit_id,
                p.officer.name,
                p.decision.order,
                self._fighting(p),
            )
            for p in self.posts
        )
        enemies = []
        for wing in self.enemy_ids:
            spot = self._force("", self.enemy_ids[wing]).position
            nearest = min(
                self._alive() or self.posts,
                key=lambda p: distance(self.env.fighting_position(p.unit_id), spot),
            )
            enemies.append(self._enemy(wing, nearest))
        return Situation(self.facing, own, mine, tuple(enemies))

    def _system_prompt(self) -> str:
        """The same all battle, so a server can keep it (see officer._system_prompt)."""
        he = self.commander
        centurions = "\n".join(f"- {p.officer.wing}: {p.officer.name}" for p in self.posts)
        keys = ", ".join(f'"{p.officer.wing}": ...' for p in self.posts)
        places = ", ".join(p.name for p in self.battlefield.places)
        return f"""You are {he.name}, a Roman officer. You command a cohort of six centuries
for the General.
Your character: {he.personality}
Speak as a Roman of Caesar's day. Men fight with swords, shields and javelins: nobody
shoots, so never say "under fire".

Your centurions, in line from left to right at the start:
{centurions}
The enemy's centuries are enemy_first to enemy_sixth, also from your left to your right.
Places: {places}.

You fight through your centurions. The General tells you what he wants; you decide which
century does what. A rider takes each centurion your order, which is one short sentence.
He knows only that sentence, not your plan or the General's words, so name the enemy, the
place or the friend you mean. A century can do one of these at a time:
- attack an enemy century, head on
- go round to the left or right side of an enemy century, then attack it from there
- move to a place or to another century, and stand there
- hold where it is
- pursue an enemy century's fleeing men
- retreat to a place
Centurions are experienced and act by themselves when something happens near them. Don't
tell them how to fight, and leave one alone who is already doing the right thing: each
new order costs time and may pull men out of a fight.

Good generalship:
- Two centuries against one win. Two from the same side only get in each other's way:
  send one at his front and one round to his side, where his shields don't face.
- Keep your line joined. A gap lets the enemy at your neighbours' sides.
- Hold one or two centuries back until you see where they are needed, then use them.
- Send tired or shaken centuries back behind fresh ones before they break.

Answer with:
- one entry for each living century: your order to it, or "" to leave it as it is
- report: one sentence to the General, in under 15 words, saying what you are doing. ""
  if there is nothing he needs to know. Always answer a new order from him
- wake: when you want to look again, or "nothing". You are always asked again on a new
  order, first contact, heavy losses, and when centurions act on their own
- memory: a short note to yourself: your plan and what comes next. It is all you will remember
Reply only with JSON: {{{keys}, "report": ..., "wake": ..., "memory": ...}}"""

    def _situation_prompt(self, trigger: Trigger, order: str, happened: str) -> str:
        command, now = self.command, self._cohort_situation()
        own, mine, enemies = now.own, now.friends, now.enemies
        standing = [e for e in enemies if e.men > 0]
        lines = [f"Your cohort: {own.men} of {own.total} fit to fight. The enemy: "]
        lines[0] += f"{sum(e.men for e in enemies)}."
        if command.memory:
            lines.append(f'Your note to yourself: "{command.memory}"')
        lines.append("Your centuries:")
        for post, force in zip(self.posts, mine, strict=True):
            wing = post.officer.wing
            if force.men == 0:
                lines.append(f"- {wing} ({force.commander}): destroyed")
                continue
            words = [f"{force.men} of {force.total} men", _spirits(force), _energy(force)]
            words.append(f"now: {force.doing}" + (" (fighting)" if force.fighting else ""))
            if standing:
                words.append(f"nearest enemy: {self._nearest(force, standing)}")
            line = f"- {wing} ({force.commander}): {', '.join(words)}"
            if command.told.get(wing):
                line += f'. You told him: "{command.told[wing]}"'
            if wing in command.heard:
                when, said = command.heard[wing]
                line += f' He said {self.now - when:.0f} s ago: "{said}"'
            lines.append(line)
        lines.append("Enemy centuries:")
        living = [f for f in mine if f.men > 0]
        for enemy in enemies:
            if enemy.men == 0:
                gone = f"beaten, {enemy.running} men running" if enemy.running else "destroyed"
                lines.append(f"- {enemy.label}: {gone}")
                continue
            running = f" and {enemy.running} running" if enemy.running else ""
            attackers = [f.commander for f in living if f.doing == f"attack {enemy.label}"]
            under = f", attacked by {' and '.join(attackers)}" if attackers else ""
            near = f", nearest to {self._nearest(enemy, living)}" if living else ""
            lines.append(f"- {enemy.label}: {enemy.men} men{running}{near}{under}")
        lines.append("Places, from the middle of your cohort:")
        for place in self.battlefield.places:
            lines.append(f"- {place.name}: {self._way(own.position, (place.x, place.y))}")
        lines.append("")
        lines.append(f"{trigger.value}: {happened}." if happened else trigger.value)
        if order:
            new = trigger is Trigger.ORDER
            lines.append(f'{"The order" if new else "The General last ordered"}: "{order}"')
        return "\n".join(lines)

    def _nearest(self, one: Force, others: list[Force]) -> str:
        """ "enemy_second, 40 m ahead", or for an enemy the century of ours."""
        other = min(others, key=lambda f: distance(one.position, f.position))
        metres = round(distance(one.position, other.position) / 5) * 5
        if other.commander:
            return f"{other.commander}, {metres} m away"
        return f"{other.label}, {self._way(one.position, other.position)}"

    def _way(self, here: tuple[float, float], there: tuple[float, float]) -> str:
        metres = round(distance(here, there) / 5) * 5
        return f"{metres} m {direction(here, there, self.facing)}"


def _schema(centuries: list[str]) -> dict:
    texts = dict.fromkeys(centuries, MAX_ORDER_CHARS) | {"report": MAX_REPORT_CHARS}
    properties = {name: {"type": "string", "maxLength": n} for name, n in texts.items()}
    properties["wake"] = {"type": "string", "enum": [*TIMERS, NOTHING]}
    properties["memory"] = {"type": "string", "maxLength": MAX_MEMORY_CHARS}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _text(answer: dict[str, Any], key: str, longest: int) -> str:
    value = answer.get(key)
    return value.strip()[:longest] if isinstance(value, str) else ""


def _average(forces: list[Force], value: Callable[[Force], float]) -> float:
    men = sum(f.men for f in forces)
    return sum(value(f) * f.men for f in forces) / max(men, 1)


def _spirits(force: Force) -> str:
    return "spirits " + _words(force.morale, (0.35, "breaking"), (0.7, "shaken"), (1.0, "high"))


def _energy(force: Force) -> str:
    return _words(force.fatigue, (0.35, "fresh"), (0.75, "tired"), (1.0, "exhausted"))
