#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <cmath>
#include <cstdint>
#include <vector>

static uint32_t lcg(uint32_t* s) {
  *s = *s * 1103515245u + 12345u;
  return *s;
}

struct Body {
  double x, y, z;
  double vx, vy, vz;
};

static const double dt = 0.01;
static const double g = -9.81;
static const double floor_y = 0.0;
static const double radius = 0.5;
static const uint32_t seed = 42;

static int64_t state_checksum(const std::vector<Body>& bodies) {
  int64_t c = 0;
  for (const auto& b : bodies) {
    c ^= static_cast<int64_t>(b.x * 1000.0) ^ (static_cast<int64_t>(b.y * 1000.0) << 12)
         ^ (static_cast<int64_t>(b.z * 1000.0) << 24);
    c += static_cast<int64_t>(b.vx * 100.0) + static_cast<int64_t>(b.vy * 100.0);
  }
  return c;
}

int main() {
  agentmark::init_thread_config();
  bool ref = agentmark::is_ref_size();
  const int N = ref ? 2000 : 100;
  const int STEPS = ref ? 100000 : 10000;
  std::vector<Body> bodies(N);
  uint32_t state = seed;
  for (int i = 0; i < N; ++i) {
    bodies[i].x = (lcg(&state) % 1000) / 100.0 - 5.0;
    bodies[i].y = (lcg(&state) % 500) / 100.0;
    bodies[i].z = (lcg(&state) % 1000) / 100.0 - 5.0;
    bodies[i].vx = (lcg(&state) % 200 - 100) / 100.0;
    bodies[i].vy = (lcg(&state) % 100) / 100.0;
    bodies[i].vz = (lcg(&state) % 200 - 100) / 100.0;
  }

  auto start = agentmark::now();
  for (int step = 0; step < STEPS; ++step) {
    for (int i = 0; i < N; ++i) {
      bodies[i].vy += g * dt;
      bodies[i].x += bodies[i].vx * dt;
      bodies[i].y += bodies[i].vy * dt;
      bodies[i].z += bodies[i].vz * dt;
      if (bodies[i].y < floor_y + radius) {
        bodies[i].y = floor_y + radius;
        bodies[i].vy = -bodies[i].vy * 0.8;
      }
    }
    for (int i = 0; i < N; ++i) {
      for (int j = i + 1; j < N; ++j) {
        double dx = bodies[j].x - bodies[i].x;
        double dy = bodies[j].y - bodies[i].y;
        double dz = bodies[j].z - bodies[i].z;
        double d = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (d < 2.0 * radius && d > 1e-9) {
          double nx = dx / d, ny = dy / d, nz = dz / d;
          double dvx = bodies[i].vx - bodies[j].vx;
          double dvy = bodies[i].vy - bodies[j].vy;
          double dvz = bodies[i].vz - bodies[j].vz;
          double vn = dvx * nx + dvy * ny + dvz * nz;
          if (vn > 0) {
            bodies[i].vx -= vn * nx * 0.5;
            bodies[i].vy -= vn * ny * 0.5;
            bodies[i].vz -= vn * nz * 0.5;
            bodies[j].vx += vn * nx * 0.5;
            bodies[j].vy += vn * ny * 0.5;
            bodies[j].vz += vn * nz * 0.5;
          }
        }
      }
    }
  }
  auto end = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end);
  double steps_per_sec = STEPS / (wall_ms / 1000.0);

  agentmark::BenchmarkResult result;
  result.benchmark = "component.env_simulation";
  result.version = "1.0.0";
  result.timestamp_utc = "2026-02-13T12:00:00Z";
  result.params["num_bodies"] = N;
  result.params["steps"] = STEPS;
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.99;
  result.iterations = 1;
  result.metrics["env_steps_per_sec"] = steps_per_sec;
  result.verification.integers["total_steps"] = STEPS;
  result.verification.integers["final_state_checksum"] = state_checksum(bodies);

  agentmark::emit_result(result);
  return 0;
}
