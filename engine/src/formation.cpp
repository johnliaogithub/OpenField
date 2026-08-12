#include "openfield/formation.hpp"

#include <algorithm>

namespace openfield {

float Formation::integrity() const {
  if (slotToSoldier.empty()) return 0.0f;
  const auto filled = std::count_if(slotToSoldier.begin(), slotToSoldier.end(),
                                     [](SoldierId id) { return id != kInvalidSoldier; });
  return static_cast<float>(filled) / static_cast<float>(slotToSoldier.size());
}

std::pair<int, int> rankFileForIndex(int index, int files) {
  if (files <= 0) return {index, 0};
  return {index / files, index % files};
}

}  // namespace openfield
