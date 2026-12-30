![stopframe: inspect traps and decoded locals](assets/banner.png)

[![CI](https://github.com/dass-blood/stopframe/actions/workflows/ci.yml/badge.svg)](https://github.com/dass-blood/stopframe/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-online-blue)](https://dass-blood.github.io/stopframe/)
[![Release](https://img.shields.io/github/v/release/dass-blood/stopframe?display_name=tag)](https://github.com/dass-blood/stopframe/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![Blood 0.0.25](https://img.shields.io/badge/blood-0.0.25-b3202c)](https://github.com/anomalyco/blood/releases/tag/v0.0.25)

# <img src="assets/icon.png" width="36" height="36" align="absmiddle" alt=""> stopframe

Runs a [Blood](https://github.com/anomalyco/blood) program under GDB, stops where it traps (or at a line you pick), and prints the backtrace with decoded locals. There is a JSON mode for scripts, and the same decoders load into interactive GDB as pretty-printers.

Blood's own trap message gives you the kind, the line and a list of functions. It does not give you the values. GDB on its own shows every `str` and enum as `{<No data fields>}`.

```
$ blood build overflow.main --dev --symbols -o overflow
$ stopframe run ./overflow
trap: integer_overflow
  at overflow.blood:6 in overflow.add_small
     let sum = a + b
#0 __blood_trap_integer_overflow  0x55555555ad30
#1 overflow.add_small  overflow.blood:6
     a: u8 = 200
     b: u8 = 100
     label: str = "adding"
#2 overflow.total  overflow.blood:14
     start: u8 = 100
     step: u8 = 100
     once: u8 = 200
#3 overflow.main  overflow.blood:18
#4 main  0x555555573aea
```

Tested with Blood 0.0.25 on x86_64 and arm64 Linux, with GDB 15.1, 17.1 and 18.1. Older GDBs may work, but the tests do not cover them. Before GDB 14, program arguments cannot contain line breaks.

## Install

Version 0.1.1 is on PyPI, Homebrew and Scoop. Pick one:

```
pip install stopframe                       # PyPI
brew install dass-blood/tap/stopframe       # Homebrew
```

On Windows, with Scoop:

```
scoop bucket add dass-blood https://github.com/dass-blood/scoop-bucket
scoop install stopframe
```

You also need GDB built with Python support, which none of these install. Without Homebrew you need Python 3.10 or later too. Debugging itself only works on Linux, see [Other limits](#other-limits).

There is nothing to build, so a clone works as well: run `bin/stopframe` from it or symlink that into your `PATH`. The [releases page](https://github.com/dass-blood/stopframe/releases) has the wheel and an archive per platform.

Documentation: <https://dass-blood.github.io/stopframe/>

For a coding agent, `npx skills add dass-blood/stopframe` installs [`skills/stopframe/SKILL.md`](skills/stopframe/SKILL.md), a one-page reference for the commands, the JSON and the limits.

## Usage

```
stopframe run <binary> [--break file:line]... [--json] [options] [-- args...]
```

The program stops at the first of: a trap, a breakpoint, a fatal signal, the timeout, or its own exit. The report goes to stdout. The program's output goes to stderr so it does not mix with the JSON.

| Option | |
|---|---|
| `--break file:line` | Stop here too. Repeatable. The line itself has not run yet. |
| `--json` | Print the report as JSON. |
| `--timeout SEC` | Interrupt the program and report where it was. |
| `--max-items N`, `--max-bytes N` | How much of a sequence (32) or string (512) to show. |
| `--no-guard` | Keep the normal allocator, even if `BLOOD_RT_GUARD` is set in your shell. See [stale values](#stale-values). |
| `--layout VERSION` | Assume a Blood version when the runtime is not recognised. |

The exit code is 0 whenever there is a report, whatever the program did, and 2 when stopframe could not run it.

### JSON

`status` is `trap`, `breakpoint`, `signal`, `timeout`, `exited`, `killed`, or `stopped` for a stop that fits none of these. Trimmed:

```json
{
  "status": "trap",
  "layout": {"version": "0.0.25", "match": "fingerprint"},
  "warnings": [],
  "trap": {"kind": "bounds_check", "symbol": "__blood_trap_bounds", "index": 7, "len": 3},
  "location": {"frame": 1, "function": "bounds.pick", "file": "bounds.blood", "line": 6,
               "source": "let got = xs[at]"},
  "frames": [
    {"index": 1, "function": "bounds.pick", "file": "bounds.blood", "line": 6,
     "locals": [{"name": "xs", "kind": "arg", "type": "slice", "line": 4, "value": [10, 20, 30]}]}
  ]
}
```

`location.frame` is the index of the innermost frame that is your code rather than the runtime or `std`.

Most values map to the obvious JSON. The others are objects:

- `{"unsupported": reason, "type": name}`: not decoded, and why.
- `{"items": [...], "len": 5000, "truncated": true}`: cut by `--max-items`. Strings use `text` instead of `items`.
- `{"items": [], "len": 0, "maybe_moved": true}`: the variable is all zeroes. That is an empty `Vec`, but it is also what some moves leave behind, and the two look the same.
- `{"float": "nan"}`, and the same for infinities.

`u64` values are written as exact integers, so a parser that reads numbers as doubles will round the large ones.

### In GDB

```
$ stopframe gdb-init >> ~/.gdbinit
$ gdb ./values
(gdb) break values.blood:30
(gdb) run
(gdb) info locals
nums = Vec_u64 len=3 = {10, 20, 30}
long = "seed-this string is long enough to live on the heap"
maybe = <unsupported: Option_u64 is opaque in DWARF>
```

`gdb-init` prints two lines: one sources the printers, the other sets `BLOOD_RT_GUARD=1` for programs started from GDB. In your `.gdbinit` that second line applies to every GDB session, but only Blood programs read it.

In VS Code, the C/C++ extension (`cppdbg`) drives GDB, so putting the first line in `setupCommands` should be enough. I have not tested that. CodeLLDB will not work: it uses LLDB, and there is no LLDB support here yet.

### MCP

`stopframe mcp` serves two tools over stdio, `inspect_trap` and `inspect_breakpoint`. They return the same JSON as the command line plus the last 4 KB of program output. The default timeout is 30 seconds.

These tools run whatever binary they are given, with your permissions.

## What gets decoded

| Type | |
|---|---|
| integers, floats, `bool` | yes |
| `str` | yes: inline (up to 23 bytes), static, heap and borrowed |
| `Vec<T>`, `[T]`, `[T; N]`, `view str` | yes |
| structs, tuples | yes, field by field |
| enums where no variant has fields | yes, by variant name |
| `Option`, `Result`, other enums with fields | no. DWARF gives a size and nothing else |
| `Box<T>` | no, same reason |
| `Map`, `Set` | no. The fields are described, but I have not worked out how removed entries look |

Some variables are missing from the debug info altogether, so they cannot be listed: arguments that are never used, and some local views and slices.

## Stale values

Blood frees an owner right after its last use, but the debug info keeps the variable in scope until the end of the block. Its pointer still looks fine and now leads to freed memory. A plain GDB printer shows whatever is there:

```blood
let nums: Vec<u64> = [10, 20, 30]
let t = sum(nums)      // last use, freed here
let used = t + 1       // stop here: nums is garbage, and still "in scope"
```

So stopframe starts the program with `BLOOD_RT_GUARD=1`, the runtime's guard allocator. That puts each block next to an inaccessible page and makes the block inaccessible when it is freed. A heap value is decoded only if the page map shows it is live. Otherwise you get `unsupported: dropped: its memory has been freed`.

The limits of this:

- The guard allocator is slower and uses at least a page per block. An allocation-heavy loop took about 10 seconds for a million rounds.
- It reuses addresses eventually. In a long run a stale pointer could land on a newer live block and show that block's contents.
- With `--no-guard`, or if you attach to a running process, only blocks still on the allocator's free list are recognised as freed. `run` adds a warning when it showed a value it could not check; interactive GDB does not.
- Inline and static strings, and plain numbers, live in the variable itself. After a move the old name may still show its last value.

## Other limits

- Linux only, on x86_64 and arm64. On macOS and Windows the command starts and CI runs the tests that need no debugger, but debugging a program there is untested. The liveness check needs `/proc`, so it will not work on either.
- On arm64 Linux, `blood build` 0.0.25 itself crashes or hangs now and then. Running it again helps, if need be with an empty `XDG_CACHE_HOME`.
- Use `--dev --symbols`. `--release --symbols` works, but expect optimised-out values and breakpoints that slide to a later line.
- Only the thread that stopped is shown.
- If a line has no code, GDB moves the breakpoint to the next one that does. Compare `breakpoint` (what you asked for) with `location`.
- Blood's debug info does not record the compiler version. stopframe recognises 0.0.25 by the content hashes in two runtime symbol names. On any other version it says so, still stops at every trap it finds, and refuses strings, sequences and the index and length of a bounds trap; `--layout 0.0.25` overrides that, at your own risk.

## Tests

```
PATH=/path/to/blood/bin:$PATH python3 -m unittest discover -s tests
```

This compiles the programs in `tests/fixtures` and runs stopframe on them, so it needs `blood` 0.0.25 and `gdb`. Without them, or outside Linux, only the tests that do not need a debugger run.

[CONTRIBUTING.md](CONTRIBUTING.md) covers the rest, including how to add a Blood version.

## License

MIT
