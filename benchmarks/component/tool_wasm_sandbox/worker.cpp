// Minimal "sandbox" worker: prints a deterministic value (simulates WASM module output)
#include <cstdio>
int main() {
  std::printf("42\n");
  return 0;
}
