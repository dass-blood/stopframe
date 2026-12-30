"""The stopframe command."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from . import __version__, layouts

HERE = os.path.dirname(os.path.realpath(__file__))
GDB_INIT = os.path.join(HERE, "gdb_init.py")
DRIVER = os.path.join(HERE, "driver.py")
# The driver interrupts the program itself; the extra time is for a hung GDB.
GRACE = 20
MAX_TIMEOUT = threading.TIMEOUT_MAX - GRACE
# What GDB must not see. It would ask these servers for debug info, giving away
# build IDs, and its own Python would load modules meant for another one.
GDB_ENVIRONMENT = {"DEBUGINFOD_URLS": "", "PYTHONPATH": None, "PYTHONHOME": None}


class Error(Exception):
    pass


def inspect(binary, args=(), breaks=(), timeout=None, guard=True, layout=None,
            max_items=32, max_bytes=512, stdin=None, output=None):
    """Run a program under GDB and return the report as a dict.

    The program's stdout and stderr go to `output` (default: our stderr).
    """
    for text in (binary, *args, *breaks):
        check_text(text)
    path = os.path.realpath(binary)
    if not os.path.isfile(path):
        raise Error("no such file: %s" % binary)
    if not os.access(path, os.X_OK):
        raise Error("not executable: %s" % binary)
    for spec in breaks:
        if not re.fullmatch(r".+:[1-9][0-9]*", spec):
            raise Error("breakpoint must be file:line, got %r" % spec)
    if timeout is not None and not 0 < timeout <= MAX_TIMEOUT:
        raise Error("timeout must be above zero and at most %d seconds" % MAX_TIMEOUT)
    if layout and layout not in layouts.LAYOUTS:
        raise Error("no layout for Blood %s, only for %s" % (layout, ", ".join(sorted(layouts.LAYOUTS))))
    gdb = shutil.which(os.environ.get("STOPFRAME_GDB", "gdb"))
    if gdb is None:
        raise Error("gdb not found on PATH")
    # Here rather than in the driver, whose Python cannot open every path when
    # the locale is C.
    try:
        found, how = layouts.identify_file(path)
    except OSError as e:
        raise Error("cannot read %s: %s" % (binary, e.strerror)) from None
    if layout:
        found, how = layout, "forced"
    with tempfile.TemporaryDirectory(prefix="stopframe-") as tmp:
        request = {
            "binary": path,
            "args": list(args),
            "breaks": list(breaks),
            "timeout": timeout,
            "guard": guard,
            "layout": found,
            "layout_match": how,
            # The program still gets these the way they were.
            "environment": {name: os.environ.get(name) for name in GDB_ENVIRONMENT},
            "max_items": max_items,
            "max_bytes": max_bytes,
            "out": "report.json",
        }
        # A file, because one command-line word is limited to 128 KB on Linux.
        request_file = os.path.join(tmp, "request.json")
        with open(request_file, "w") as f:
            json.dump(request, f)
        # GDB's embedded Python can have an ASCII filesystem encoding even
        # when this process uses UTF-8. Preserve the actual POSIX path bytes.
        if os.name == "posix":
            request_file = os.fsencode(request_file)
        command = [gdb, "-nx", "-q", "-batch-silent",
                   # Scripts embedded in the program must not run in GDB.
                   "-iex", "set auto-load off",
                   # What GDB encodes arguments with. Otherwise it follows the
                   # locale, and C has no accents.
                   "-iex", "set host-charset %s" % sys.getfilesystemencoding().upper(),
                   "-ex", "python STOPFRAME_REQUEST = %a" % request_file,
                   "-x", DRIVER, path]
        environment = dict(os.environ)
        for name, value in GDB_ENVIRONMENT.items():
            environment.pop(name, None)
            if value is not None:
                environment[name] = value
        try:
            done = subprocess.run(command, env=environment, stdin=stdin, stdout=output or sys.stderr,
                                  stderr=output or sys.stderr,
                                  timeout=timeout + GRACE if timeout else None)
        except subprocess.TimeoutExpired:
            raise Error("GDB did not answer after the timeout") from None
        try:
            with open(os.path.join(tmp, request["out"])) as f:
                report = json.load(f)
        except (OSError, ValueError):
            raise Error("GDB exited with %d and left no report; it needs Python support"
                        % done.returncode) from None
    if "error" in report:
        raise Error(report["error"])
    return report


def check_text(text):
    """Refuse what GDB cannot pass on: NUL, and bytes the locale cannot decode."""
    try:
        text.encode(sys.getfilesystemencoding())
    except UnicodeEncodeError:
        raise Error("cannot be encoded: %a" % text) from None
    if "\0" in text:
        raise Error("contains a NUL character: %a" % text)


def headline(report):
    status = report["status"]
    if status == "trap":
        trap = report["trap"]
        text = "trap: " + trap["kind"]
        if "index" in trap:
            text += ", index %d out of bounds for len %d" % (trap["index"], trap["len"])
        return text
    if status == "breakpoint":
        return "breakpoint: " + report["breakpoint"]
    if status == "signal":
        return "signal: " + report["signal"]
    if status == "timeout":
        return "timeout: still running after %gs" % report["timeout"]
    if status == "exited":
        return "exited with code %d" % report["exit_code"]
    return status


def show(value):
    if isinstance(value, dict) and "unsupported" in value:
        return "<unsupported: %s>" % value["unsupported"]
    return json.dumps(value, ensure_ascii=False)


def render(report):
    lines = [headline(report)]
    location = report.get("location")
    if location:
        lines.append("  at %s:%d in %s" % (location["file"], location["line"], location["function"]))
        if location["source"]:
            lines.append("     %s" % location["source"])
    for frame in report.get("frames", ()):
        where = "%s:%d" % (frame["file"], frame["line"]) if frame["file"] else frame["pc"]
        lines.append("#%d %s  %s" % (frame["index"], frame["function"] or "??", where))
        for var in frame.get("locals", ()):
            note = "  (shadowed)" if var.get("shadowed") else ""
            lines.append("     %s: %s = %s%s" % (var["name"], var["type"], show(var["value"]), note))
    lines += ["warning: " + w for w in report["warnings"]]
    return "\n".join(lines)


def positive(kind):
    def parse(text):
        number = kind(text)
        if not number > 0:
            raise argparse.ArgumentTypeError("must be above zero")
        return number
    return parse


def build_parser():
    parser = argparse.ArgumentParser(prog="stopframe", description="Trap post-mortems for Blood programs.")
    parser.add_argument("--version", action="version", version="stopframe " + __version__)
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser(
        "run", help="run a program and report the first trap or breakpoint",
        usage="stopframe run <binary> [--break file:line]... [--json] [options] [-- args...]",
        epilog="The report goes to stdout, the program's own output to stderr.")
    run.add_argument("binary")
    run.add_argument("--break", dest="breaks", action="append", default=[], metavar="FILE:LINE",
                     help="stop here too; may be repeated")
    run.add_argument("--json", action="store_true", help="print the report as JSON")
    run.add_argument("--timeout", type=positive(float), metavar="SEC",
                     help="interrupt the program after SEC seconds and report where it was")
    run.add_argument("--no-guard", action="store_true",
                     help="keep the normal allocator: faster, but stale values can slip through")
    run.add_argument("--layout", choices=sorted(layouts.LAYOUTS),
                     help="assume this Blood version when the runtime is not recognised")
    run.add_argument("--max-items", type=positive(int), default=32, metavar="N",
                     help="elements shown per sequence (default 32)")
    run.add_argument("--max-bytes", type=positive(int), default=512, metavar="N",
                     help="bytes shown per string (default 512)")

    commands.add_parser("gdb-init", help="print the lines that load the pretty-printers in GDB")
    commands.add_parser("mcp", help="serve inspect_trap and inspect_breakpoint over stdio")
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    program_args = []
    if "--" in argv:
        cut = argv.index("--")
        argv, program_args = argv[:cut], argv[cut + 1:]
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    options = parser.parse_args(argv)
    if program_args and options.command != "run":
        parser.error("%s takes no program arguments" % options.command)
    if options.command == "gdb-init":
        print("source %s" % GDB_INIT)
        print("set environment BLOOD_RT_GUARD=1")
        return 0
    if options.command == "mcp":
        from . import mcp
        # Bytes, because MCP is UTF-8 whatever the locale or the platform says.
        try:
            return mcp.serve(sys.stdin.buffer, sys.stdout.buffer)
        except KeyboardInterrupt:
            return 130
    try:
        report = inspect(options.binary, program_args, options.breaks, options.timeout,
                         not options.no_guard, options.layout, options.max_items, options.max_bytes)
    except Error as e:
        print("stopframe: %s" % e, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    if options.json:
        print(json.dumps(report, indent=2))
    else:
        print(render(report))
    return 0
