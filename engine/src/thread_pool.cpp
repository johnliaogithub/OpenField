#include "openfield/thread_pool.hpp"

namespace openfield {

ThreadPool::ThreadPool(size_t numThreads) {
  for (size_t i = 0; i < numThreads; ++i) {
    workers_.emplace_back([this] { workerLoop(); });
  }
}

ThreadPool::~ThreadPool() {
  {
    std::lock_guard<std::mutex> lock(queueMutex_);
    stop_ = true;
  }
  taskAvailable_.notify_all();
  for (std::thread& worker : workers_) worker.join();
}

void ThreadPool::workerLoop() {
  while (true) {
    std::function<void()> task;
    {
      std::unique_lock<std::mutex> lock(queueMutex_);
      taskAvailable_.wait(lock, [this] { return stop_ || !tasks_.empty(); });
      if (stop_ && tasks_.empty()) return;
      task = std::move(tasks_.front());
      tasks_.pop();
    }
    task();
    {
      std::lock_guard<std::mutex> lock(queueMutex_);
      --pendingTasks_;
      if (pendingTasks_ == 0) taskDone_.notify_all();
    }
  }
}

void ThreadPool::parallelFor(size_t count, const std::function<void(size_t)>& fn) {
  if (count == 0) return;
  {
    std::lock_guard<std::mutex> lock(queueMutex_);
    pendingTasks_ = count;
    for (size_t i = 0; i < count; ++i) {
      tasks_.push([&fn, i] { fn(i); });
    }
  }
  taskAvailable_.notify_all();

  std::unique_lock<std::mutex> lock(queueMutex_);
  taskDone_.wait(lock, [this] { return pendingTasks_ == 0; });
}

}  // namespace openfield
