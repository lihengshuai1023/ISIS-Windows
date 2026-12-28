#pragma once
#include <cstdint>

// Only for reproducible image processing. Use the same 31-word additive
// sequence as the Linux reference runtime. Windows CRT rand() has only
// 15 bits and would never visit most indices in a large tile shuffle.
namespace IsisWin {
class PixelOrder {
 public:
  explicit PixelOrder(unsigned int s = 1) { seed(s); }
  void seed(unsigned int s) {
    if (s == 0) s = 1;
    values[0] = s;
    auto n = static_cast<std::int32_t>(s);
    for (unsigned k = 1; k < 31; ++k) {
      n = static_cast<std::int32_t>((16807LL * n) % 2147483647LL);
      if (n < 0) n += 2147483647;
      values[k] = static_cast<std::uint32_t>(n);
    }
    front = 3;
    back = 0;
    for (unsigned k = 0; k < 310; ++k) next();
  }
  int next() {
    const std::uint32_t v = values[front] += values[back];
    front = (front + 1) % 31;
    back = (back + 1) % 31;
    return static_cast<int>(v >> 1);
  }
 private:
  unsigned front, back;
  std::uint32_t values[31];
};
inline PixelOrder &pixelOrder() {
  thread_local PixelOrder order;
  return order;
}
}
