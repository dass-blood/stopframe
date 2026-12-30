"""Real programs that trap, crash, hang or exit, run through the CLI."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import (FIXTURES, binary, cli, environ, line, needs_gdb, other_stopframe, report, scratch,
                     values, wrapped_gdb)

from stopframe import __version__
from stopframe import cli as front_end


@needs_gdb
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

    def test_trap_missing_from_the_table(self):
        path = scratch("overflow") + "-new-trap"
        subprocess.run(["objcopy", "--redefine-sym", "__blood_trap_integer_overflow=__blood_trap_brand_new",
                        binary("overflow"), path], check=True)
        result = report(path)
        self.assertEqual(result["trap"], {"kind": "brand_new", "symbol": "__blood_trap_brand_new"})
        self.assertStopsAt(result, "overflow", "let sum = a + b", "overflow.add_small")


@needs_gdb
class OtherEndings(unittest.TestCase):
    def test_clean_exit(self):
        result = report(binary("values"))
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 0))
        self.assertNotIn("frames", result)

    def test_exit_code(self):
        result = report(binary("checks"))
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 3))

    def test_arguments_arrive_unchanged(self):
        args = ["divide", "two words", "it's \"$HOME\" *", "", "two\nlines", "cr\rlf\r\n"]
        result = report(binary("checks"), "--break",
                        "checks.blood:%d" % line("checks", "let r = run("), args=args)
        self.assertEqual(values(result)["args"], args)

    def test_line_breaks_on_an_old_gdb(self):
        """Without Inferior.arguments, the rest of the argument must not run as a GDB command."""
        hide = scratch("checks") + "-old.py"
        with open(hide, "w") as f:
            f.write("import gdb\n"
                    "class Old:\n"
                    "    def __init__(self, new): self.new = new\n"
                    "    def __getattr__(self, name):\n"
                    "        if name in ('arguments', 'set_env'): raise AttributeError(name)\n"
                    "        return getattr(self.new, name)\n"
                    "find = gdb.selected_inferior\n"
                    "gdb.selected_inferior = lambda: Old(find())\n")
        env = environ(STOPFRAME_GDB=wrapped_gdb("old", "-ix", hide))
        owned = scratch("checks") + "-owned"
        done = cli("run", binary("checks"), "--", "x\nshell touch " + owned, env=env)
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot pass on an argument with a line break", done.stderr)
        self.assertFalse(os.path.exists(owned))
        where = "checks.blood:%d" % line("checks", "let r = run(")
        args = ["two words", "it's \"$HOME\" *", ""]
        self.assertEqual(values(report(binary("checks"), "--break", where, args=args, env=env))["args"], args)

    def test_timeout(self):
        result = report(binary("checks"), "--timeout", "1", args=["spin"])
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(result["location"]["function"], "checks.run")
        self.assertEqual(values(result, result["location"]["frame"])["which"], "spin")

    def test_timeout_shorter_than_the_startup(self):
        for seconds in ("0.000001", "0.02"):
            with self.subTest(seconds):
                result = report(binary("checks"), "--timeout", seconds, args=["spin"])
                self.assertEqual(result["status"], "timeout")

    @unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
    def test_static_binary_timeout(self):
        path = scratch("checks") + "-static"
        build = subprocess.run(["cc", "-static", "-nostdlib", "-x", "c", "-", "-o", path],
                               input=b"void _start(void) { for (;;) {} }", capture_output=True)
        if build.returncode:
            self.skipTest("compiler does not support static executables")
        self.assertEqual(report(path, "--timeout", "0.2")["status"], "timeout")

    def test_stripped_binary_says_so(self):
        path = scratch("overflow")
        shutil.copy(binary("overflow"), path)
        subprocess.run(["strip", path], check=True)
        result = report(path)
        self.assertEqual((result["status"], result["exit_code"]), ("exited", 101))
        self.assertEqual(result["layout"]["match"], "absent")
        self.assertTrue(any("traps will not be caught" in w for w in result["warnings"]))


@needs_gdb
class Surroundings(unittest.TestCase):
    """The user's environment must not change what is reported."""

    def test_login_shell_is_not_involved(self):
        result = report(binary("overflow"), env=environ(SHELL="/bin/false"))
        self.assertEqual(result["status"], "trap")

    def test_another_installed_stopframe_is_not_picked_up(self):
        result = report(binary("overflow"), env=environ(PYTHONPATH=other_stopframe()))
        self.assertEqual(result["status"], "trap")

    def test_program_keeps_the_variables_hidden_from_gdb(self):
        show = 'echo "[$PYTHONPATH][$DEBUGINFOD_URLS][${PYTHONHOME-unset}]"'
        env = environ(PYTHONPATH="/a b\n/c", DEBUGINFOD_URLS="https://example.invalid")
        env.pop("PYTHONHOME", None)
        done = cli("run", "/bin/sh", "--", "-c", show, env=env)
        self.assertIn("[/a b\n/c][https://example.invalid][unset]", done.stderr)
        done = cli("run", "/bin/sh", "--", "-c", 'echo "[${DEBUGINFOD_URLS-unset}]"',
                   env={k: v for k, v in env.items() if k != "DEBUGINFOD_URLS"})
        self.assertIn("[unset]", done.stderr)

    def test_foreign_python_home(self):
        home = scratch("values") + "-home"
        os.makedirs(home, exist_ok=True)
        with mock.patch.dict(os.environ, PYTHONHOME=home):
            found = front_end.inspect(binary("overflow"), output=subprocess.DEVNULL)
        self.assertEqual(found["status"], "trap")

    def test_no_guard_wins_over_the_environment(self):
        where = "values.blood:%d" % line("values", "let t = sum(nums)")
        result = report(binary("values"), "--no-guard", "--break", where, env=environ(BLOOD_RT_GUARD="1"))
        # The guard allocator would have proven these blocks live.
        self.assertTrue(any("may be stale" in w for w in result["warnings"]))

    def test_accents_in_the_c_locale(self):
        path = scratch("checks") + "-caf\u00e9"
        shutil.copy(binary("checks"), path)
        where = "checks.blood:%d" % line("checks", "let r = run(")
        result = report(path, "--break", where, args=["\u00e9t\u00e9"], env=environ(LC_ALL="C"))
        self.assertEqual(result["program"], path)
        self.assertEqual(values(result)["args"], ["\u00e9t\u00e9"])
        done = cli("run", path, "--break", where, "--", "\u00e9t\u00e9", env=environ(PYTHONIOENCODING="ascii"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(r'args: Vec_Str = ["\xe9t\xe9"]', done.stdout)

    def test_non_ascii_temp_directory_in_c_locale(self):
        with tempfile.TemporaryDirectory(suffix="-café") as tmp:
            result = report(binary("overflow"), env=environ(LC_ALL="C", TMPDIR=tmp))
        self.assertEqual(result["status"], "trap")

    def test_scripts_inside_the_program_do_not_run(self):
        path = scratch("overflow") + "-scripted"
        with open(path + ".section", "wb") as f:
            f.write(b"\4inline\nimport sys; sys.stderr.write('script ran')\0")
        subprocess.run(["objcopy", "--add-section", ".debug_gdb_scripts=%s.section" % path,
                        binary("overflow"), path], check=True)
        # Some systems build GDB to trust every directory.
        gdb = path + ".gdb"
        with open(gdb, "w") as f:
            f.write('#!/bin/sh\nexec gdb -iex "set auto-load safe-path /" "$@"\n')
        os.chmod(gdb, 0o755)
        done = cli("run", path, env=environ(STOPFRAME_GDB=gdb))
        self.assertIn("trap: integer_overflow", done.stdout)
        self.assertNotIn("script ran", done.stderr)


class Usage(unittest.TestCase):
    def assertRefused(self, cases):
        for args, message in cases:
            with self.subTest(message):
                done = cli(*args)
                self.assertEqual(done.returncode, 2)
                self.assertIn(message, done.stderr)
                self.assertEqual(done.stdout, "")

    def test_version_and_gdb_init(self):
        self.assertEqual(cli("--version").stdout, "stopframe %s\n" % __version__)
        source, guard = cli("gdb-init").stdout.splitlines()
        self.assertTrue(os.path.isfile(source.removeprefix("source ")), source)
        self.assertEqual(guard, "set environment BLOOD_RT_GUARD=1")

    def test_program_arguments_without_a_program(self):
        self.assertRefused([(["gdb-init", "--", "x"], "gdb-init takes no program arguments"),
                            (["mcp", "--", "x"], "mcp takes no program arguments")])

    def test_unknown_layout(self):
        self.assertRefused([(["run", sys.executable, "--layout", "9.9.9"], "invalid choice")])
        with self.assertRaisesRegex(front_end.Error, "no layout for Blood 9.9.9, only for 0.0.25"):
            front_end.inspect(sys.executable, layout="9.9.9")

    @unittest.skipIf(sys.platform == "win32", "needs a shell script")
    def test_what_gdb_gets_to_see(self):
        with tempfile.TemporaryDirectory() as tmp:
            gdb = os.path.join(tmp, "gdb")
            with open(gdb, "w") as f:
                f.write('#!/bin/sh\necho "[$DEBUGINFOD_URLS][${PYTHONPATH-unset}][${PYTHONHOME-unset}]"\n')
            os.chmod(gdb, 0o755)
            done = cli("run", sys.executable, env=environ(
                STOPFRAME_GDB=gdb, DEBUGINFOD_URLS="https://example.invalid", PYTHONPATH=tmp))
        self.assertIn("left no report", done.stderr)
        self.assertIn("[][unset][unset]", done.stderr)

    def test_ascii_error_stream(self):
        done = cli("run", "/no/such/café", env=environ(PYTHONIOENCODING="ascii"))
        self.assertEqual(done.returncode, 2)
        self.assertIn("no such file", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_missing_program(self):
        self.assertRefused([(["run", "/no/such/program"], "no such file")])

    @unittest.skipIf(sys.platform == "win32", "Windows has no executable bit")
    def test_not_executable(self):
        self.assertRefused([(["run", os.path.join(FIXTURES, "values.blood")], "not executable")])

    def test_bad_timeout(self):
        self.assertRefused([(["run", sys.executable, "--timeout", "inf"], "timeout must be"),
                            (["run", sys.executable, "--timeout", "nan"], "above zero")])

    @unittest.skipIf(sys.platform == "win32", "Windows passes text, not bytes")
    def test_undecodable_argument(self):
        self.assertRefused([(["run", sys.executable, "--", b"\xff"], "cannot be encoded")])

    @needs_gdb
    def test_arguments_too_long_for_the_system(self):
        self.assertRefused([(["run", binary("checks"), "--", "x" * 100000, "x" * 100000],
                             "GDB could not run the program")])

    @needs_gdb
    def test_bad_breakpoints(self):
        self.assertRefused([
            (["run", binary("values"), "--break", "values.blood"], "file:line"),
            (["run", binary("values"), "--break", "nope.blood:3"], "cannot break at nope.blood:3"),
            (["run", binary("values"), "--break", "values.blood:9999"], "cannot break at"),
        ])

    @needs_gdb
    def test_text_report(self):
        done = cli("run", binary("bounds"))
        self.assertEqual(done.returncode, 0)
        self.assertIn("trap: bounds_check, index 7 out of bounds for len 3", done.stdout)
        self.assertIn("xs: slice = [10, 20, 30]", done.stdout)


if __name__ == "__main__":
    unittest.main()
