#include "openfield/combat.hpp"

#include <algorithm>
#include <cmath>

#include "openfield/morale.hpp"

namespace openfield {

namespace {

constexpr float kPi = 3.14159265358979323846f;

constexpr float kBaseHitChance = 0.5f;
constexpr float kMinHitChance = 0.05f;
constexpr float kMaxHitChance = 0.95f;
constexpr float kSideFlankBonus = 0.15f;
constexpr float kRearFlankBonus = 0.30f;
constexpr float kTestudoMissileBlockMultiplier = 2.5f;
constexpr float kLocalSupportPerSoldier = 0.02f;
constexpr float kLocalSupportCap = 0.20f;
constexpr float kMaxFatigueCombatPenalty = 0.15f;
// A blow at the back of a man running away, who neither sees nor turns it.
constexpr float kFleeingDamage = 2.0f;
// A man jammed against his own comrades can't swing or bring his shield round.
constexpr float kCrushAttackPenalty = 0.20f;
constexpr float kCrushDefensePenalty = 0.15f;

float fatigueCombatPenalty(float fatigue) { return kMaxFatigueCombatPenalty * std::clamp(fatigue, 0.0f, 1.0f); }

// 0 = frontal, kSideFlankBonus = side, kRearFlankBonus = rear, based on the
// angle between the defender's facing and the direction the attack comes from.
float flankBonus(const Soldier& attacker, const Soldier& defender, bool* outIsFrontal) {
  const Vec2 toAttacker = attacker.position - defender.position;
  const float attackAngle = std::atan2(toAttacker.y, toAttacker.x);
  float delta = attackAngle - defender.facing;
  while (delta > kPi) delta -= 2.0f * kPi;
  while (delta < -kPi) delta += 2.0f * kPi;
  const float absDelta = std::fabs(delta);

  if (absDelta <= kPi / 4.0f) {
    *outIsFrontal = true;
    return 0.0f;
  }
  *outIsFrontal = false;
  if (absDelta <= 3.0f * kPi / 4.0f) return kSideFlankBonus;
  return kRearFlankBonus;
}

float shieldBlockModifier(const SoldierClass& defenderClass, FormationType defenderFormationType, bool isMissile,
                           bool isFrontal) {
  if (!isFrontal) return 0.0f;  // shields don't help against attacks from the side or rear
  float block = defenderClass.shieldBlock;
  if (isMissile && defenderFormationType == FormationType::Testudo) block *= kTestudoMissileBlockMultiplier;
  return block;
}

float localSupportBonus(int localAttackerAllies, int localDefenderAllies) {
  const float raw = kLocalSupportPerSoldier * static_cast<float>(localAttackerAllies - localDefenderAllies);
  return std::clamp(raw, -kLocalSupportCap, kLocalSupportCap);
}

}  // namespace

AttackOutcome resolveAttack(const Soldier& attacker, const SoldierClass& attackerClass, const Soldier& defender,
                             const SoldierClass& defenderClass, FormationType defenderFormationType, bool isMissile,
                             int localAttackerAllies, int localDefenderAllies, RNG& rng, float attackerCrush,
                             float defenderCrush) {
  bool isFrontal = true;
  const float flank = flankBonus(attacker, defender, &isFrontal);
  const float shieldBlock = shieldBlockModifier(defenderClass, defenderFormationType, isMissile, isFrontal);
  const float waveringPenalty = attacker.morale < kWaveringMoraleThreshold ? kWaveringHitChancePenalty : 0.0f;

  const float hitChance = std::clamp(
      kBaseHitChance + attackerClass.skill - shieldBlock - defenderClass.armorReduction * 0.5f + flank -
          fatigueCombatPenalty(attacker.fatigue) + fatigueCombatPenalty(defender.fatigue) -
          kCrushAttackPenalty * attackerCrush + kCrushDefensePenalty * defenderCrush +
          localSupportBonus(localAttackerAllies, localDefenderAllies) - waveringPenalty,
      kMinHitChance, kMaxHitChance);

  AttackOutcome outcome;
  outcome.wasFlank = !isFrontal;
  outcome.hit = rng.bernoulli(hitChance);
  if (!outcome.hit) return outcome;

  const float baseDamage = isMissile ? attackerClass.missileDamage : attackerClass.meleeDamage;
  const float impact = !isMissile && attacker.momentum > 0.0f ? 1.0f + attackerClass.chargeImpact : 1.0f;
  const float helpless = defender.state == SoldierState::Routing ? kFleeingDamage : 1.0f;
  outcome.damage = baseDamage * impact * helpless * rng.uniform(0.7f, 1.3f) * (1.0f - defenderClass.armorReduction);
  return outcome;
}

}  // namespace openfield
