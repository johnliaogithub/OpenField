"""Vectorized stepping: batches N independent battle instances and steps
their C++ Worlds in one call (`core.step_batch`), which parallelizes across a
thread pool with the GIL released once per internal tick -- the entire
reason every World is fully self-contained (see docs/architecture.md).

Deliberately reuses OpenFieldParallelEnv's per-instance internals (action
translation, observation building, reward computation, termination check)
rather than duplicating them: the only thing this class does differently is
replace N sequential `world.step()` calls with one batched
`core.step_batch()` call.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from openfield import _openfield_core as core
from openfield.env import OpenFieldParallelEnv
from openfield.scenario import ScenarioSpec

StepResult = tuple[
    dict[str, Any], dict[str, float], dict[str, bool], dict[str, bool], dict[str, Any]
]


class VectorOpenFieldEnv:
    def __init__(
        self,
        scenario: ScenarioSpec | None = None,
        num_envs: int = 8,
        ticks_per_step: int = 10,
        dt: float = 0.2,
        max_steps: int = 300,
        base_seed: int = 0,
    ) -> None:
        self.num_envs = num_envs
        self.base_seed = base_seed
        self.ticks_per_step = ticks_per_step
        self.dt = dt
        self.max_steps = max_steps
        self._scenario_template = scenario or ScenarioSpec()

        self.envs: list[OpenFieldParallelEnv] = [
            self._make_env(self.base_seed + i) for i in range(num_envs)
        ]
        self.possible_agents = list(self.envs[0].possible_agents)

    def _make_env(self, seed: int) -> OpenFieldParallelEnv:
        scenario = dataclasses.replace(self._scenario_template, seed=seed)
        return OpenFieldParallelEnv(
            scenario=scenario,
            ticks_per_step=self.ticks_per_step,
            dt=self.dt,
            max_steps=self.max_steps,
        )

    def reset(self, seed: int | None = None) -> list[dict[str, Any]]:
        observations = []
        for i, env in enumerate(self.envs):
            instance_seed = (seed + i) if seed is not None else None
            obs, _infos = env.reset(seed=instance_seed)
            observations.append(obs)
        return observations

    def step(self, actions_batch: list[dict[str, Any]]) -> list[StepResult]:
        if len(actions_batch) != len(self.envs):
            raise ValueError("actions_batch must have one entry per environment instance")

        # Translate actions per-instance (pure Python, cheap), but don't step
        # yet -- the actual world.step() call is batched below.
        step_inputs_batch = [
            [env._action_to_step_input(agent, action) for agent, action in actions.items()]
            for env, actions in zip(self.envs, actions_batch, strict=True)
        ]
        worlds = [env.world for env in self.envs]

        accumulated_events: list[list[core.CombatEvent]] = [[] for _ in self.envs]
        for tick_index in range(self.ticks_per_step):
            orders_batch = step_inputs_batch if tick_index == 0 else [[] for _ in self.envs]
            core.step_batch(worlds, orders_batch, self.dt)
            for i, env in enumerate(self.envs):
                accumulated_events[i].extend(env.world.events())

        results: list[StepResult] = []
        for env, events in zip(self.envs, accumulated_events, strict=True):
            env._steps_elapsed += 1
            terminated = env._battle_decided()
            truncated = env._steps_elapsed >= env.max_steps

            observations = {agent: env._build_observation(agent) for agent in env.agents}
            rewards = env._compute_rewards(events)
            terminations = {agent: terminated for agent in env.agents}
            truncations = {agent: truncated for agent in env.agents}
            infos = {agent: {} for agent in env.agents}

            if terminated or truncated:
                env.agents = []

            results.append((observations, rewards, terminations, truncations, infos))

        return results
