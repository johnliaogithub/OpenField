"""Heuristic General (Legion) policy (the Roman side, in v1).

Deliberately simple: mostly just orders the whole Legion to advance and
engage, with a retreat override if the Legion's aggregate strength or morale
has collapsed. This is the "VLM" layer -- its action is free-text
(`spaces.Text`, see spaces.py), standing behind the exact same Policy
interface a learned VLM will use later (see policies/base.py). The real
tactical decision-making (when to actually close to melee, whether to obey)
happens at the Centurion level below -- see century_fsm.py.
"""

from __future__ import annotations

from typing import Any


class GeneralPolicy:
    def __init__(self, retreat_strength_frac: float = 0.3, retreat_morale: float = 0.25) -> None:
        self.retreat_strength_frac = retreat_strength_frac
        self.retreat_morale = retreat_morale

    def reset(self) -> None:
        pass

    def act(self, agent: str, observation: dict[str, Any]) -> str:
        del agent
        self_unit = observation["self_unit"]
        strength = float(self_unit["strength_frac"][0])
        morale = float(self_unit["avg_morale"][0])

        if strength < self.retreat_strength_frac or morale < self.retreat_morale:
            return "Retreat! Fall back and regroup."
        return "Advance and engage the enemy."
