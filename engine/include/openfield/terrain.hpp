#pragma once

#include "openfield/types.hpp"

namespace openfield {

struct TerrainCell {
  float moveCostMultiplier = 1.0f;  // 1.0 = normal; >1 slower, <1 faster, never <= 0
  bool passable = true;
};

// v1 is a flat open field: every query returns the same cell. Movement and
// combat code always go through this interface rather than assuming
// moveCostMultiplier == 1.0 directly, so real terrain (elevation, rivers,
// forest) is a change localized to this class, not to movement/combat code.
class TerrainGrid {
 public:
  TerrainCell at(Vec2 /*position*/) const { return uniformCell_; }

 private:
  TerrainCell uniformCell_{};
};

}  // namespace openfield
