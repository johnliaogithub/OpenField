#include <catch2/catch_test_macros.hpp>
#include <vector>

#include "openfield/thread_pool.hpp"
#include "openfield/world.hpp"

using namespace openfield;

namespace {

constexpr float kPi = 3.14159265358979323846f;

World buildScenario(uint64_t seed) {
  World world(seed);
  const FactionId factionA = world.addFaction();
  const FactionId factionB = world.addFaction();
  const uint16_t soldierClass = world.registerSoldierClass(SoldierClass{});

  const UnitId legionA = world.addUnit(factionA, Echelon::Legion, kInvalidUnit);
  const UnitId cohortA = world.addUnit(factionA, Echelon::Cohort, legionA);
  const UnitId centuryA = world.addUnit(factionA, Echelon::Century, cohortA);

  const UnitId legionB = world.addUnit(factionB, Echelon::Legion, kInvalidUnit);
  const UnitId cohortB = world.addUnit(factionB, Echelon::Cohort, legionB);
  const UnitId centuryB = world.addUnit(factionB, Echelon::Century, cohortB);

  for (int i = 0; i < 8; ++i) {
    world.addSoldier(centuryA, Vec2{0.0f, static_cast<float>(i)}, 0.0f, soldierClass);
    world.addSoldier(centuryB, Vec2{2.0f, static_cast<float>(i)}, kPi, soldierClass);
  }
  world.setFormation(centuryA, FormationType::Line, 1, 8, 1.2f, 1.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(centuryB, FormationType::Line, 1, 8, 1.2f, 1.0f, Vec2{2.0f, 0.0f}, kPi);
  world.setFormation(cohortA, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{0.0f, 0.0f}, 0.0f);
  world.setFormation(cohortB, FormationType::Line, 1, 1, 20.0f, 15.0f, Vec2{2.0f, 0.0f}, kPi);
  world.setCommandedEchelons({Echelon::Legion, Echelon::Cohort});
  return world;
}

// By buildScenario's fixed construction order: legionA=0, cohortA=1,
// centuryA=2, legionB=3, cohortB=4, centuryB=5.
std::vector<UnitStepInput> engageInputs() {
  UnitOrder engageA;
  engageA.type = OrderType::Engage;
  engageA.targetPosition = {2.0f, 0.0f};

  UnitOrder engageB;
  engageB.type = OrderType::Engage;
  engageB.targetPosition = {0.0f, 0.0f};
  engageB.targetFacing = kPi;

  UnitStepInput inputA;
  inputA.unit = 1;
  inputA.ownOrder = engageA;

  UnitStepInput inputB;
  inputB.unit = 4;
  inputB.ownOrder = engageB;

  return {inputA, inputB};
}

bool worldsMatch(const World& a, const World& b) {
  if (a.soldiers().size() != b.soldiers().size()) return false;
  for (size_t i = 0; i < a.soldiers().size(); ++i) {
    const Soldier& sa = a.soldiers()[i];
    const Soldier& sb = b.soldiers()[i];
    if (sa.position.x != sb.position.x || sa.position.y != sb.position.y) return false;
    if (sa.hp != sb.hp) return false;
    if (sa.morale != sb.morale) return false;
    if (sa.state != sb.state) return false;
  }
  return true;
}

}  // namespace

TEST_CASE("repeated runs with the same seed produce identical trajectories", "[determinism]") {
  World worldA = buildScenario(/*seed=*/123);
  World worldB = buildScenario(/*seed=*/123);

  for (int i = 0; i < 100; ++i) {
    worldA.step(engageInputs(), 0.2f);
    worldB.step(engageInputs(), 0.2f);
  }

  CHECK(worldsMatch(worldA, worldB));
}

TEST_CASE("stepping worlds through a thread pool matches stepping them one at a time", "[determinism]") {
  std::vector<World> sequential;
  std::vector<World> parallelStepped;
  for (uint64_t seed : {1, 2, 3, 4, 5, 6, 7, 8}) {
    sequential.push_back(buildScenario(seed));
    parallelStepped.push_back(buildScenario(seed));
  }

  ThreadPool pool(4);
  for (int tick = 0; tick < 50; ++tick) {
    for (World& world : sequential) {
      world.step(engageInputs(), 0.2f);
    }
    pool.parallelFor(parallelStepped.size(),
                      [&](size_t i) { parallelStepped[i].step(engageInputs(), 0.2f); });
  }

  REQUIRE(sequential.size() == parallelStepped.size());
  for (size_t i = 0; i < sequential.size(); ++i) {
    CHECK(worldsMatch(sequential[i], parallelStepped[i]));
  }
}
