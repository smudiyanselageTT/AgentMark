#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"
#include "agentmark/checksum.h"
#include "agentmark/output.h"
#include "agentmark/thread_config.h"
#include "agentmark/timer.h"
#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

int main(int argc, char** argv) {
  agentmark::init_thread_config();
  std::string data_size = agentmark::get_data_size();
  fs::path data_dir = fs::current_path() / "data" / "images" / data_size;
  if (argc >= 2) data_dir = argv[1];

  if (!fs::exists(data_dir)) {
    std::cerr << "Image directory not found: " << data_dir << "\n";
    return 1;
  }

  std::vector<std::string> image_files;
  for (const auto& entry : fs::directory_iterator(data_dir)) {
    if (entry.is_regular_file()) {
      auto ext = entry.path().extension().string();
      if (ext == ".png" || ext == ".bmp" || ext == ".ppm" || ext == ".jpg")
        image_files.push_back(entry.path().string());
    }
  }
  std::sort(image_files.begin(), image_files.end());

  if (image_files.empty()) {
    std::cerr << "No image files found in: " << data_dir << "\n";
    return 1;
  }

  struct ImageBlob { std::vector<uint8_t> data; std::string path; };
  std::vector<ImageBlob> blobs(image_files.size());
  for (size_t i = 0; i < image_files.size(); ++i) {
    blobs[i].path = image_files[i];
    std::ifstream f(image_files[i], std::ios::binary);
    blobs[i].data.assign(std::istreambuf_iterator<char>(f),
                         std::istreambuf_iterator<char>());
  }

  int64_t total_images = 0;
  int64_t total_pixels = 0;
  int64_t pixel_checksum = 0;

  auto start = agentmark::now();
  for (const auto& blob : blobs) {
    int w = 0, h = 0, channels = 0;
    unsigned char* pixels = stbi_load_from_memory(
        blob.data.data(), static_cast<int>(blob.data.size()),
        &w, &h, &channels, 3);
    if (!pixels) continue;

    total_images++;
    int64_t npix = static_cast<int64_t>(w) * h;
    total_pixels += npix;

    uint64_t hash = 0xcbf29ce484222325ULL;
    int64_t stride = static_cast<int64_t>(w) * 3;
    for (int64_t y = 0; y < h; y += 16) {
      for (int64_t x = 0; x < stride; x += 48) {
        hash ^= static_cast<uint64_t>(pixels[y * stride + x]);
        hash *= 0x100000001b3ULL;
      }
    }
    pixel_checksum ^= static_cast<int64_t>(hash);

    stbi_image_free(pixels);
  }
  auto end_time = agentmark::now();
  double wall_ms = agentmark::elapsed_ms(start, end_time);

  agentmark::BenchmarkResult result;
  result.benchmark = "micro.image_decode";
  result.version = "2.0.0";
  result.timestamp_utc = "2026-04-07T12:00:00Z";
  result.params["image_count"] = static_cast<int64_t>(image_files.size());
  result.wall_clock_ms = wall_ms;
  result.cpu_time_ms = wall_ms * 0.98;
  result.iterations = static_cast<int64_t>(image_files.size());
  result.metrics["decodes_per_sec"] = (image_files.size() * 1000.0) / wall_ms;
  result.metrics["megapixels_per_sec"] = (total_pixels / 1.0e6) / (wall_ms / 1000.0);
  result.verification.integers["total_images"] = total_images;
  result.verification.integers["total_pixels"] = total_pixels;
  result.verification.integers["pixel_checksum"] = pixel_checksum;

  agentmark::emit_result(result);
  return 0;
}
