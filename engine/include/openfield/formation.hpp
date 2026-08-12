#pragma once

#include <utility>
#include <vector>

#include "openfield/order.hpp"
#include "openfield/types.hpp"

namespace openfield {

// A rectangular block of ranks x files. Used two ways in v1, sharing the same
// slot math:
//  - At Century echelon: slotToSoldier holds real soldiers, spacing is
//    person-to-person (~1m).
//  - At Cohort echelon: slotToSoldier is unused; ranks/files/spacing instead
//    describe how the cohort's child Centuries are laid out relative to each
//    other (spacing on the order of a century's own footprint).
struct Formation {
  FormationType type = FormationType::Line;
  int ranks = 1;
  int files = 1;
  float rankSpacing = 1.0f;  // depth: meters between ranks
  float fileSpacing = 1.0f;  // width: meters between files
  Vec2 anchor{};             // cached/derived current world position (front-center reference)
  float facing = 0.0f;       // cached/derived current facing, radians from +x
  std::vector<SoldierId> slotToSoldier;  // size ranks*files; kInvalidSoldier where empty

  // Local-space (unrotated, unanchored) offset of a (rank, file) slot from the
  // formation's front-center reference point. Rank 0 is the front rank;
  // higher ranks sit behind (negative local x). Files are centered on the
  // midline (local y).
  Vec2 slotOffset(int rank, int file) const {
    const float centeredFile = static_cast<float>(file) - (static_cast<float>(files - 1) / 2.0f);
    return {-static_cast<float>(rank) * rankSpacing, centeredFile * fileSpacing};
  }

  // World-space position of a slot given this formation's current anchor/facing.
  Vec2 slotWorldPosition(int rank, int file) const { return anchor + rotate(slotOffset(rank, file), facing); }

  // Fraction of slots holding a soldier id other than kInvalidSoldier. Does
  // not know about hp -- "alive" filtering is a World-level concern (M2+)
  // since Formation has no access to Soldier state.
  float integrity() const;
};

// Maps a linear child/soldier index (0..count-1) to a (rank, file) coordinate,
// filling files left-to-right within a rank before moving to the next rank.
std::pair<int, int> rankFileForIndex(int index, int files);

}  // namespace openfield
