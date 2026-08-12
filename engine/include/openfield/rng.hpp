#pragma once

#include <cstdint>
#include <random>

namespace openfield {

// The simulation's only source of randomness. One instance per World, seeded
// independently (base_seed + instance_index by convention), so batched
// stepping is reproducible per instance regardless of thread scheduling.
// Nothing in engine/ may call rand() or construct its own engine.
class RNG {
 public:
  explicit RNG(uint64_t seed) : engine_(seed) {}

  float uniform(float lo, float hi) {
    std::uniform_real_distribution<float> dist(lo, hi);
    return dist(engine_);
  }

  bool bernoulli(float p) {
    std::bernoulli_distribution dist(p);
    return dist(engine_);
  }

 private:
  std::mt19937_64 engine_;
};

}  // namespace openfield
