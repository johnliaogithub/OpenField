"""Agent id scheme. Generated from which echelons a scenario commands, not
hardcoded -- adding a newly-commanded echelon (e.g. Century) later needs no
change here, only a config + policy change. See docs/architecture.md.
"""

from __future__ import annotations

import zlib

from openfield import _openfield_core as core


def make_agent_id(echelon: core.Echelon, faction_index: int, unit_index: int) -> str:
    return f"{echelon.name.lower()}_{faction_index}_{unit_index}"


def deterministic_seed(text: str) -> int:
    """A stable string -> int seed. Python's built-in hash() is randomized
    per-process (PYTHONHASHSEED) for security, so seeding a policy's RNG from
    hash(agent_id) silently makes runs non-reproducible across separate
    process invocations even when env.reset(seed=X) itself is fully
    deterministic -- use this instead anywhere an agent id needs to become a
    policy seed."""
    return zlib.crc32(text.encode())
