"""Real programs that trap, crash, hang or exit, run through the CLI."""

import os
import shutil
import subprocess
import unittest

from support import binary, cli, line, report, scratch, values


class Traps(unittest.TestCase):
    def assertStopsAt(self, result, fixture, text, function):
        where = result["location"]
        self.assertEqual(where["file"], fixture + ".blood")
        self.assertEqual(where["line"], line(fixture, text))
        self.assertEqual(where["function"], function)
        self.assertIn(text, where["source"])

    def test_integer_overflow(self):
        result = report(binary("overflow"))
        self.assertEqual(result["status"], "trap")
        self.assertEqual(result["trap"]["kind"], "integer_overflow")
        self.assertEqual(result["layout"], {"version": "0.0.25", "match": "fingerprint"})
        self.assertEqual(result["warnings"], [])
        self.assertStopsAt(result, "overflow", "let sum = a + b", "overflow.add_small")
        self.assertEqual(
            [f["function"] for f in result["frames"]],
            ["__blood_trap_integer_overflow", "overflow.add_small", "overflow.total", "overflow.main", "main"])
        # `sum` never got a value, so it must not be listed.
        self.assertEqual(values(result, 1), {"a": 200, "b": 100, "label": "adding"})
        self.assertEqual(values(result, 2), {"start": 100, "step": 100, "once": 200})
        self.assertEqual(result["frames"][2]["line"], line("overflow", "add_small(once, step)"))

    def test_out_of_bounds(self):
        result = report(binary("bounds"))
        self.assertEqual(result["trap"]["kind"], "bounds_check")
        self.assertEqual((result["trap"]["index"], result["trap"]["len"]), (7, 3))
        self.assertStopsAt(result, "bounds", "let got = xs[at]", "bounds.pick")
        self.assertEqual(values(result, 1), {"xs": [10, 20, 30], "at": 7, "scale": 2})
        self.assertEqual(values(result, 2), {"nums": [10, 20, 30], "label": "bounds check"})

    def test_other_trap_kinds(self):
        for word, kind, text, function in (
            ("assert", "assertion_failed", "assert n == 1", "checks.run"),
            ("divide", "division_by_zero", "return 10 / n", "checks.run"),
            ("requires", "requires_violation", "requires n > 1", "checks.half"),
        ):
            with self.subTest(word):
                result = report(binary("checks"), args=[word])
                self.assertEqual(result["trap"]["kind"], kind)
                self.assertStopsAt(result, "checks", text, function)

    def test_first_stop_wins(self):
        # The first call to add_small succeeds and gets past the addition.
        after = "overflow.blood:%d" % line("overflow", "if label.len() == 0")
        result = report(binary("overflow"), "--break", after)
        self.assertEqual((result["status"], result["breakpoint"]), ("breakpoint", after))
        self.assertEqual(values(result)["sum"], 200)
        # In bounds.blood the trap comes before this line is ever reached.
        after = "bounds.blood:%d" % line("bounds", "got * scale")
        result = report(binary("bounds"), "--break", after)
        self.assertEqual(result["status"], "trap")


class OtherEndings(unittest.TestCase):
    def test_clean_exit(self):
        result = report(binary("values"))
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 0))
        self.assertNotIn("frames", result)

    def test_exit_code(self):
        result = report(binary("checks"))
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 3))

    def test_arguments_arrive_unchanged(self):
        args = ["divide", "two words", "it's \"$HOME\" *", ""]
        result = report(binary("checks"), "--break",
                        "checks.blood:%d" % line("checks", "let r = run("), args=args)
        self.assertEqual(values(result)["args"], args)

    def test_timeout(self):
        result = report(binary("checks"), "--timeout", "1", args=["spin"])
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["location"]["function"], "checks.run")
        self.assertEqual(values(result, result["location"]["frame"])["which"], "spin")

    def test_stripped_binary_says_so(self):
        path = scratch("overflow")
        shutil.copy(binary("overflow"), path)
        subprocess.run(["strip", path], check=True)
        result = report(path)
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 101))
        self.assertEqual(result["layout"]["match"], "absent")
        self.assertTrue(any("traps will not be caught" in w for w in result["warnings"]))


class Usage(unittest.TestCase):
    def test_errors_exit_2(self):
        for args, message in (
            (["run", "/no/such/program"], "no such file"),
            (["run", os.path.abspath(__file__)], "not executable"),
            (["run", binary("values"), "--break", "values.blood"], "file:line"),
            (["run", binary("values"), "--break", "nope.blood:3"], "cannot break at nope.blood:3"),
            (["run", binary("values"), "--break", "values.blood:9999"], "cannot break at"),
        ):
            with self.subTest(message):
                done = cli(*args)
                self.assertEqual(done.returncode, 2)
                self.assertIn(message, done.stderr)
                self.assertEqual(done.stdout, "")

    def test_text_report(self):
        done = cli("run", binary("bounds"))
        self.assertEqual(done.returncode, 0)
        self.assertIn("trap: bounds_check, index 7 out of bounds for len 3", done.stdout)
        self.assertIn("xs: slice = [10, 20, 30]", done.stdout)


if __name__ == "__main__":
    unittest.main()
