#include "openfield/spatial_grid.hpp"

namespace openfield {

void SpatialGrid::rebuild(const std::vector<Soldier>& soldiers, float cellSize) {
  cellSize_ = cellSize > 0.0f ? cellSize : 1.0f;
  cells_.clear();
  for (const Soldier& soldier : soldiers) {
    if (soldier.state == SoldierState::Dead) continue;
    cells_[key(cellCoord(soldier.position.x), cellCoord(soldier.position.y))].push_back(soldier.id);
  }
}

}  // namespace openfield
