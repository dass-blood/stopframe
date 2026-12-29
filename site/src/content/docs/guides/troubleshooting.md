---
title: Troubleshooting
description: Recover missing trap symbols, unrecognised layouts, unresolved breakpoints, dropped values and missing GDB Python support.
---

Match the message in stderr or the report to a section below. The retries assume the [fixture checkout](../../quickstart/) and a shell in `tests/fixtures`.

## `gdb not found on PATH`

The CLI could not find GDB. Check `command -v gdb` and the `STOPFRAME_GDB` override. Unset an obsolete override, install a Python-enabled GDB and retry `stopframe run ./overflow`.

## GDB left no report

`GDB exited with … and left no report` means the driver did not run or failed to write readable JSON. The exit number varies. Check the preceding stderr for Python errors. Test the same GDB executable that stopframe uses.

```sh
"${STOPFRAME_GDB:-gdb}" -nx -q -batch -ex 'python import sys; print(sys.version)'
```

If the Python command is unavailable, install a GDB build with embedded Python. Setting up a separate Python environment won't change GDB. Retry the check and then `stopframe run ./overflow --json`.

## `the GDB driver failed`

The driver started and then hit an unexpected error. The message names it and stderr has the traceback. [Report a bug](../../development/contributing/) with both.

## `no Blood trap symbols found: traps will not be caught`

A stripped binary can exit with 101 before you see a frame. Confirm the executable is the one you compiled. Restore symbols and retry.

```sh
blood build overflow.main --dev --symbols -o overflow
stopframe run ./overflow
```

## `unrecognised Blood runtime: strings and sequences are not decoded`

The available runtime fingerprints disagree with the known layout. Check `blood --version` and rebuild with 0.0.25. Verify that `layout.match` becomes `fingerprint`.

If you have independently verified the same byte layout, try `stopframe run ./overflow --layout 0.0.25 --json`. This forces the layout even on a known runtime. An incorrect choice can produce plausible wrong values. It cannot restore symbols.

## `cannot break at`

Check the filename and line against the sources used to build the executable. Retry `stopframe run ./overflow --break overflow.blood:7 --json`. Compare `breakpoint` with `location.line`. GDB can move a request on a blank line to the next instruction.

## `optimized out`

The name exists in DWARF but GDB cannot recover its value. Rebuild with `--dev --symbols` and break just before the last use. If the name is absent altogether, check whether it is an unused argument or a local view omitted by the compiler.

## `dropped: its memory has been freed`

The owner passed its last use. In the [guard example](../../concepts/guard/), retry at `values.blood:30` instead of line 31. Disabling the guard may expose reused bytes.

## `blood build` crashes or hangs on arm64

Blood 0.0.25 can fail intermittently on arm64 Linux. Interrupt a hung build. Retry using a fresh cache directory.

```sh
cache=$(mktemp -d)
XDG_CACHE_HOME="$cache" blood build overflow.main --dev --symbols -o overflow
stopframe run ./overflow
```

Delete the temporary cache directory when finished. For a reproducible failure, [report a bug](../../development/contributing/).
