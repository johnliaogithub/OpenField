#pragma once

#include "openfield/types.hpp"

namespace openfield {

enum class OrderType : uint8_t {
  Hold = 0,
  MoveTo = 1,
  ChangeFormation = 2,
  Engage = 3,
  Retreat = 4,
  Face = 5,
};

enum class FormationType : uint8_t {
  Line = 0,
  Column = 1,
  Testudo = 2,
};

// The only channel decision-logic (heuristic today, learned later) enters the
// simulation through, at any echelon. A Unit's currentOrder is what it is
// actually doing; receivedOrder (see unit.hpp) is what a superior asked for.
// The two are allowed to differ -- see docs/architecture.md on command
// compliance.
inline constexpr float kPursueAggression = 0.9f;

struct UnitOrder {
  OrderType type = OrderType::Hold;
  Vec2 targetPosition{};
  float targetFacing = 0.0f;
  FormationType formationType = FormationType::Line;
  UnitId engageTarget = kInvalidUnit;
  // How readily men leave their place to reach an enemy; 0 = never. With Engage,
  // from kPursueAggression up they also run down men who are fleeing.
  float aggression = 0.5f;

  bool isPursuit() const { return type == OrderType::Engage && aggression >= kPursueAggression; }
};

}  // namespace openfield
