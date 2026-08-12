#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include "openfield/formation.hpp"

using namespace openfield;
using Catch::Approx;

TEST_CASE("rankFileForIndex fills files before advancing rank", "[formation]") {
  CHECK(rankFileForIndex(0, 4) == std::pair{0, 0});
  CHECK(rankFileForIndex(3, 4) == std::pair{0, 3});
  CHECK(rankFileForIndex(4, 4) == std::pair{1, 0});
  CHECK(rankFileForIndex(7, 4) == std::pair{1, 3});
}

TEST_CASE("slotOffset centers files around the formation's midline", "[formation]") {
  Formation f;
  f.files = 4;
  f.fileSpacing = 1.0f;

  CHECK(f.slotOffset(0, 0).y == Approx(-1.5f));
  CHECK(f.slotOffset(0, 3).y == Approx(1.5f));
  CHECK(f.slotOffset(0, 0).x == Approx(0.0f));
}

TEST_CASE("slotOffset moves rearward with rank", "[formation]") {
  Formation f;
  f.files = 1;
  f.rankSpacing = 2.0f;

  CHECK(f.slotOffset(0, 0).x == Approx(0.0f));
  CHECK(f.slotOffset(2, 0).x == Approx(-4.0f));
}

TEST_CASE("slotWorldPosition applies anchor and facing", "[formation]") {
  Formation f;
  f.files = 1;
  f.rankSpacing = 1.0f;
  f.anchor = {10.0f, 5.0f};
  f.facing = 0.0f;

  CHECK(f.slotWorldPosition(1, 0).x == Approx(9.0f));
  CHECK(f.slotWorldPosition(1, 0).y == Approx(5.0f));
}

TEST_CASE("integrity reflects filled slot fraction", "[formation]") {
  Formation f;
  f.slotToSoldier = {0, kInvalidSoldier, 2, kInvalidSoldier};
  CHECK(f.integrity() == Approx(0.5f));
}
