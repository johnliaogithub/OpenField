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

  // Calls visit(soldierId) once for every living soldier within `radius` of
  // `center` -- more precisely, every soldier in the block of cells needed
  // to guarantee that coverage, so callers still must check exact distance.
  // The cell neighborhood scanned scales with `radius / cellSize_`, so a
  // grid built with a small cell size stays cheap for the common case of
  // small-radius queries (melee range, a few local-support meters) while
  // still being usable, at a wider scan, for the rare long-radius one
  // (missile range) -- a single fixed 3x3 neighborhood would instead force
  // every query to pay for whatever the *largest* radius any caller ever
  // needs, which used to be missile range (~15m) even though the
  // overwhelming majority of calls only needed ~1.5-6m. See
  // docs/architecture.md.
  template <typename Fn>
  void forEachNear(Vec2 center, float radius, Fn&& visit) const {
    const int ccx = cellCoord(center.x);
    const int ccy = cellCoord(center.y);
    const int span = std::max(1, static_cast<int>(std::ceil(radius / cellSize_)));
    for (int cx = ccx - span; cx <= ccx + span; ++cx) {
      for (int cy = ccy - span; cy <= ccy + span; ++cy) {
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
