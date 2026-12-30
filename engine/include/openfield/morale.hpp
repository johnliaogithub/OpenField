#pragma once

namespace openfield {

// Ground-truth morale thresholds and shock/regen rates, shared between
// combat resolution (the Wavering hit-chance penalty) and World::stepMorale
// (Routing/rally/Broken transitions). Morale is simulated per soldier, not
// set by any commander -- see docs/architecture.md on command compliance for
// why this is deliberate. Reasonable placeholders, not calibrated -- see
// docs/combat_formulas.md.

inline constexpr float kWaveringMoraleThreshold = 0.35f;  // worse hit chance, won't start new engagements
inline constexpr float kRoutMoraleThreshold = 0.15f;      // flees, ignores formation slot
inline constexpr float kRallyMoraleThreshold = 0.30f;     // hysteresis above the rout line, stops fleeing

inline constexpr float kBrokenRoutingFraction = 0.5f;  // fraction of a Century routing before it's Broken

inline constexpr float kMoraleRegenPerSecond = 0.02f;
inline constexpr float kMoraleShockHitTaken = 0.08f;
inline constexpr float kMoraleShockAllyDeath = 0.05f;
inline constexpr float kMoraleShockAllyRouting = 0.03f;
inline constexpr float kMoraleShockRadius = 6.0f;
inline constexpr float kBrokenMoralePenaltyPerSecond = 0.10f;

// Morale isn't only ever drained by bad news -- landing a hit or seeing an
// ally land a killing blow is genuinely encouraging, not just "absence of a
// shock." Without these, morale in a symmetric fight only ever trended
// downward for *everyone* regardless of who was actually winning locally
// (both hit-taken and ally-death shocks apply purely to the receiving side,
// with nothing on the other side of the exchange to offset them), which is
// why identical forces along a long front routed everywhere roughly
// together rather than the side actually losing a given local exchange
// breaking while the side actually winning it held. Smaller than their
// negative counterparts: being attacked is more viscerally alarming than
// attacking successfully is reassuring. See docs/combat_formulas.md.
inline constexpr float kMoraleBoostHitLanded = 0.04f;
inline constexpr float kMoraleBoostAllyKill = 0.03f;

inline constexpr float kWaveringHitChancePenalty = 0.10f;

}  // namespace openfield
