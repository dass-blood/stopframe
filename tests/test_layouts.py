"""The byte-level rules, without GDB or a compiler."""

import os
import struct
import sys
import tempfile
import tracemalloc
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stopframe import layouts, memory

LAYOUT = layouts.LAYOUTS["0.0.25"]


def inline(text):
    return text.ljust(23, b"\0") + bytes([0x80 | len(text)])


class SplitStr(unittest.TestCase):
    def test_inline_lengths(self):
        for n in (0, 1, 15, 16, 22, 23):
            text = b"abcdefghijklmnopqrstuvw"[:n]
            kind, data, _, length, _ = layouts.split_str(inline(text), LAYOUT)
            self.assertEqual((kind, data, length), ("inline", text, n))

    def test_pointer_forms(self):
        for cap, want in ((0, "static"), (64, "heap"), (0xB000000000000000, "borrowed")):
            kind, _, ptr, length, _ = layouts.split_str(struct.pack("<QQQ", 0x1000, 40, cap), LAYOUT)
            self.assertEqual((kind, ptr, length), (want, 0x1000, 40))

    def test_refuses_what_it_does_not_know(self):
        bad = [
            struct.pack("<QQQ", 0x1000, 40, 8),                   # cap below len
            struct.pack("<QQQ", 0x1000, 4, 0xC000000000000000),   # unknown tag
            struct.pack("<QQQ", 0x1000, 4, 0xB000000000000001),   # near the borrowed tag
            b"\0" * 23 + b"\x98",                                 # inline length 24
            b"\0" * 16,                                           # wrong size
        ]
        for raw in bad:
            with self.assertRaises(layouts.BadLayout):
                layouts.split_str(raw, LAYOUT)


class Identify(unittest.TestCase):
    def symbol(self, name, digest):
        return b"\0blood$std.rt.%s$%s\0" % (name.encode(), digest.encode())

    def test_known_unknown_absent(self):
        prints = LAYOUT["fingerprints"]
        known = b"".join(self.symbol(n, d) for n, d in prints.items())
        self.assertEqual(layouts.identify(known), ("0.0.25", "fingerprint"))
        self.assertEqual(layouts.identify(known + self.symbol("str_free_val", "0" * 32)), (None, "unknown"))
        self.assertEqual(layouts.identify(b"\x7fELF nothing here"), (None, "absent"))

    def test_conflicting_hash_anywhere_is_unknown(self):
        known = b"".join(self.symbol(n, d) for n, d in LAYOUT["fingerprints"].items())
        for name in LAYOUT["fingerprints"]:
            other = self.symbol(name, "0" * 32)
            for data in (other + known, known + other, known + other + known):
                self.assertEqual(layouts.identify(data), (None, "unknown"))

    def test_symbol_across_two_reads(self):
        known = self.symbol("str_free_val", LAYOUT["fingerprints"]["str_free_val"])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(layouts, "_CHUNK", 200):
            path = os.path.join(tmp, "program")
            for before in range(100, 210):
                with open(path, "wb") as f:
                    f.write(b"x" * before + known + b"x" * 500)
                self.assertEqual(layouts.identify_file(path), ("0.0.25", "fingerprint"), before)

    def test_large_files_are_not_held_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "program")
            with open(path, "wb") as f:
                f.truncate(64 << 20)
            tracemalloc.start()
            self.addCleanup(tracemalloc.stop)
            self.assertEqual(layouts.identify_file(path), (None, "absent"))
            self.assertLess(tracemalloc.get_traced_memory()[1], 8 << 20)


class FakeMemory(memory.Memory):
    def __init__(self, maps, words=()):
        self.words = dict(words)
        super().__init__(self.fake_read, memory.parse_maps(maps), LAYOUT)

    def fake_read(self, addr, size):
        return struct.pack("<QQ", *self.words[addr])


class Blocks(unittest.TestCase):
    GUARDED = "10000-11000 rw-p 0 00:00 0\n11000-20000 ---p 0 00:00 0\n"
    PLAIN = "10000-20000 rw-p 0 00:00 0\n"

    def test_guard_allocator(self):
        mem = FakeMemory(self.GUARDED)
        self.assertEqual(mem.block(0x10FD0, 40), memory.LIVE)
        self.assertEqual(mem.block(0x12FD0, 40), memory.FREED)
        self.assertEqual(mem.block(0x90000, 40), memory.UNMAPPED)
        # Too far from the guard page: not a block the guard allocator made.
        self.assertEqual(mem.block(0x10100, 40), memory.UNVERIFIED)

    def test_read_only_data_before_a_gap_is_not_a_block(self):
        for perms in ("r--p", "r-xp"):
            mem = FakeMemory(self.GUARDED.replace("rw-p", perms), {0x10FD0: (0, 0)})
            self.assertEqual(mem.block(0x10FD0, 40), memory.UNVERIFIED)

    def test_free_list(self):
        a, b = 0x10040, 0x10080
        words = {a: (a >> 12, 1), b: (a ^ (b >> 12), 2)}
        mem = FakeMemory(self.PLAIN, words)
        self.assertEqual(mem.block(a, 32), memory.FREED)
        self.assertEqual(mem.block(b, 32), memory.FREED)

    def test_live_data_is_not_a_free_list(self):
        a = 0x10040
        for words in ((7, 1), (a >> 12, 2), (0x10080 ^ (a >> 12), 2), (0, 0)):
            mem = FakeMemory(self.PLAIN, {a: words})
            self.assertEqual(mem.block(a, 32), memory.UNVERIFIED)


if __name__ == "__main__":
    unittest.main()
