"""Decode Dooya 40-bit frames from synthetic and real-shaped captures."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HARNESS = r"""
#include "dooya_protocol.h"
#include <iostream>
#include <vector>
int main() {
  std::vector<int32_t> timings;
  int32_t value;
  while (std::cin >> value) timings.push_back(value);
  rf_bridge::DooyaFrame frame;
  bool valid = rf_bridge::decode_dooya_40(timings, frame);
  std::cout << valid << ' ' << frame.remote_id << ' ' << static_cast<unsigned>(frame.channel)
            << ' ' << static_cast<unsigned>(frame.button) << ' '
            << static_cast<unsigned>(frame.check) << ' ' << frame.code << '\n';
}
"""


def frame(remote_id, channel, button, check, header=False, jitter=0):
    code = (remote_id << 16) | (channel << 8) | (button << 4) | check
    values = [5000, -1500] if header else [-1500]
    for index, bit in enumerate(f"{code:040b}"):
        if bit == "1":
            mark, space = 750, -350
        else:
            mark, space = 350, -750
        values.extend((mark + jitter, space))
        if index == 38 and not header:
            values.pop()
            values.append(space)
    if not header:
        # The last space is replaced by the receiver's idle-timeout tail.
        values[-1] = -4000
    return values


class DooyaDecoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("c++")
        if not compiler:
            raise unittest.SkipTest("C++17 compiler required")
        cls.temp = tempfile.TemporaryDirectory(prefix="dooya-test-")
        cls.addClassCleanup(cls.temp.cleanup)
        source = Path(cls.temp.name) / "decode.cpp"
        source.write_text(HARNESS)
        cls.binary = Path(cls.temp.name) / "decode"
        subprocess.run(
            [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I",
             str(ROOT / "include"), str(source), "-o", str(cls.binary)],
            check=True, capture_output=True, text=True,
        )

    def decode(self, values):
        result = subprocess.run(
            [str(self.binary)], input=" ".join(map(str, values)),
            check=True, capture_output=True, text=True,
        )
        return tuple(map(int, result.stdout.split()))

    def test_full_field_range_and_both_header_forms(self):
        for header in (False, True):
            for fields in ((0, 0, 0, 0), (0xffffff, 255, 15, 15), (13908225, 163, 5, 5)):
                with self.subTest(header=header, fields=fields):
                    code = (fields[0] << 16) | (fields[1] << 8) | (fields[2] << 4) | fields[3]
                    self.assertEqual(self.decode(frame(*fields, header=header)),
                                     (1, *fields, code))

    def test_real_capture_shape_and_jitter(self):
        values = frame(13908225, 163, 5, 5)
        self.assertEqual(len(values), 81)
        for index in range(1, len(values) - 1):
            values[index] += (-25, 31, -17, 22)[index % 4]
        self.assertEqual(self.decode(values)[:5], (1, 13908225, 163, 5, 5))

    def test_rejects_truncation_noise_wrong_timings_and_tolerance(self):
        valid = frame(3151185, 1, 5, 5)
        for values in (
            [], valid[:-1], valid[:-2], valid + [350, -750],
            [0] + valid[1:], valid[:20],
            frame(13908225, 163, 5, 5, jitter=200),
            frame(13908225, 163, 5, 5, header=True)[:-2],
        ):
            with self.subTest(size=len(values)):
                self.assertEqual(self.decode(values)[0], 0)

    def test_rejects_corruption_at_every_data_index(self):
        values = frame(14763345, 2, 3, 3)
        for index in range(1, len(values) - 1):
            for bad in (0, 2**31 - 1, -(2**31)):
                corrupted = list(values)
                corrupted[index] = bad
                with self.subTest(index=index, bad=bad):
                    self.assertEqual(self.decode(corrupted)[0], 0)


if __name__ == "__main__":
    unittest.main()
