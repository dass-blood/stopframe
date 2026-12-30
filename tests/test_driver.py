"""Driver and decoder rules that need no debugger, on a stand-in gdb module."""

import importlib
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from support import ROOT

from stopframe import layouts, memory

LAYOUT = layouts.LAYOUTS["0.0.25"]


class Value(SimpleNamespace):
    is_optimized_out = False

    def __int__(self):
        return self.number


def a_type(code, name, size, *fields):
    t = SimpleNamespace(code=code, name=name, sizeof=size, fields=lambda: list(fields))
    t.strip_typedefs = lambda: t
    return t


class WithoutGdb(unittest.TestCase):
    def setUp(self):
        self.gdb = mock.MagicMock()
        self.gdb.error = type("error", (RuntimeError,), {})
        self.gdb.MemoryError = type("MemoryError", (self.gdb.error,), {})
        self.gdb.VERSION = "13.1"
        patch = mock.patch.dict(sys.modules, gdb=self.gdb)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("stopframe.decode", "stopframe.driver"):
            sys.modules.pop(name, None)
        self.assertIn(ROOT, sys.path)
        self.decode = importlib.import_module("stopframe.decode")
        self.driver = importlib.import_module("stopframe.driver")


class ProgramArguments(WithoutGdb):
    def test_old_gdb_refuses_line_breaks(self):
        self.gdb.selected_inferior.return_value = SimpleNamespace()
        for text in ("x\nshell touch /tmp/owned", "x\ry"):
            with self.assertRaisesRegex(self.driver.Failure, "13.1 cannot pass on an argument"):
                self.driver.set_arguments(["fine", text])
            self.assertFalse(self.driver.set_variable("NAME", text))
        self.gdb.execute.assert_not_called()
        self.driver.set_arguments(["two words", "$HOME"])
        self.gdb.execute.assert_called_once_with("set args 'two words' '$HOME'")

    def test_new_gdb_gets_the_list(self):
        inferior = self.gdb.selected_inferior.return_value = SimpleNamespace(arguments=None)
        self.driver.set_arguments(["a\nb"])
        self.assertEqual(inferior.arguments, ["a\nb"])
        self.gdb.execute.assert_not_called()


class TrapSymbols(WithoutGdb):
    def test_symbols_in_the_binary_are_added_to_the_known_ones(self):
        self.gdb.execute.return_value = (
            'All functions matching regular expression "^__blood_trap_":\n\nFile rt.blood:\n'
            "12:\tstatic void __blood_trap_stack_overflow(void);\n\nNon-debugging symbols:\n"
            "0x0000000000006d70  __blood_trap_bounds\n0x0000000000006d90  __blood_trap_poisoned\n"
            "0x0000000000006da0  __blood_trap_poisoned.cold\n0x0000000000006db0  __blood_trap_far@plt\n")
        self.assertEqual(self.driver.trap_symbols({"traps": ("bounds", "deadlock")}),
                         ["__blood_trap_bounds", "__blood_trap_deadlock", "__blood_trap_stack_overflow",
                          "__blood_trap_poisoned"])


class Decoding(WithoutGdb):
    def decoder(self, **options):
        return self.decode.Decoder(LAYOUT, memory.Memory(None, None, LAYOUT), **options)

    def text(self, raw, **options):
        value = Value(type=a_type(self.gdb.TYPE_CODE_STRUCT, "str", 24), bytes=raw)
        return self.decoder(**options).decode(value)

    def test_only_an_all_zero_str_may_have_moved(self):
        self.assertEqual(self.text(bytes(24)), {"text": "", "len": 0, "maybe_moved": True})
        self.assertEqual(self.text(struct.pack("<QQQ", 0, 0, LAYOUT["str_borrowed_cap"])), "")

    def test_inline_text_is_cut_too(self):
        raw = b"caf\xc3\xa9 au lait".ljust(23, b"\0") + bytes([0x80 | 13])
        self.assertEqual(self.text(raw), "caf\u00e9 au lait")
        self.assertEqual(self.text(raw, max_bytes=4), {"text": "caf", "len": 13, "truncated": True})
        self.assertEqual(self.text(raw, max_bytes=13), "caf\u00e9 au lait")

    def test_sizes_and_characters(self):
        def number(code, name, size, n):
            return self.decoder().decode(Value(type=a_type(code, name, size), number=n))

        for name in ("usize", "isize"):
            self.assertEqual(number(self.gdb.TYPE_CODE_INT, name, 8, 42), 42)
        self.assertEqual(number(self.gdb.TYPE_CODE_CHAR, "char", 4, 0x1F600), "\U0001f600")
        self.assertEqual(number(self.gdb.TYPE_CODE_INT, "char", 1, 65), "A")
        for size, n in ((4, 0xD800), (4, 0x110000), (1, -23)):
            self.assertIn("char holds", number(self.gdb.TYPE_CODE_CHAR, "char", size, n)["unsupported"])


if __name__ == "__main__":
    unittest.main()
