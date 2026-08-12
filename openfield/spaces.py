"""gymnasium.spaces definitions for the OpenField agent-facing API.

Two different action shapes now, matching the two commanded echelons:
- General (Legion): a free-text language order (`general_action_space`) --
  the VLM layer. Communicates intent, not precise mechanics.
- Centurion (Century): the existing precise, structured order
  (`unit_order_space`) -- the VLC layer, and the only thing the engine's
  movement/combat code ever actually consumes.

Cohort has no action space at all: it's a non-commanded pass-through (see
docs/architecture.md). Observations are agent-scoped aggregates only -- never
a raw per-soldier array.
"""

from __future__ import annotations

import string

import numpy as np
from gymnasium import spaces

from openfield import _openfield_core as core

POSITION_BOUND = 2000.0  # meters; generous for v1 battle scales
FACING_BOUND = float(np.pi)

MAX_CHILDREN = 8
MAX_VISIBLE = 8
EVENT_WINDOW = 8

MESSAGE_MAX_LENGTH = 300
MESSAGE_CHARSET = string.ascii_letters + string.digits + " .,!'-"

_N_ORDER_TYPES = len(core.OrderType.__members__)
_N_FORMATION_TYPES = len(core.FormationType.__members__)
_N_UNIT_STATES = len(core.UnitState.__members__)


def general_action_space() -> spaces.Text:
    """The General's action: a free-text order to the whole Legion. A
    fixed, deliberately dumb keyword bridge (env.py's
    `_translate_general_message`) turns this into a coarse structured order
    so the engine has something to geometrically propagate down to Cohorts
    and Centuries -- the real interpretation happens at the Centurion level,
    which sees this same raw text in its own observation.
    """
    return spaces.Text(min_length=0, max_length=MESSAGE_MAX_LENGTH, charset=MESSAGE_CHARSET)


def unit_order_space() -> spaces.Dict:
    """The Centurion's action: a precise, structured order. This is the only
    action shape the engine's movement/combat code ever consumes -- see
    docs/architecture.md.

    `engage_target` is an index into that step's observed `enemy_units` list
    (0 = none/auto), not a raw engine unit id -- the env resolves it.
    """
    return spaces.Dict(
        {
            "order_type": spaces.Discrete(_N_ORDER_TYPES),
            "target_position": spaces.Box(
                -POSITION_BOUND, POSITION_BOUND, shape=(2,), dtype=np.float32
            ),
            "target_facing": spaces.Box(-FACING_BOUND, FACING_BOUND, shape=(1,), dtype=np.float32),
            "formation_type": spaces.Discrete(_N_FORMATION_TYPES),
            "engage_target": spaces.Discrete(MAX_VISIBLE + 1),
            "aggression": spaces.Box(0.0, 1.0, shape=(1,), dtype=np.float32),
        }
    )


def unit_observation_space(
    max_children: int = MAX_CHILDREN,
    max_visible: int = MAX_VISIBLE,
    event_window: int = EVENT_WINDOW,
) -> spaces.Dict:
    """Same shape for every echelon. `child_units`/`child_mask` are all-zero
    at a leaf echelon (Century, in v1). Row layout for the child/friendly/
    enemy blocks is `[x, y, strength_frac, avg_morale, state]`; bounds are
    kept uniform per-Box for simplicity even though only the first two
    columns need the full position range.
    """
    self_unit = spaces.Dict(
        {
            "position": spaces.Box(-POSITION_BOUND, POSITION_BOUND, shape=(2,), dtype=np.float32),
            "facing": spaces.Box(-FACING_BOUND, FACING_BOUND, shape=(1,), dtype=np.float32),
            "formation_type": spaces.Discrete(_N_FORMATION_TYPES),
            "strength_frac": spaces.Box(0.0, 1.0, shape=(1,), dtype=np.float32),
            "avg_morale": spaces.Box(0.0, 1.0, shape=(1,), dtype=np.float32),
            "avg_fatigue": spaces.Box(0.0, 1.0, shape=(1,), dtype=np.float32),
            "state": spaces.Discrete(_N_UNIT_STATES),
        }
    )
    # What this unit's chain of superiors most recently communicated:
    # `received_order` is the coarse structured position auto-derived down
    # through any non-commanded pass-through layers (Cohort, in v1) -- a
    # geometric anchor, not a decision. `general_message` is the General's
    # raw language order, unmodified -- only a Centurion's observation has
    # this be anything other than an empty string (Legion has no superior).
    received_order = spaces.Dict(
        {
            "order_type": spaces.Discrete(_N_ORDER_TYPES),
            "target_position": spaces.Box(
                -POSITION_BOUND, POSITION_BOUND, shape=(2,), dtype=np.float32
            ),
            "target_facing": spaces.Box(-FACING_BOUND, FACING_BOUND, shape=(1,), dtype=np.float32),
            "formation_type": spaces.Discrete(_N_FORMATION_TYPES),
            "aggression": spaces.Box(0.0, 1.0, shape=(1,), dtype=np.float32),
        }
    )
    general_message = spaces.Text(
        min_length=0, max_length=MESSAGE_MAX_LENGTH, charset=MESSAGE_CHARSET
    )

    return spaces.Dict(
        {
            "self_unit": self_unit,
            "received_order": received_order,
            "general_message": general_message,
            "child_units": spaces.Box(
                -POSITION_BOUND, POSITION_BOUND, shape=(max_children, 5), dtype=np.float32
            ),
            "child_mask": spaces.MultiBinary(max_children),
            "friendly_units": spaces.Box(
                -POSITION_BOUND, POSITION_BOUND, shape=(max_visible, 5), dtype=np.float32
            ),
            "friendly_mask": spaces.MultiBinary(max_visible),
            "enemy_units": spaces.Box(
                -POSITION_BOUND, POSITION_BOUND, shape=(max_visible, 5), dtype=np.float32
            ),
            "enemy_mask": spaces.MultiBinary(max_visible),
            "recent_events": spaces.Box(-1e6, 1e6, shape=(event_window, 4), dtype=np.float32),
            "sim_time": spaces.Box(0.0, np.inf, shape=(1,), dtype=np.float32),
        }
    )
