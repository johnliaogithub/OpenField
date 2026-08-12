"""The Policy interface every commanded unit's decision-maker implements --
heuristic (all of v1) or, later, learned. This is the exact seam a future
TorchVLMPolicy / TorchVLCPolicy plugs into; env.py and the action/observation
schema don't change when that happens.
"""

from __future__ import annotations

from typing import Any, Protocol


class Policy(Protocol):
    def act(self, agent: str, observation: dict[str, Any]) -> dict[str, Any]:
        """Return an action dict matching env.action_space(agent)."""
        ...

    def reset(self) -> None:
        """Called once per episode, before the first act() call. Stateless
        policies can leave this as a no-op."""
        ...
