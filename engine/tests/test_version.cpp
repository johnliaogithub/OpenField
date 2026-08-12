#include <catch2/catch_test_macros.hpp>
#include <string>

#include "openfield/version.hpp"

TEST_CASE("core reports a non-empty version string", "[version]") {
  REQUIRE(std::string(openfield::version()).size() > 0);
}
