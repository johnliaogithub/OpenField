#pragma once

#include <cmath>
#include <cstdint>
#include <limits>

namespace openfield {

using SoldierId = uint32_t;
using UnitId = uint32_t;
using FactionId = uint32_t;

inline constexpr SoldierId kInvalidSoldier = std::numeric_limits<SoldierId>::max();
inline constexpr UnitId kInvalidUnit = std::numeric_limits<UnitId>::max();
inline constexpr FactionId kInvalidFaction = std::numeric_limits<FactionId>::max();

struct Vec2 {
  float x = 0.0f;
  float y = 0.0f;

  Vec2 operator+(const Vec2& o) const { return {x + o.x, y + o.y}; }
  Vec2 operator-(const Vec2& o) const { return {x - o.x, y - o.y}; }
  Vec2 operator*(float s) const { return {x * s, y * s}; }

  float length() const { return std::sqrt(x * x + y * y); }
  float dot(const Vec2& o) const { return x * o.x + y * o.y; }
};

inline Vec2 rotate(const Vec2& v, float radians) {
  const float c = std::cos(radians);
  const float s = std::sin(radians);
  return {v.x * c - v.y * s, v.x * s + v.y * c};
}

}  // namespace openfield
