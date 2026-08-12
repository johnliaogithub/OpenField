#pragma once

#include <condition_variable>
#include <cstddef>
#include <functional>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>

namespace openfield {

// A small fixed-size worker pool for embarrassingly-parallel batches --
// specifically, stepping N independent Worlds in bindings::step_batch, safe
// because every World owns all of its own state (see world.hpp). Workers
// are created once and reused across calls; parallelFor blocks the caller
// until the whole batch completes, so this stays a pure "parallel for", not
// a general async task queue.
class ThreadPool {
 public:
  explicit ThreadPool(size_t numThreads);
  ~ThreadPool();

  ThreadPool(const ThreadPool&) = delete;
  ThreadPool& operator=(const ThreadPool&) = delete;

  // Calls fn(i) for every i in [0, count), across the pool, and blocks until
  // all calls have returned.
  void parallelFor(size_t count, const std::function<void(size_t)>& fn);

 private:
  void workerLoop();

  std::vector<std::thread> workers_;
  std::queue<std::function<void()>> tasks_;
  std::mutex queueMutex_;
  std::condition_variable taskAvailable_;
  std::condition_variable taskDone_;
  size_t pendingTasks_ = 0;
  bool stop_ = false;
};

}  // namespace openfield
