---
title: CLI reference
description: Syntax, flags, environment, streams and exit codes for stopframe run, gdb-init and mcp.
---

Use `run` for a single report, `gdb-init` to load interactive printers, or `mcp` for a stdio session. Run `stopframe --version` for the installed version. `-h` and `--help` work at the top level and on each subcommand.

## run

```text
stopframe run <binary> [--break file:line]... [--json] [options] [-- args...]
```

Supply an executable file. Use a Blood build with `--dev --symbols` for source lines and locals. The CLI resolves the path, starts GDB in batch mode, captures the first stop or termination, then kills the program if it is still running. All program side effects up to that point persist.

| Argument | Default | Meaning |
| --- | --- | --- |
| `binary` | Required | Path to an executable file |
| `--break FILE:LINE` | None | Add a stop before an executable line. Repeat for more stops. Use a positive line number without leading zeros. |
| `--json` | Off | Write one indented [JSON report](../json/) instead of text |
| `--timeout SEC` | None | Interrupt after a positive number of seconds. Fractions allowed. The CLI gives GDB another 20 seconds to respond. |
| `--max-items N` | 32 | Positive integer limit per sequence |
| `--max-bytes N` | 512 | Positive integer byte limit per string |
| `--no-guard` | Off | Run without `BLOOD_RT_GUARD`, even if your shell sets it. See [stale values](../../concepts/guard/). |
| `--layout VERSION` | Detect | Force a layout. The only choice is `0.0.25`. |
| `-- args...` | Empty | Pass the remaining words to the program, including words starting with a dash |

Set `STOPFRAME_GDB` to choose another GDB executable. The default is `gdb` on `PATH`. The report goes to stdout. Program stdout, program stderr and GDB diagnostics go to stderr. Standard input is inherited.

GDB starts the program through `/bin/sh`, so your login shell and its startup files play no part. Arguments must be valid text in your locale. GDB before 14 cannot take line breaks in them, so stopframe refuses those. Scripts embedded in the program for GDB to load are ignored.

GDB runs with an empty `DEBUGINFOD_URLS` and without `PYTHONPATH` and `PYTHONHOME`. It then asks no server for debug info, and its own Python ignores your virtual environment. The program still gets all three as you set them.

Example from `tests/fixtures` with the [build tools](../../installation/) installed

```sh
blood build checks.main --dev --symbols -o checks
stopframe run ./checks --timeout 5 -- divide
```

The first line of the report is `trap: division_by_zero`. Remove the example with `rm -f checks`.

## gdb-init

```sh
stopframe gdb-init
```

No required inputs or command-specific flags. Prints two lines on stdout. The absolute path varies with the installation.

```text
source /absolute/path/to/stopframe/gdb_init.py
set environment BLOOD_RT_GUARD=1
```

The command leaves your init files untouched. [Load these lines in GDB](../../guides/gdb/) to enable the printers.

## mcp

```sh
stopframe mcp
```

No command-specific flags. Reads one JSON-RPC message per line on stdin and writes replies to stdout until EOF. Each tool call defaults to 30 seconds. See the [tool reference](../mcp/) for validation and errors.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Report written, including a trap, timeout or nonzero program exit. Also normal completion of help, version, `gdb-init` or `mcp` at EOF. |
| 2 | Argument error or inspection failure. Check stderr. No report on stdout. |
| 130 | The CLI catches a keyboard interrupt during inspection. |

A malformed breakpoint fails before GDB starts. Try this with the [quick-start executable](../../quickstart/).

```sh
stopframe run ./overflow --break overflow.blood
```

Stderr

```text
stopframe: breakpoint must be file:line, got 'overflow.blood'
```

Retry with `--break overflow.blood:7`. For a program exit, read `exit_code` in the [report schema](../json/).
