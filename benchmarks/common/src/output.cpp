#include "agentmark/output.h"
#include <cmath>
#include <cstdio>
#include <sstream>
#include <iomanip>

namespace agentmark {

static void escape_json_string(std::ostream& out, const std::string& s) {
  out << '"';
  for (unsigned char c : s) {
    if (c == '"') out << "\\\"";
    else if (c == '\\') out << "\\\\";
    else if (c == '\n') out << "\\n";
    else if (c == '\r') out << "\\r";
    else if (c == '\t') out << "\\t";
    else if (c < 32) {
      char buf[8];
      std::snprintf(buf, sizeof(buf), "\\u%04x", c);
      out << buf;
    } else
      out << static_cast<char>(c);
  }
  out << '"';
}

void emit_result(const BenchmarkResult& result) {
  std::ostringstream out;
  out << std::setprecision(6);
  out << "{\"benchmark\":"; escape_json_string(out, result.benchmark);
  out << ",\"version\":"; escape_json_string(out, result.version);
  out << ",\"timestamp_utc\":"; escape_json_string(out, result.timestamp_utc);
  out << ",\"params\":{";
  bool first = true;
  for (const auto& [k, v] : result.params) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << ':' << v;
    first = false;
  }
  out << "},\"timing\":{";
  out << "\"wall_clock_ms\":" << result.wall_clock_ms;
  out << ",\"cpu_time_ms\":" << result.cpu_time_ms;
  out << ",\"iterations\":" << result.iterations << "}";
  out << ",\"metrics\":{";
  first = true;
  for (const auto& [k, v] : result.metrics) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << ':' << v;
    first = false;
  }
  out << "},\"verification\":{";
  first = true;
  for (const auto& [k, v] : result.verification.integers) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << ':' << v;
    first = false;
  }
  for (const auto& [k, v] : result.verification.booleans) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << (v ? ":true" : ":false");
    first = false;
  }
  for (const auto& [k, v] : result.verification.strings) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << ':';
    escape_json_string(out, v);
    first = false;
  }
  for (const auto& [k, arr] : result.verification.int_arrays) {
    if (!first) out << ',';
    escape_json_string(out, k);
    out << ":[";
    for (size_t i = 0; i < arr.size(); ++i) {
      if (i) out << ',';
      out << arr[i];
    }
    out << ']';
    first = false;
  }
  out << "}}\n";
  std::printf("%s", out.str().c_str());
}

}  // namespace agentmark
