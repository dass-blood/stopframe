"""The interactive GDB printers and the MCP server."""

import io
import json
import os
import subprocess
import shlex
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

from support import (STOPFRAME, binary, cli, environ, line, needs_gdb, other_stopframe, scratch,
                     unknown_runtime)

from stopframe import mcp


def gdb_session(fixture, text, *commands, env=None, path=None):
    init = cli("gdb-init").stdout
    with tempfile.NamedTemporaryFile("w", suffix=".gdb") as script:
        script.write(init)
        script.flush()
        argv = ["gdb", "-nx", "-q", "-batch", "-ex", "set debuginfod enabled off", "-x", script.name,
                "-ex", "break %s.blood:%d" % (fixture, line(fixture, text)), "-ex", "run"]
        for command in commands:
            argv += ["-ex", command]
        return subprocess.run(argv + [path or binary(fixture)], capture_output=True, text=True, timeout=60,
                              env=env).stdout


@needs_gdb
class GdbPrinters(unittest.TestCase):
    def test_live_values(self):
        out = gdb_session("values", "let t = sum(nums)", "info locals")
        for want in (
            'small = "hello"',
            'long = "seed-this string is long enough to live on the heap"',
            "nums = Vec_u64 len=3 = {10, 20, 30}",
            'words = Vec_Str len=2 = {"one", "a rather longer word that will not fit inline"}',
            'order = {id = 5, sku = "ABC-1", at = {x = 1, y = 2}, paid = true}',
            "maybe = <unsupported: Option_u64 is opaque in DWARF>",
        ):
            self.assertIn(want, out)

    def test_freed_values_and_stepping(self):
        out = gdb_session("values", "let t = sum(nums)", "print nums", "next", "print nums")
        self.assertIn("$1 = Vec_u64 len=3 = {10, 20, 30}", out)
        self.assertIn("$2 = <unsupported: dropped: its memory has been freed>", out)

    def test_elements_without_a_size(self):
        out = gdb_session("shapes", "let got = slices(", "print units")
        self.assertIn("$1 = <unsupported: 2 elements of size zero>", out)

    def test_another_installed_stopframe_is_not_picked_up(self):
        env = environ(PYTHONPATH=other_stopframe())
        self.assertIn('small = "hello"', gdb_session("values", "let t = sum(nums)", "info locals", env=env))

    def test_two_programs_in_one_session(self):
        out = gdb_session("values", "let t = sum(nums)", "print nums", "set detach-on-fork off",
                          "add-inferior -exec %s" % binary("churn"), "inferior 2",
                          "break churn.blood:%d" % line("churn", "end + live.len()"), "run", "print live",
                          "inferior 1", "print nums")
        for want in ("$1 = Vec_u64 len=3 = {10, 20, 30}", "$2 = Vec_u64 len=3 = {7, 8, 9}",
                     "$3 = Vec_u64 len=3 = {10, 20, 30}"):
            self.assertIn(want, out)

    def test_print_elements_is_respected(self):
        out = gdb_session("churn", "end + live.len()", "set print elements 4", "print big")
        self.assertIn("$1 = Vec_u64 len=5000 = {0, 1, 2, 3...}", out)


    def test_program_rebuilt_during_the_session(self):
        path = scratch("values") + "-rebuilt"
        shutil.copy(unknown_runtime("values"), path)
        os.utime(path, (1, 1))
        replace = "shell cp --remove-destination %s" % shlex.join([binary("values"), path])
        out = gdb_session("values", "let t = sum(nums)", "print small", replace, "file " + path, "run",
                          "print small", path=path)
        self.assertIn("$1 = <unsupported: unrecognised Blood runtime version>", out)
        self.assertIn('$2 = "hello"', out)

    def test_register_forgets_the_page_map(self):
        look = "python print('page map:', sys.modules['stopframe.printers']._memory is not None)"
        out = gdb_session("values", "let t = sum(nums)", "python import sys", "print nums", look,
                          "python sys.modules['stopframe.printers'].register('0.0.25')", look)
        self.assertEqual([w for w in out.splitlines() if w.startswith("page map")],
                         ["page map: True", "page map: False"])


class OutputTail(unittest.TestCase):
    def run_python(self, code):
        with mcp.Tail(100) as output:
            subprocess.run([sys.executable, "-c", code], stdout=output, check=True)
        return output.kept

    def test_keeps_the_last_bytes_only(self):
        self.assertEqual(self.run_python("print('short', end='')"), b"short")
        self.assertEqual(self.run_python("print('x' * 5000000 + 'end', end='')"), b"x" * 97 + b"end")

    def test_never_holds_more(self):
        with mcp.Tail(100) as output:
            for _ in range(50):
                os.write(output.fileno(), b"y" * 10000)
                self.assertLessEqual(len(output.kept), 100 + len(output.mark))
        self.assertEqual(output.kept, b"y" * 100)

    @unittest.skipIf(sys.platform == "win32", "needs a shell")
    def test_process_left_behind_does_not_block(self):
        started = time.monotonic()
        with mcp.Tail(100) as output:
            subprocess.run(["sh", "-c", "sleep 20 & echo done"], stdout=output, check=True)
        self.assertEqual(output.kept, b"done\n")
        self.assertLess(time.monotonic() - started, 10)


class Mcp(unittest.TestCase):
    def talk(self, *messages, env=None):
        data = b"".join(m if isinstance(m, bytes) else json.dumps(m).encode() + b"\n" for m in messages)
        done = subprocess.run(STOPFRAME + ["mcp"], input=data, capture_output=True, timeout=60, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return [json.loads(reply) for reply in done.stdout.splitlines()]

    def call(self, name, **arguments):
        reply, = self.talk({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                            "params": {"name": name, "arguments": arguments}})
        return reply

    def test_internal_error_does_not_end_the_session(self):
        requests = io.BytesIO(b'{"id":1,"method":"tools/call"}\n{"id":2,"method":"ping"}\n')
        output = io.BytesIO()
        with (mock.patch.object(mcp, "call_tool", side_effect=RuntimeError),
              mock.patch("sys.stderr", io.StringIO())):
            mcp.serve(requests, output)
        error, ping = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(error["error"]["code"], -32603)
        self.assertEqual(ping["result"], {})

    def test_handshake(self):
        first, second = self.talk(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(first["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual([t["name"] for t in second["result"]["tools"]], ["inspect_trap", "inspect_breakpoint"])

    def test_params_must_be_an_object(self):
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        for params in ([], "", 0, False, [1], "x"):
            with self.subTest(params):
                self.assertEqual(mcp.answer(dict(ping, params=params))["error"],
                                 {"code": -32602, "message": "params must be an object"})
        for message in (ping, dict(ping, params=None), dict(ping, params={})):
            self.assertEqual(mcp.answer(message)["result"], {})

    def test_long_lines_are_refused(self):
        ping = b'{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
        longest = ping.ljust(mcp.MAX_LINE - 1) + b"\n"
        first, second, third, last = self.talk(longest, b" " + longest, b"x" * (3 * mcp.MAX_LINE) + b"\n", ping)
        for reply in (first, last):
            self.assertEqual(reply["result"], {})
        for reply in (second, third):
            self.assertEqual((reply["id"], reply["error"]["code"]), (None, -32600))
            self.assertIn("longer than", reply["error"]["message"])

    def test_large_batches_are_refused(self):
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        full, over = self.talk([ping] * mcp.MAX_BATCH, [ping] * (mcp.MAX_BATCH + 1))
        self.assertEqual(len(full), mcp.MAX_BATCH)
        self.assertEqual(over["error"]["code"], -32600)

    def test_client_that_went_away(self):
        class Closed(io.BytesIO):
            def flush(self):
                raise BrokenPipeError

        ping = b'{"id": 1, "method": "ping"}\n'
        self.assertEqual(mcp.serve(io.BytesIO(ping * 2), Closed()), 0)

    @unittest.skipIf(sys.platform == "win32", "Windows reports a closed pipe differently")
    def test_closed_output_ends_the_server_quietly(self):
        with subprocess.Popen(STOPFRAME + ["mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as server:
            server.stdout.close()
            _, errors = server.communicate(b'{"id": 1, "method": "ping"}\n', timeout=60)
        self.assertEqual((server.returncode, errors), (0, b""))

    @needs_gdb
    def test_output_is_cut_to_its_end(self):
        result = self.call("inspect_trap", binary="/bin/sh",
                           args=["-c", "yes | head -c 3000000; echo the end"])["result"]
        output = json.loads(result["content"][0]["text"])["output"]
        self.assertEqual((len(output), output[-10:]), (4096, "y\nthe end\n"))

    @needs_gdb
    def test_inspect_trap(self):
        result = self.call("inspect_trap", binary=binary("bounds"))["result"]
        self.assertFalse(result["isError"])
        found = json.loads(result["content"][0]["text"])
        self.assertEqual((found["trap"]["kind"], found["trap"]["index"]), ("bounds_check", 7))

    @needs_gdb
    def test_inspect_breakpoint(self):
        where = "values.blood:%d" % line("values", "let t = sum(nums)")
        result = self.call("inspect_breakpoint", binary=binary("values"), location=where)["result"]
        found = json.loads(result["content"][0]["text"])
        self.assertEqual(found["breakpoint"], where)
        self.assertIn({"name": "nums", "kind": "local", "type": "Vec_u64", "value": [10, 20, 30],
                       "line": line("values", "let nums: Vec<u64>")}, found["frames"][0]["locals"])

    def test_failures(self):
        missing = self.call("inspect_trap", binary=os.path.join(os.sep, "no", "such"))["result"]
        self.assertTrue(missing["isError"])
        self.assertEqual(self.call("inspect_breakpoint", binary="x")["error"]["code"], -32602)
        self.assertEqual(self.call("nope")["error"]["code"], -32602)
        replies = self.talk(b"not json\n", {"jsonrpc": "2.0", "id": 5, "method": "zap"})
        self.assertEqual([r["error"]["code"] for r in replies], [-32700, -32601])

    def test_bad_input_does_not_end_the_session(self):
        def call(**arguments):
            return {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "inspect_trap", "arguments": arguments}}

        *replies, last = self.talk(
            b"\xff\xfe\n",
            b"[" * 200000 + b"\n",
            b"[]\n",
            call(binary="a\0b"),
            call(binary="x", timeout=float("inf")),
            call(binary="x", timeout=10 ** 400),
            {"jsonrpc": "2.0", "id": 2, "method": "ping"})
        self.assertEqual([r["error"]["code"] for r in replies if "error" in r],
                         [-32700, -32700, -32600, -32602, -32602])
        self.assertIn("NUL", replies[3]["result"]["content"][0]["text"])
        self.assertEqual(last, {"jsonrpc": "2.0", "id": 2, "result": {}})

    def test_batch(self):
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        note = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        replies, = self.talk([ping, note, dict(ping, id=2)], [note])
        self.assertEqual([r["id"] for r in replies], [1, 2])

    def test_input_is_utf8_in_any_locale(self):
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "inspect_trap", "arguments": {"binary": "/no/caf\u00e9"}}}
        reply, = self.talk(json.dumps(message, ensure_ascii=False).encode() + b"\n",
                           env=environ(PYTHONIOENCODING="cp1252"))
        self.assertEqual(reply["result"]["content"][0]["text"], "no such file: /no/caf\u00e9")


if __name__ == "__main__":
    unittest.main()
