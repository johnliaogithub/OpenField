"""A Policy that samples uniformly from each agent's action space. Exists to
exercise the full env.step() interface end-to-end (M4) before any real
decision logic (heuristic FSMs land in M5) -- if a RandomPolicy can drive a
complete episode, the interface itself is proven, independent of how good
any particular policy's decisions are.
"""

from __future__ import annotations

from typing import Any

from gymnasium.spaces import Space


class RandomPolicy:
    def __init__(self, action_space: Space, seed: int | None = None) -> None:
        self._action_space = action_space
        if seed is not None:
            self._action_space.seed(seed)

    def act(self, agent: str, observation: dict[str, Any]) -> dict[str, Any]:
        del agent, observation
        return self._action_space.sample()

    def reset(self) -> None:
        pass
