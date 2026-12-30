"""Runs inside GDB: start the program, wait for the first stop, write a report.

cli.py sets STOPFRAME_REQUEST, the path of a JSON file, in GDB's Python before
sourcing this one.
"""

import json
import linecache
import os
import re
import shlex
import signal
import sys
import threading
import traceback

import gdb

# First, so that another installed stopframe cannot take the name, and only for
# this import, so that nothing next to the package shadows a standard module.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import stopframe  # noqa: E402, F401

del sys.path[0]

from stopframe import decode, layouts  # noqa: E402

SETTINGS = (
    "set pagination off",
    "set confirm off",
    "set debuginfod enabled off",
    "set breakpoint pending off",
    "set print inferior-events off",
    "set print thread-events off",
    # Leave the program's own signal handling alone, but stop on fatal ones.
    "handle all nostop noprint pass",
    "handle SIGSEGV SIGBUS SIGFPE SIGILL SIGABRT SIGTRAP stop",
    "handle SIGINT stop nopass",
)
MAX_FRAMES = 64
# Where __blood_trap_bounds(site, index, len) finds index and len.
BOUNDS_REGISTERS = {
    "i386:x86-64": ("$rsi", "$rdx"),
    "aarch64": ("$x1", "$x2"),
}


class Failure(Exception):
    pass


class Run:
    def __init__(self, request):
        self.request = request
        self.warnings = []
        self.stop = None
        self.exit_code = None
        self.pid = 0
        self.has_pid = threading.Event()
        self.started = threading.Event()
        self.timer_lock = threading.Lock()
        self.timed_out = False
        self.traps = {}
        self.breaks = {}

    def execute(self):
        for line in SETTINGS:
            try:
                gdb.execute(line, to_string=True)
            except gdb.error:
                pass  # older GDB without this setting
        self.layout_version, how = self.request["layout"], self.request["layout_match"]
        self.layout_how = how
        self.layout = layouts.LAYOUTS.get(self.layout_version)
        if how == "absent":
            self.warnings.append("no Blood runtime symbols: stripped, or not a Blood program")
        elif how == "unknown":
            self.warnings.append(
                "unrecognised Blood runtime: strings and sequences are not decoded "
                "(--layout %s overrides this)" % layouts.DEFAULT
            )
        self.set_breakpoints()
        self.start()
        return self.report()

    def set_breakpoints(self):
        table = self.layout or layouts.LAYOUTS[layouts.DEFAULT]
        for symbol in trap_symbols(table):
            try:
                # "*": stop on the first instruction, while the arguments are
                # still in their registers.
                bp = gdb.Breakpoint("*" + symbol, internal=True)
            except gdb.error:
                continue
            self.traps[bp.number] = symbol
        if not self.traps:
            self.warnings.append("no Blood trap symbols found: traps will not be caught")
        for spec in self.request["breaks"]:
            path, _, line = spec.rpartition(":")
            try:
                bp = gdb.Breakpoint(source=path, line=int(line), internal=True)
            except gdb.error as e:
                raise Failure("cannot break at %s: %s" % (spec, e)) from None
            if bp.pending:
                raise Failure("cannot break at %s: no such file or line in the debug info" % spec)
            self.breaks[bp.number] = spec

    def start(self):
        set_arguments(self.request["args"])
        for name, value in self.request["environment"].items():
            if not set_variable(name, value):
                self.warnings.append("could not pass %s on to the program" % name)
        if self.request["guard"]:
            gdb.execute("set environment BLOOD_RT_GUARD=1")
        else:
            gdb.execute("unset environment BLOOD_RT_GUARD")
        # GDB starts the program through $SHELL, whose startup files can print,
        # change the environment or refuse. The program's own copy of the
        # variable was taken when GDB started and keeps its value.
        # "startup-with-shell off" would avoid the shell, but then older GDBs
        # split arguments at every space, whatever the quoting.
        os.environ["SHELL"] = "/bin/sh"
        gdb.events.stop.connect(self.on_stop)
        gdb.events.exited.connect(self.on_exit)
        gdb.events.new_objfile.connect(self.on_started)
        # A statically linked program may load no further object files.
        gdb.events.new_thread.connect(self.on_thread)
        timer = None
        if self.request["timeout"]:
            timer = threading.Timer(self.request["timeout"], self.on_timeout)
            timer.daemon = True
            timer.start()
        try:
            gdb.execute("run", to_string=True)
        except gdb.error as e:
            raise Failure("GDB could not run the program: %s" % e) from None
        finally:
            if timer:
                timer.cancel()
                # cancel() cannot stop an already running callback. Wake it
                # even if startup failed before GDB reported a process.
                with self.timer_lock:
                    self.pid = 0
                    self.has_pid.set()
                    self.started.set()
                timer.join()

    def on_stop(self, event):
        self.stop = event

    def on_exit(self, event):
        self.exit_code = getattr(event, "exit_code", None)

    def on_thread(self, _event):
        pid = gdb.selected_inferior().pid
        if pid:
            self.pid = pid
            self.has_pid.set()

    def on_started(self, event):
        self.on_thread(event)
        if self.pid:
            self.started.set()

    def on_timeout(self):
        # Runs on its own thread, so no gdb calls here. A short timeout can end
        # before the program has a pid.
        self.has_pid.wait()
        # new_thread can fire while GDB is still in the startup shell.
        # Prefer the loader event, with a bounded wait for static programs.
        self.started.wait(0.25)
        with self.timer_lock:
            if not self.pid:
                return
            try:
                os.kill(self.pid, signal.SIGINT)
                self.timed_out = True
            except ProcessLookupError:
                pass  # it has just exited

    def report(self):
        report = {
            "program": self.request["binary"],
            "args": self.request["args"],
            "status": None,
            "layout": {"version": self.layout_version, "match": self.layout_how},
            "heap_check": "guard" if self.request["guard"] else "freelist",
            "warnings": self.warnings,
        }
        if gdb.selected_inferior().pid == 0:
            if self.exit_code is None:
                report["status"] = "killed"
            else:
                report["status"] = "exited"
                report["exit_code"] = self.exit_code
            return report
        self.describe_stop(report)
        frames, location = self.frames()
        report["location"] = location
        report["frames"] = frames
        if len(gdb.selected_inferior().threads()) > 1:
            self.warnings.append("other threads were running; only the stopping thread is shown")
        if location is None:
            self.warnings.append("no Blood debug info here; build with --dev --symbols")
        return report

    def describe_stop(self, report):
        if isinstance(self.stop, gdb.BreakpointEvent):
            for bp in self.stop.breakpoints:
                if bp.number in self.traps:
                    report["status"] = "trap"
                    report["trap"] = self.trap(self.traps[bp.number])
                    return
            for bp in self.stop.breakpoints:
                if bp.number in self.breaks:
                    report["status"] = "breakpoint"
                    report["breakpoint"] = self.breaks[bp.number]
                    return
        if isinstance(self.stop, gdb.SignalEvent):
            if self.timed_out and self.stop.stop_signal == "SIGINT":
                report["status"] = "timeout"
                report["timeout"] = self.request["timeout"]
                return
            report["status"] = "signal"
            report["signal"] = self.stop.stop_signal
            return
        report["status"] = "stopped"

    def trap(self, symbol):
        kind = symbol[len(layouts.TRAP_PREFIX):]
        if kind != "bounds":
            return {"kind": kind, "symbol": symbol}
        trap = {"kind": "bounds_check", "symbol": symbol}
        # Another runtime may pass something else in these registers.
        registers = BOUNDS_REGISTERS.get(gdb.newest_frame().architecture().name())
        if registers and self.layout is not None:
            index, length = (int(gdb.parse_and_eval(r)) & layouts.MASK64 for r in registers)
            trap["index"], trap["len"] = index, length
        return trap

    def frames(self):
        mem = decode.process_memory(self.layout or layouts.LAYOUTS[layouts.DEFAULT])
        decoder = decode.Decoder(
            self.layout,
            mem,
            require_guard=self.request["guard"],
            max_items=self.request["max_items"],
            max_bytes=self.request["max_bytes"],
        )
        frames = []
        location = None
        frame = gdb.newest_frame()
        while frame is not None:
            if len(frames) == MAX_FRAMES:
                self.warnings.append("backtrace cut at %d frames" % MAX_FRAMES)
                break
            entry = describe_frame(frame, len(frames))
            if entry["file"] and not entry["std"]:
                entry["locals"] = local_values(frame, decoder)
                if location is None:
                    location = {
                        "frame": entry["index"],
                        "function": entry["function"],
                        "file": entry["file"],
                        "line": entry["line"],
                        "source": source_line(frame, entry["line"]),
                    }
            frames.append(entry)
            try:
                frame = frame.older()
            except gdb.error as e:
                self.warnings.append("backtrace stopped early: %s" % e)
                break
        if decoder.unverified:
            self.warnings.append(
                "%d heap values could not be proven live and may be stale; "
                "run without --no-guard to check them" % decoder.unverified
            )
        return frames, location


def trap_symbols(table):
    """Every trap entry point: the ones we know, then any others in the binary."""
    symbols = [layouts.TRAP_PREFIX + kind for kind in table["traps"]]
    try:
        listing = gdb.execute("info functions ^" + layouts.TRAP_PREFIX, to_string=True)
    except gdb.error:
        listing = ""
    symbols += re.findall(r"(?<![\w.$])%s\w+(?![\w.$@])" % layouts.TRAP_PREFIX, listing)
    return list(dict.fromkeys(symbols))


def set_arguments(args):
    inferior = gdb.selected_inferior()
    if hasattr(inferior, "arguments"):  # GDB 14 and later
        inferior.arguments = args
        return
    # Older GDBs only have the command, and a command ends at a line break.
    for text in args:
        if "\n" in text or "\r" in text:
            raise Failure("GDB %s cannot pass on an argument with a line break, GDB 14 can: %a"
                          % (gdb.VERSION, text))
    gdb.execute("set args " + shlex.join(args))


def set_variable(name, value):
    """Set or, with None, remove a variable for the program. False if GDB cannot."""
    inferior = gdb.selected_inferior()
    try:
        if value is None:
            gdb.execute("unset environment " + name)
        elif hasattr(inferior, "set_env"):  # GDB 14 and later
            inferior.set_env(name, value)
        elif "\n" in value or "\r" in value:
            return False
        else:
            gdb.execute("set environment %s=%s" % (name, value))
    except (gdb.error, UnicodeError):
        return False
    return True


def describe_frame(frame, index):
    sal = frame.find_sal()
    name = frame.name()
    return {
        "index": index,
        "function": name,
        "file": sal.symtab.filename if sal.symtab else None,
        "line": sal.line if sal.symtab else None,
        "pc": "0x%x" % frame.pc(),
        "std": bool(name and name.startswith("std.")),
    }


def source_line(frame, line):
    path = frame.find_sal().symtab.fullname()
    try:
        return linecache.getline(path, line).strip() or None
    except UnicodeEncodeError:  # a path the locale cannot spell
        return None


def local_values(frame, decoder):
    """Arguments and locals in scope, in source order.

    A name declared again hides the earlier one, in the same scope or an outer
    one. All are listed and the hidden ones are marked.
    """
    out = []
    seen = set()
    try:
        block = frame.block()
    except RuntimeError:
        return out
    current = frame.find_sal().line
    while block is not None and not block.is_global and not block.is_static:
        here = []
        for symbol in block:
            if not (symbol.is_variable or symbol.is_argument):
                continue
            if symbol.name.startswith("__"):
                continue  # compiler temporaries
            entry = {
                "name": symbol.name,
                "kind": "arg" if symbol.is_argument else "local",
                "type": decode.type_name(symbol.type),
                "line": symbol.line,
            }
            try:
                entry["value"] = decoder.decode(symbol.value(frame))
            except gdb.error as e:
                entry["value"] = decode.unsupported(str(e), entry["type"])
            here.append(entry)
        mark_shadowed(here, seen, current)
        out += here
        if block.function is not None:
            break
        block = block.superblock
    # Stable, so arguments sharing a line keep their order.
    out.sort(key=lambda e: (e["kind"] != "arg", e["line"]))
    return out


def mark_shadowed(entries, seen, current):
    """Mark the entries of one block whose name means something else at line current.

    seen holds the names declared in the blocks inside this one, and gains
    the names declared here.
    """
    by_name = {}
    # By line, because GDB does not keep the order of declaration.
    for entry in sorted(entries, key=lambda e: e["line"]):
        by_name.setdefault(entry["name"], []).append(entry)
    for name, same in by_name.items():
        # A declaration only counts once the program is past its line.
        live = ([e for e in same if e["line"] < current]
                or [e for e in same if e["line"] == current] or same)[-1]
        for entry in same:
            if name in seen or entry is not live:
                entry["shadowed"] = True
    seen.update(by_name)


def main(request):
    try:
        result = Run(request).execute()
    except Failure as e:
        result = {"error": str(e)}
    except Exception as e:
        traceback.print_exc()
        result = {"error": "the GDB driver failed: %s: %s" % (type(e).__name__, e)}
    folder = os.path.dirname(STOPFRAME_REQUEST)  # noqa: F821
    name = request["out"].encode("ascii") if isinstance(folder, bytes) else request["out"]
    with open(os.path.join(folder, name), "w") as f:
        json.dump(result, f)
    if gdb.selected_inferior().pid:
        gdb.execute("kill", to_string=True)


if __name__ == "__main__":
    with open(STOPFRAME_REQUEST) as request_file:  # noqa: F821
        main(json.load(request_file))
