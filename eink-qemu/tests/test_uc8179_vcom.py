"""Exercise the actual UC8179 register LUT decoder with floating VCOM."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def extract(source, name):
    start = source.rfind("\nstatic ", 0, source.index(name + "(")) + 1
    return source[start:source.index("\n}", start) + 2]


class FloatingVcomTest(unittest.TestCase):
    def test_register_lut(self):
        source = (ROOT / "hw/display/uc8179.c").read_text()
        start = source.index("typedef struct LutCursor")
        cursor = source[start:source.index("} LutCursor;", start) + len("} LutCursor;")]
        program = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define LUT_ROWS 5
#define LUT_GROUPS 10
#define MAX_FRAMES 8192
#define LOG_GUEST_ERROR 0
#define LOG_UNIMP 0
#define qemu_log_mask(...) ((void)0)
typedef struct {
    uint8_t lut[LUT_ROWS][60];
    float frames[MAX_FRAMES][4];
} Uc8179State;
""" + cursor + "\n" + extract(source, "lut_next") + "\n" + extract(source, "uc8179_lut_frames") + r"""
int main(void)
{
    static Uc8179State s;
    s.lut[2][0] = 0x40;
    s.lut[2][1] = 1;
    s.lut[2][5] = 1;
    s.lut[0][0] = 0xc0;
    s.lut[0][1] = 1;
    s.lut[0][5] = 1;
    assert(uc8179_lut_frames(&s) == 1);
    for (int k = 0; k < 4; k++) {
        assert(s.frames[0][k] == 0);
    }
    s.lut[0][0] = 0;
    assert(uc8179_lut_frames(&s) == 1);
    assert(s.frames[0][1] == -1);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            c = Path(tmp) / "test.c"
            exe = Path(tmp) / "test"
            c.write_text(program)
            subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                            str(c), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
