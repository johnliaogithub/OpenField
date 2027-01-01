"""Three levels of command: the General, one officer over the cohort, six centurions.

The player's orders all go to the commander. He turns each into one sentence for
every century he wants to do something, and riders carry those on from where he is.
Each centurion then decides for himself, as in staff.py, and reports to the commander.
Only the commander's own reports reach the General.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from openfield.command.battlefield import direction, distance
from openfield.command.centurion import spelled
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
    _between,
    _Post,
    _Thought,
)

MAX_ORDER_CHARS = 140
MAX_REPORT_CHARS = 140
WORD_GAP_S = 20.0  # his centurions' news reaches him in batches, except a refusal
FLANK_M = 20.0  # this far to one side of the middle of his line is a flank
CALM_S = 60.0  # a flank that hasn't fought for this long is news again when it does
SPENT = 0.3  # a century with less than this of its men left is finished
BEHIND_M = 20.0  # he stays this far behind the middle of his centuries
FOLLOWS_AT_M = 15.0  # and only rides after them once it has moved this far
TROT = 4.0  # m/s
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
    confirmed: set[str] = field(default_factory=set)  # who said yes to his last order
    told: dict[str, tuple[float, str]] = field(default_factory=dict)  # his last order to each
    heard: dict[str, tuple[float, str]] = field(default_factory=dict)  # each one's last report
    word: list[str] = field(default_factory=list)  # from centurions, since he last thought
    refused: bool = False  # one of them won't do as he was told
    beaten: set[str] = field(default_factory=set)  # enemies he knows are finished
    broken: set[str] = field(default_factory=set)  # and centuries of his own
    fought: dict[str, float] = field(default_factory=dict)  # flank -> when it last fought
    untold: list[str] = field(default_factory=list)  # what the General must hear from him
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
        self._at = self._proper_place()
        self._riding = False
        self._moved_at = self.now

    # -- the General and the commander ---------------------------------------

    def send_order(self, text: str) -> None:
        line = len(self.log)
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
        self._ask(Trigger.ORDER, text, self.now + ride, line=line)

    def _report_up(self, text: str, obeys: bool = True, line: int = -1) -> None:
        """A rider tells the General how every century stands. Without `text` that's all,
        and a yes if `line` is an order of his."""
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
                unasked=line < 0,
                obeys=obeys,
                line=line,
            )
        )

    # -- riders --------------------------------------------------------------

    def _superior_at(self) -> tuple[float, float]:
        """Where the commander is. He has a place of his own, so that he stands still
        while his men shift about, and is never in two places when a century is lost."""
        return self._at

    def _follow(self) -> None:
        """Ride after the centuries if they have moved off."""
        goal, passed = self._proper_place(), self.now - self._moved_at
        self._moved_at = self.now
        left = distance(self._at, goal)
        self._riding = left > (1.0 if self._riding else FOLLOWS_AT_M)
        if self._riding:
            self._at = _between(self._at, goal, TROT * passed / left)

    def _proper_place(self) -> tuple[float, float]:
        """Behind the middle of the centuries he has left."""
        alive = self._alive() or self.posts
        spots = [self.env.fighting_position(p.unit_id) for p in alive]
        x, y = (sum(values) / len(spots) for values in zip(*spots, strict=True))
        return x - BEHIND_M * math.cos(self.facing), y - BEHIND_M * math.sin(self.facing)

    def _goal(self, rider: Rider) -> tuple[float, float]:
        if isinstance(rider, CohortRider):
            return self._superior_at() if rider.outbound else self.general
        return super()._goal(rider)

    def _hear(self, rider: Rider) -> None:
        if isinstance(rider, CohortRider):
            if rider.confirms:
                self.confirmed.append((rider.line, self.commander.name))
            elif rider.text:
                self.log.append(LogLine(self.now, self.commander.name, rider.text))
            for post in self.posts:
                news = rider.carried[post.officer.wing]
                if news.time >= post.last_report.time:
                    post.last_report = news
            return
        post = self._post_of(rider.wing)
        name, said = post.officer.name, rider.text
        self.inner_log.append(LogLine(self.now, name, said or "Yes.", rider.action))
        if rider.confirms:
            self.command.confirmed.add(rider.wing)
            return  # he'll see it next time he looks
        if said:
            self.command.heard[rider.wing] = (rider.left_at, said)
        quote = f': "{said}"' if said else ""
        if rider.unasked and not rider.changed:
            return  # he only tells how it goes; that can wait until he is asked about
        if rider.unasked:
            self.command.word.append(f"{name} now does this by himself, {rider.action}{quote}")
        elif rider.obeys:
            self.command.word.append(f"{name} obeys{quote}")
        else:
            self.command.refused = True
            self.command.word.append(f"{name} does not obey, but does this, {rider.action}{quote}")

    # -- once per env step ---------------------------------------------------

    def orders(self) -> dict[str, dict[str, Any]]:
        self._follow()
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
        command.untold += self._newly_engaged()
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
        elif happened := "; ".join([*self._turning_points(), *command.untold]):
            trigger = Trigger.EVENT
        elif command.word and (command.refused or self.now - command.asked_at >= WORD_GAP_S):
            trigger, happened = Trigger.WORD, "; ".join(command.word)
        elif command.wake in TIMERS and waited >= TIMERS[command.wake]:
            trigger = Trigger.AWAITED
            happened = f"{TIMERS[command.wake]:.0f} seconds have passed"
        if trigger is None or command.thoughts or not self._alive():
            return  # busy: what he hasn't been asked about yet still will be
        command.in_contact = command.in_contact or near
        beaten, broken = self._finished()
        command.untold += self._losses_by_flank(beaten - command.beaten, broken - command.broken)
        command.beaten, command.broken = beaten, broken
        command.loss_steps_seen = max(command.loss_steps_seen, steps)
        self._ask(trigger, command.last_order, self.now + REACTION_S, happened)

    def _finished(self) -> tuple[set[str], set[str]]:
        """Enemy centuries, and his own, too weak to count on."""

        def weak(units: dict[str, int]) -> set[str]:
            forces = {wing: self._force("", unit_id) for wing, unit_id in units.items()}
            return {wing for wing, f in forces.items() if f.men < SPENT * f.total}

        return weak(self.enemy_ids), weak(self.own_ids)

    def _flank(self, unit_id: int) -> str:
        """Which part of his line this unit, of either side, is at now. Where it started
        doesn't matter: a century sent from the right to the left is the left flank."""

        def aside(spot: tuple[float, float]) -> float:
            return spot[1] * math.cos(self.facing) - spot[0] * math.sin(self.facing)

        line = [aside(self.env.fighting_position(p.unit_id)) for p in self._alive()]
        out = aside(self.env.fighting_position(unit_id)) - sum(line) / max(1, len(line))
        return "left flank" if out > FLANK_M else "right flank" if out < -FLANK_M else "centre"

    def _newly_engaged(self) -> list[str]:
        fought, new = self.command.fought, []
        for flank in {self._flank(p.unit_id) for p in self._alive() if self._foes(p.unit_id)}:
            if self.now - fought.get(flank, -math.inf) > CALM_S:
                new.append(f"my {flank} is engaged")
            fought[flank] = self.now
        return sorted(new)

    def _losses_by_flank(self, beaten: set[str], broken: set[str]) -> list[str]:
        words = [f"the enemy before my {self._flank(self.enemy_ids[w])} is broken" for w in beaten]
        for wing in broken:
            flank = self._flank(self.own_ids[wing])
            others = [
                p
                for p in self._alive()
                if p.officer.wing not in self._finished()[1] and self._flank(p.unit_id) == flank
            ]
            words.append(f"my {flank} is {'breaking' if others else 'lost'}")
        return sorted(set(words))

    def _for_the_general(self, text: str) -> str:
        """The General thinks in flanks, not in centuries: no names or labels."""
        for post in self.posts:
            flank = f"my {self._flank(post.unit_id)}"
            names = rf"{post.officer.name}|(the )?{post.officer.wing} century"
            text = re.sub(rf"\b({names})\b('s (century|men))?", flank, text, flags=re.I)
        for wing, unit_id in self.enemy_ids.items():
            text = re.sub(
                rf"\b(the )?enemy[_ ]{wing}\b",
                f"the enemy before my {self._flank(unit_id)}",
                text,
                flags=re.I,
            )
        flank = r"my (?:left flank|right flank|centre)"
        text = re.sub(rf"({flank})(?:(?:,| and|, and) \1)+", r"\1", text)
        return text[:1].upper() + text[1:]

    def _turning_points(self) -> list[str]:
        """What the game itself tells him, whether or not a centurion thinks of it."""
        beaten, broken = self._finished()
        words = [f"enemy_{wing} is beaten" for wing in sorted(beaten - self.command.beaten)]
        for wing in sorted(broken - self.command.broken):
            words.append(f"{self._post_of(wing).officer.name}'s century is nearly finished")
        return words

    def _ask(
        self, trigger: Trigger, order: str, due: float, happened: str = "", line: int = -1
    ) -> None:
        command, posts = self.command, self._alive()
        if not posts:
            return
        command.asked_at = self.now
        command.word, command.refused = [], False
        facts, command.untold = tuple(command.untold), []
        request = DecisionRequest(
            officer=self.commander,
            trigger=trigger,
            order_text=order,
            situation=self._cohort_situation(),
            current=HOLD_HERE,
            messages=(
                {"role": "system", "content": self._system_prompt()},
                {
                    "role": "user",
                    "content": self._situation_prompt(trigger, order, happened, facts),
                },
            ),
            schema=_schema([p.officer.wing for p in posts]),
            max_tokens=ANSWER_TOKENS,
            think=True,
        )
        answer = self.backend.submit(request)
        command.thoughts.append(
            _Thought(self._sequence, trigger, request, answer, due, line, facts)
        )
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
                command.untold += thought.facts
                continue
            command.applied_sequence = thought.sequence
            if thought.trigger is Trigger.ORDER:
                command.last_order = thought.request.order_text
                dropped = [t for t in command.thoughts if t.trigger is not Trigger.ORDER]
                command.untold += [fact for t in dropped for fact in t.facts]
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
            if thought.facts:
                self._report_up(self._for_the_general("; ".join(thought.facts)) + ".")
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
        by_order, sent = thought.trigger is Trigger.ORDER, False
        for post in self._alive():
            wing = post.officer.wing
            text = _text(answer, wing, MAX_ORDER_CHARS)
            if not text or (not by_order and self._pointless(post, text)):
                continue
            command.told[wing] = (self.now, text)
            command.confirmed.discard(wing)
            sent = True
            speaker = f"{self.commander.name} to {post.officer.name}"
            self.inner_log.append(LogLine(self.now, speaker, text))
            self._send_to(post, text)
        news = self._for_the_general(_text(answer, "news", MAX_REPORT_CHARS))
        # What he must tell and doesn't is told for him.
        left_out = [fact for fact in thought.facts if not _mentions(news, fact)]
        if left_out:
            added = self._for_the_general("; ".join(left_out)) + "."
            news = f"{news} {added}".strip()
        if by_order or sent or news:
            self._report_up(news, answer.get("obeys") is not False, thought.line)

    def _pointless(self, post: _Post, text: str) -> bool:
        """He said the same last time, or tells a man to hold who is holding."""
        _when, last = self.command.told.get(post.officer.wing, (0.0, ""))
        now = post.decision
        holds = re.match(r"(hold|stand|stay|remain)\b", text.lower())
        standing = now.action == "hold" or (now.action == "move" and self._arrived(post))
        return text == last or bool(holds and standing and "_" not in text)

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
        mine = tuple(self._friend(p) for p in self.posts)
        enemies = []
        for wing in self.enemy_ids:
            spot = self._force("", self.enemy_ids[wing]).position
            nearest = min(
                self._alive() or self.posts,
                key=lambda p: distance(self.env.fighting_position(p.unit_id), spot),
            )
            enemies.append(self._engaged(self._enemy(wing, nearest), self.enemy_ids[wing]))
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
- go round to the left, the right or the far side of an enemy century, then attack it there
- help another century: he finds the enemy it fights, and that enemy's open side
- move to a place, or so many metres to some side of an enemy, a century or himself
- hold where it is
- pursue an enemy century's fleeing men
- retreat to a place
Centurions are experienced and act by themselves when something happens near them. Don't
tell them how to fight, and leave one alone who is already doing the right thing: each
new order costs time and may pull men out of a fight.

Good generalship:
- One century against one is a coin toss. Two against one win quickly, if one holds his
  front and the other strikes his side, where his shields don't face. So send centuries
  in pairs at the same enemy: "Attack enemy_first head on" to one, "Go round to the left
  side of enemy_first, then attack him there" to the other. Start at an end of his line.
- So never send every century straight ahead at the enemy facing it. Somewhere you must be
  weaker: there, tell centuries to hold, and not to attack, until your pairs have won.
- When a pair has won, send both at the next enemy in his line, at once, while he is busy.
- Nobody stands idle near a fight that is being lost: send him in at the enemy's side.
- A century in a fight can't march off to help another. Send one that is free.
- Choose a plan and keep to it. An attack needs about two minutes to work. Calling men
  back from a fight gets them cut down from behind, so do it only to save men who are
  breaking, with a fresh century to cover them.

Answer with:
- one entry for each living century: your order to it, or "" to leave it as it is
- obeys: true if you are doing what the General last ordered, false if you are not
- news: "" unless he must know something: what you are told to tell him, that you can't or
  won't do as he ordered and why, or that you have given up your plan for another. One
  sentence, under 15 words. Never say that you obey, or that all goes as planned. He
  thinks in flanks, not centuries: say "my left flank", "my centre", "my right flank", "the
  enemy before my centre". Never a centurion's name, "century" or "enemy_second"
- wake: usually "nothing". You are always asked again on a new order, first contact, heavy
  losses, a century beaten on either side, and when a centurion refuses or has news. Ask
  for a time only if you must do something then that none of these would tell you
- memory: a short note to yourself: your plan and what comes next. It is all you will remember
Reply only with JSON: {{{keys}, "obeys": ..., "news": ..., "wake": ..., "memory": ...}}"""

    def _situation_prompt(
        self, trigger: Trigger, order: str, happened: str, facts: tuple[str, ...] = ()
    ) -> str:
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
            at = self._flank(post.unit_id)
            words = [
                f"my {at}",
                f"{force.men} of {force.total} men",
                _spirits(force),
                _energy(force),
            ]
            held = "held up by" if force.doing.startswith("move") else "fighting"
            fights = f" ({held} {' and '.join(force.foes)})" if force.foes else ""
            words.append(f"now: {spelled(force.doing)}{fights}")
            if standing:
                words.append(f"nearest enemy: {self._nearest(force, standing)}")
            line = f"- {wing} ({force.commander}): {', '.join(words)}"
            if command.told.get(wing):
                when, text = command.told[wing]
                line += f'. You told him {self.now - when:.0f} s ago: "{text}"'
                line += " He confirmed." if wing in command.confirmed else ""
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
            under = f", fighting {' and '.join(enemy.foes)}" if enemy.foes else ""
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
        if facts:
            lines.append(
                f"The General doesn't know this yet, tell him in your news: {'; '.join(facts)}."
            )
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
    texts = dict.fromkeys(centuries, MAX_ORDER_CHARS) | {"news": MAX_REPORT_CHARS}
    properties = {name: {"type": "string", "maxLength": n} for name, n in texts.items()}
    properties["obeys"] = {"type": "boolean"}
    properties["wake"] = {"type": "string", "enum": ["after_60_seconds", NOTHING]}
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


def _mentions(news: str, fact: str) -> bool:
    """Is this fact's part of the line spoken of at all?"""
    part = re.search(r"left flank|right flank|centre", fact)
    return part is not None and part[0] in news.lower().replace("center", "centre")


def _average(forces: list[Force], value: Callable[[Force], float]) -> float:
    men = sum(f.men for f in forces)
    return sum(value(f) * f.men for f in forces) / max(men, 1)


def _spirits(force: Force) -> str:
    return "spirits " + _words(force.morale, (0.35, "breaking"), (0.7, "shaken"), (1.0, "high"))


def _energy(force: Force) -> str:
    return _words(force.fatigue, (0.35, "fresh"), (0.75, "tired"), (1.0, "exhausted"))
