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

inline constexpr float kWaveringHitChancePenalty = 0.10f;

}  // namespace openfield
