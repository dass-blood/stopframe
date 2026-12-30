---
title: JSON report schema
description: Read status-specific fields, layout matches, stack frames, source locations and decoded value objects.
---

`stopframe run --json` writes one object on a successful inspection. Read `status` before looking for stack frames. A CLI failure with exit code 2 produces no report.

## Common fields

| Field | Type and meaning |
| --- | --- |
| `program` | String, resolved absolute executable path |
| `args` | Array of program argument strings, excluding the executable |
| `status` | String, one of the outcomes below |
| `layout.version` | Version string or `null` if no layout matched |
| `layout.match` | `fingerprint` for matching runtime hashes, `unknown` for a mismatch, `absent` for no matching symbol patterns, `forced` for a CLI override |
| `heap_check` | `guard` by default, `freelist` with `--no-guard` |
| `warnings` | Array of strings. Check for missing symbols, unverified heap values, other threads and incomplete backtraces. |

[MCP](../mcp/) adds `output`, the captured output tail.

## Outcomes

| `status` | Additional fields | Meaning |
| --- | --- | --- |
| `trap` | `trap` object | Runtime trap breakpoint |
| `breakpoint` | `breakpoint` string | Requested `file:line`, which can differ from the actual stop |
| `signal` | `signal` string | GDB reported a stop signal, for example `SIGSEGV` |
| `timeout` | `timeout` number | Configured seconds when the timer interrupted the process with `SIGINT` |
| `stopped` | None specific | Fallback for an unclassified stop |
| `exited` | `exit_code` integer | Program ended with a known code |
| `killed` | None specific | Process ended without an exit code available to the driver |

`exited` and `killed` omit `location` and `frames`. The other outcomes include both keys.

## Trap

`trap.symbol` names the entry point. `trap.kind` normally removes the `__blood_trap_` prefix. The special symbol `__blood_trap_bounds` maps to `bounds_check` and supplies unsigned `index` and `len` on the two supported architectures when the layout is known or forced. The separate `__blood_trap_bounds_check` symbol does not trigger register extraction.

Selected object from [bounds.blood](https://github.com/dass-blood/stopframe/blob/main/tests/fixtures/bounds.blood)

```json
{"kind":"bounds_check","symbol":"__blood_trap_bounds","index":7,"len":3}
```

See [the layout table](https://github.com/dass-blood/stopframe/blob/main/stopframe/layouts.py) for the known trap suffixes. Other `__blood_trap_` functions in the binary are caught too.

## Location

`location` is `null` when the driver finds no frame with a source file outside `std.`. Otherwise it describes the innermost such frame. `source` is the trimmed line or `null` if absent or empty.

Location from the [overflow example](../../quickstart/)

```json
{"frame":1,"function":"overflow.add_small","file":"overflow.blood","line":6,"source":"let sum = a + b"}
```

## Frames and locals

`frames` lists the stopping thread, newest first, up to 64 frames. `location.frame` indexes this array.

| Frame field | Type |
| --- | --- |
| `index` | Zero-based integer |
| `function` | Name string or `null` |
| `file`, `line` | File string and line integer, both nullable |
| `pc` | Hexadecimal program counter string |
| `std` | Boolean, true for function names beginning with `std.` |
| `locals` | Array on frames with a source file outside `std.`. It can be empty. |

Arguments come first, then locals, in declaration order within each group. Each entry has a `name`, `kind` (`arg` or `local`), `type`, declaration `line` and `value`. A name declared again, in the same scope or an inner one, hides the earlier entry, which gets `shadowed: true`. The driver skips compiler temporaries beginning with `__`.

One argument from frame 1

```json
{"name":"a","kind":"arg","type":"u8","line":4,"value":200}
```

## Value shapes

Integers, finite floats, booleans and text use JSON primitives. Fieldless enums use names. Sequences and tuples use arrays. Structs use objects. Preserve large `u64` integers when parsing. A double can lose precision.

| Condition | Shape |
| --- | --- |
| Refused value | `{"unsupported":"optimized out","type":"u8"}`, with the actual reason and type |
| Shortened sequence | `items` array, full `len` in elements, `truncated: true` |
| Shortened text | `text` string, full `len` in bytes, `truncated: true` |
| Empty or moved | `items: []` or `text: ""`, `len: 0`, `maybe_moved: true` |
| Nonfinite float | `{"float":"nan"}`, `{"float":"inf"}` or `{"float":"-inf"}` |

[Look up support by Blood type →](../types/)
