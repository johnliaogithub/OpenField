#pragma once

#include <cmath>
#include <cstdint>
#include <unordered_map>
#include <vector>

#include "openfield/soldier.hpp"
#include "openfield/types.hpp"

namespace openfield {

// A uniform grid over living soldiers' positions, rebuilt once per tick, used
// to bound combat/target-acquisition queries to a soldier's cell + 8
// neighbors instead of an O(n^2) scan over every soldier. Stores only ids --
// callers do their own exact-distance filtering against Soldier::position,
// so this stays decoupled from what a query is "for" (targeting, local
// support counting, and later a limited-FOV observation filter all reuse it).
class SpatialGrid {
 public:
  void rebuild(const std::vector<Soldier>& soldiers, float cellSize);

  // Calls visit(soldierId) once for every living soldier in `center`'s cell
  // and its 8 neighbors. Correct for any query radius <= the cellSize this
  // grid was last rebuilt with; callers still must check exact distance.
  template <typename Fn>
  void forEachNear(Vec2 center, Fn&& visit) const {
    const int ccx = cellCoord(center.x);
    const int ccy = cellCoord(center.y);
    for (int cx = ccx - 1; cx <= ccx + 1; ++cx) {
      for (int cy = ccy - 1; cy <= ccy + 1; ++cy) {
        const auto it = cells_.find(key(cx, cy));
        if (it == cells_.end()) continue;
        for (SoldierId id : it->second) visit(id);
      }
    }
  }

 private:
  int cellCoord(float v) const { return static_cast<int>(std::floor(v / cellSize_)); }
  static int64_t key(int cx, int cy) { return (static_cast<int64_t>(cx) << 32) ^ static_cast<uint32_t>(cy); }

  float cellSize_ = 1.0f;
  std::unordered_map<int64_t, std::vector<SoldierId>> cells_;
};

}  // namespace openfield
