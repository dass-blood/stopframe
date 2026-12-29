---
title: Known limits
description: Diagnose missing variables, stale owners, shifted breakpoints and partial backtraces.
---

A report is a snapshot of the first stop. It cannot reconstruct earlier values or continue the process. Use [interactive GDB](../../guides/gdb/) if you need to step.

## What can be missing?

| Symptom | Cause and next step |
| --- | --- |
| No row for a variable | Blood can omit unused arguments and some local views or slices. Check a caller or an earlier use. |
| `optimized out` | Release optimisation can remove available storage. Rebuild with `--dev --symbols`. |
| Line differs from the request | GDB moves breakpoints to executable instructions. Compare `breakpoint` with `location`. |
| `location.source` is null | The file or line may be unavailable. Restore the source at the recorded path. |
| Missing threads or older frames | Only the stopping thread appears. The driver cuts the trace at 64 frames and warns if unwinding fails. |
| Opaque enum or box | DWARF gives a size alone. Check the [type table](../../reference/types/). |
| Absent trap | Stripping can remove trap symbols. [Rebuild the fixture](../../quickstart/#recover-missing-symbols). |

## What can be misleading?

A readable page can belong to a newer allocation at the same address. An inline string or number can keep old bits after a move. An all-zero owner can mean either an empty value or a move. Break before the last use when ownership matters.

Guard allocation uses more time and memory. Disabling it permits unverified values. Look at `heap_check` and `warnings` before using a report as evidence.

On arm64 Linux, Blood 0.0.25 can crash or hang during compilation. [Retry with a fresh cache](../../guides/troubleshooting/). The debug session starts only after the compiler produces a binary.
