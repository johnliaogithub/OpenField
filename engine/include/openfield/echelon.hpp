#pragma once

#include <cstdint>

namespace openfield {

// Echelon tree for v1: Legion -> Cohort -> Century -> (soldiers).
// Which echelons currently have an external command agent is a World-level
// config (World::commandedEchelons), not a property of the type -- see
// world.hpp. Adding a finer echelon later, or commanding Century directly,
// is an enum addition plus a config change, not a data-model rewrite.
enum class Echelon : uint8_t {
  Legion = 0,
  Cohort = 1,
  Century = 2,
};

}  // namespace openfield
