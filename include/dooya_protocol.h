#pragma once

#include <cstdint>
#include <vector>

namespace rf_bridge {

struct DooyaFrame {
  uint32_t remote_id{0};
  uint8_t channel{0};
  uint8_t button{0};
  uint8_t check{0};
  uint64_t code{0};
};

// Decode Dooya's 40-bit frame (24-bit id, 8-bit channel, 4-bit button,
// 4-bit check) from the existing remote_receiver capture. The receiver's
// 4 ms idle threshold clips the 5 ms header mark, so the observed capture
// normally starts with the header low space and ends with one truncated
// trailing space. A complete frame with the header mark is also accepted.
// Bounds use tolerance_percent around the nominal 350/750 us bit timings.
inline bool decode_dooya_40(const std::vector<int32_t> &timings, DooyaFrame &frame,
                            uint32_t tolerance_percent = 30) {
  if (tolerance_percent > 100)
    return false;
  if (!(timings.size() == 81 || timings.size() == 82))
    return false;
  const auto within = [tolerance_percent](int32_t value, int32_t nominal) {
    const int64_t delta = static_cast<int64_t>(nominal) * tolerance_percent / 100;
    return value >= nominal - delta && value <= nominal + delta;
  };

  size_t start = 0;
  size_t pairs = 0;
  if (timings.size() == 81) {
    if (timings[0] >= 0 || !within(-timings[0], 1500))
      return false;
    if (timings[80] >= -1500 || timings[80] < -120000)
      return false;
    start = 1;
    pairs = 39;
  } else {
    if (!within(timings[0], 5000) || timings[1] >= 0 || !within(-timings[1], 1500))
      return false;
    start = 2;
    pairs = 40;
  }

  uint64_t value = 0;
  for (size_t bit = 0; bit < 40; ++bit) {
    const int32_t mark = timings[start + bit * 2];
    if (mark <= 0)
      return false;
    const bool one = within(mark, 750);
    const bool zero = within(mark, 350);
    if (!one && !zero)
      return false;
    if (bit < pairs) {
      const int32_t space = timings[start + bit * 2 + 1];
      if (space >= 0)
        return false;
      if (!within(-space, one ? 350 : 750))
        return false;
    }
    value = (value << 1) | (one ? 1U : 0U);
  }

  frame.code = value;
  frame.remote_id = static_cast<uint32_t>(value >> 16);
  frame.channel = static_cast<uint8_t>((value >> 8) & 0xff);
  frame.button = static_cast<uint8_t>((value >> 4) & 0x0f);
  frame.check = static_cast<uint8_t>(value & 0x0f);
  return true;
}

}  // namespace rf_bridge
