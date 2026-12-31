"""Data-driven faction configuration, loaded from YAML
(config/factions/*.yaml). This is what makes "Warband has no ranged phase,
looser shields, and breaks faster" a data difference instead of a per-faction
branch anywhere in the engine or the heuristic policy classes -- see
docs/architecture.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from openfield import _openfield_core as core

CONFIG_DIR = Path(__file__).resolve().parent / "config" / "factions"


@dataclass(frozen=True)
class SoldierClassConfig:
    base_speed: float = 1.4
    max_hp: float = 100.0
    melee_range: float = 1.5
    melee_damage: float = 18.0
    melee_cooldown: float = 1.0
    has_missile: bool = True
    missile_range: float = 15.0
    missile_damage: float = 25.0
    skill: float = 0.0
    armor_reduction: float = 0.15
    shield_block: float = 0.15
    morale_fragility: float = 1.0
    charge_distance: float = 0.0  # 0 = never charges
    charge_speed: float = 3.0
    charge_impact: float = 0.0  # extra damage of the first blow, 0.5 = +50%
    loose_reach: float = 0.0  # 0 = keeps formation when attacking

    def to_engine(self) -> core.SoldierClass:
        """A fresh core.SoldierClass each call -- it's a mutable bound
        object, so every World gets its own rather than sharing one across
        instances."""
        soldier_class = core.SoldierClass()
        soldier_class.base_speed = self.base_speed
        soldier_class.max_hp = self.max_hp
        soldier_class.melee_range = self.melee_range
        soldier_class.melee_damage = self.melee_damage
        soldier_class.melee_cooldown = self.melee_cooldown
        soldier_class.has_missile = self.has_missile
        soldier_class.missile_range = self.missile_range
        soldier_class.missile_damage = self.missile_damage
        soldier_class.skill = self.skill
        soldier_class.armor_reduction = self.armor_reduction
        soldier_class.shield_block = self.shield_block
        soldier_class.morale_fragility = self.morale_fragility
        soldier_class.charge_distance = self.charge_distance
        soldier_class.charge_speed = self.charge_speed
        soldier_class.charge_impact = self.charge_impact
        soldier_class.loose_reach = self.loose_reach
        return soldier_class


@dataclass(frozen=True)
class FormationConfig:
    century_ranks: int = 8
    century_file_spacing: float = 1.0
    century_rank_spacing: float = 1.2
    cohort_file_spacing: float = 15.0
    cohort_rank_spacing: float = 20.0
    # Lays out Cohorts under a Legion the same way cohort_*_spacing lays out
    # Centuries under a Cohort -- Cohort is no longer commanded (see
    # docs/architecture.md), so its position is auto-derived from the
    # Legion's own formation rather than addressed individually.
    legion_file_spacing: float = 50.0
    legion_rank_spacing: float = 30.0


@dataclass(frozen=True)
class PolicyConfig:
    loyalty: float = 0.85
    retreat_strength_frac: float = 0.4
    retreat_morale: float = 0.35
    aggression: float = 0.6
    # Distance at which CenturionPolicy switches from advancing toward the
    # enemy to actually issuing an Engage order -- see
    # policies/heuristic/century_fsm.py.
    engage_distance: float = 20.0
    # Beyond this distance, a Centurion gives up chasing a fleeing enemy and
    # reforms instead -- without a cap, pursuit never resolves once a target
    # is faster or already has a lead. See policies/heuristic/century_fsm.py.
    max_pursuit_distance: float = 60.0
    # In the command game: whether a Century told to hold fights from its ranks.
    # If not, it rushes any enemy who comes close.
    stands_fast: bool = True


@dataclass(frozen=True)
class FactionConfig:
    name: str
    soldier_class: SoldierClassConfig = field(default_factory=SoldierClassConfig)
    formation: FormationConfig = field(default_factory=FormationConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)


def load_faction_config(path: Path) -> FactionConfig:
    data = yaml.safe_load(path.read_text())
    return FactionConfig(
        name=data["name"],
        soldier_class=SoldierClassConfig(**data.get("soldier_class", {})),
        formation=FormationConfig(**data.get("formation", {})),
        policy=PolicyConfig(**data.get("policy", {})),
    )


def load_named_faction(name: str) -> FactionConfig:
    return load_faction_config(CONFIG_DIR / f"{name}.yaml")
