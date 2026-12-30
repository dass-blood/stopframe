---
name: stopframe
description: Run a Blood binary under GDB on Linux and report where it stopped, with the backtrace and decoded locals as text or JSON. Use when a compiled Blood program traps, crashes or hangs, when a task needs the value of a local at some line, or when GDB shows Blood strings and enums as empty.
---

# stopframe

Runs a Blood binary under GDB on Linux (x86_64 and arm64), stops at the first trap, breakpoint, fatal signal, timeout or exit, and prints the backtrace with decoded locals. Needs Python 3.10+ and GDB built with Python support. Tested with Blood 0.0.25.

## Install

Version 0.1.1 is on PyPI, Homebrew and Scoop:

```sh
pip install stopframe
brew install dass-blood/tap/stopframe
scoop bucket add dass-blood https://github.com/dass-blood/scoop-bucket
scoop install stopframe
```

Or clone `https://github.com/dass-blood/stopframe` and run `bin/stopframe`, or unpack an archive from its releases page. None of these install GDB. Set `STOPFRAME_GDB` if GDB is not `gdb` on `PATH`.

## Run and inspect

Build with `--dev --symbols` using the package entry (`namespace.main`, not a file path). `--release --symbols` works, but locals may be optimised out and breakpoints may slide to a later line.

```sh
blood build overflow.main --dev --symbols -o ./overflow
stopframe run ./overflow --timeout 30 --json > report.json
jq '{status, exit_code, trap, location, warnings, locals: (.location.frame as $f | if $f != null then .frames[$f].locals else null end)}' report.json
```

More invocations (`stopframe run --help` lists every flag):

```sh
stopframe run ./app --break foo.blood:42 --timeout 30 --json -- arg1 arg2
stopframe run ./app --no-guard --max-items 64 --max-bytes 1024 --layout 0.0.25
```

- `run` prints the report to stdout, sends program output to stderr, and terminates the stopped process once the report is written.
- `--break file:line` (or `src/file.blood:line`) is repeatable and stops on the first hit before that line runs.
- `--max-bytes` (default 512) clips strings. `--max-items` defaults to 32. All numeric limits must be positive.
- `--layout VERSION` forces a Blood layout version when the runtime symbol fingerprint is unrecognised.
- Before GDB 14, program arguments with line breaks are refused with exit code 2.

## Reading the result

Exit codes: `0` whenever a report was written (regardless of what the program did), `2` if stopframe could not run the target or received invalid options, `130` on keyboard interrupt.

Check `status`, `exit_code` and `warnings` instead of the exit code:

- `status` is `trap`, `breakpoint`, `signal`, `timeout`, `exited`, `killed` or `stopped`.
- `exited` with `exit_code: 101` and a warning about missing trap symbols means the trap was missed; rebuild with both `--dev` and `--symbols`.
- `location` can be `null`, and both `location` and `frames` are omitted on `exited` and `killed`. Compare `breakpoint` with `location` because GDB slides breakpoints off lines that emit no instructions.
- `trap` includes `kind` and `symbol` (`__blood_trap_*`); `__blood_trap_bounds` also includes `index` and `len` on supported targets with a known or forced layout (`__blood_trap_bounds_check` does not).
- Special value shapes:
  - `{"unsupported": reason, "type": name}`: opaque or freed value, never zero or empty.
  - `{"items": [...], "len": N, "truncated": true}` (or `"text"` for `str`): clipped by `--max-items` or `--max-bytes`.
  - `{"items": [], "len": 0, "maybe_moved": true}` (or `"text": ""` for `str`): all-zero storage, which is either empty or moved-from.
  - `{"float": "nan" | "inf" | "-inf"}`: non-finite float.
- `"shadowed": true` marks a local whose name was declared again, in the same scope or an inner one.
- `u64` values are emitted as exact JSON integers (use arbitrary-precision parsing if values exceed 2^53).

Decoded: integers, floats, `bool`, `str` (inline, static, heap and borrowed), `Vec<T>`, `[T]`, `[T; N]`, `view str`, structs, tuples and enums whose variants carry no fields.

Not decoded: `Option`, `Result`, data-bearing enums, `Box<T>`, `Map`, `Set`, and non-empty sequences of zero-sized elements such as `Vec<()>`. To inspect an opaque payload, bind it to a plain local and break after that line.

## Interactive GDB and conditional breakpoints

`stopframe run` stops on the first hit only. For a conditional breakpoint without editing `~/.gdbinit`:

```sh
stopframe gdb-init > /tmp/stopframe.gdb
gdb -nx -q -batch -x /tmp/stopframe.gdb -ex 'break foo.blood:42 if i == 7' -ex run -ex bt -ex 'info locals' ./app
```

Appending `stopframe gdb-init` to `~/.gdbinit` loads the pretty-printers and sets `BLOOD_RT_GUARD=1` for all GDB sessions (only Blood binaries read it).

## MCP

`stopframe mcp` serves two stdio tools (strict schema; unknown arguments return JSON-RPC `-32602`; at most 1 MiB per line and 50 requests per batch):

- `inspect_trap`: `{"binary": "...", "args": [...], "timeout": 30}`
- `inspect_breakpoint`: `{"binary": "...", "location": "file:line", "args": [...], "timeout": 30}`

When `isError` is `false`, `content[0].text` is the JSON report plus `output` (the last 4,096 bytes of combined output, UTF-8 with replacement). Target stdin is null, and the binary runs with the caller's permissions.

## Limits

- Stale values: Blood frees owners right after their last use while DWARF keeps them in scope. stopframe runs with `BLOOD_RT_GUARD=1` so freed heap values report `dropped: its memory has been freed`; break at or before the last use rather than passing `--no-guard`. Very long runs can eventually reuse guard addresses, and moved inline/static strings or scalars may still show their previous value.
- Linux only (x86_64 and arm64): heap liveness checks read `/proc`. CodeLLDB and LLDB are not supported.
- Only the stopping thread is shown, up to 64 frames, and decoding stops past depth 8 or at a pointer cycle.
- Unused arguments and some local views or slices are omitted by Blood's DWARF and cannot be listed.
- On unrecognised Blood versions, stopframe refuses layout-dependent strings, vectors, buffers, slices and views, and omits `index` and `len`, unless `--layout 0.0.25` is given.
