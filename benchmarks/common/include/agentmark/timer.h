#pragma once

#include <chrono>
#include <cstdint>

namespace agentmark {

using clock_t = std::chrono::steady_clock;
using time_point_t = clock_t::time_point;
using duration_ms = std::chrono::duration<double, std::milli>;

inline time_point_t now() { return clock_t::now(); }

inline double elapsed_ms(time_point_t start, time_point_t end) {
  return std::chrono::duration_cast<duration_ms>(end - start).count();
}

}  // namespace agentmark
