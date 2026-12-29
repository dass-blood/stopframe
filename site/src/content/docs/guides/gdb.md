---
title: Inspect values in GDB and VS Code
sidebar:
  label: GDB and VS Code
description: Load stopframe pretty-printers for a single session, step through a drop and configure cppdbg.
---

Load the printers into GDB to inspect a value, step one line and inspect it again.

## Start a single session

Use the [Linux toolchain](../../installation/) and the source checkout. In `tests/fixtures`, create a local command file for GDB.

```sh
blood build values.main --dev --symbols -o values
stopframe gdb-init > values.gdb
gdb -nx -q -x values.gdb ./values
```

`-nx` skips the usual init files. The file you passed with `-x` sources the printers and sets `BLOOD_RT_GUARD=1` for new programs.

Enter these commands at the GDB prompt.

```text
break values.blood:30
run
info locals
```

Selected output

```text
maybe = <unsupported: Option_u64 is opaque in DWARF>
nums = Vec_u64 len=3 = {10, 20, 30}
long = "seed-this string is long enough to live on the heap"
```

The vector and the string are readable. The compiler supplied no fields for the option. Use `set print elements 4` in GDB to limit large sequences. The printers also use this setting as the byte limit for text.

## Step past the last use

```text
print nums
next
print nums
```

Output from the two prints, with the intervening source line omitted

```text
$1 = Vec_u64 len=3 = {10, 20, 30}
$2 = <unsupported: dropped: its memory has been freed>
```

The printers discard their cached memory map on stop, continue, memory change and exit. See [guard allocation](../../concepts/guard/) for limits on detecting stale values. Quit GDB, then run `rm -f values.gdb values` in the shell.

## Load on startup

Inspect `stopframe gdb-init` in a shell. To apply both lines to future sessions, append them once with `stopframe gdb-init >> ~/.gdbinit`. The environment setting applies to every program started through those sessions. Only Blood reads the variable. Remove both lines to undo the change, or refresh the source path if you relocate the install.

## Try VS Code with cppdbg

This setup is **untested**. It assumes the C/C++ extension, a Linux GDB launch configuration and a compiled program. CodeLLDB uses LLDB, which stopframe does not support.

Run `stopframe gdb-init`. In your existing `launch.json` configuration, use `cppdbg` in GDB mode. Merge in the following fields, replacing the first command's path with the absolute path from your output. Keep any setup commands you already need.

```json
{
  "type": "cppdbg",
  "MIMode": "gdb",
  "setupCommands": [
    {"text": "source /absolute/path/to/stopframe/gdb_init.py"},
    {"text": "set environment BLOOD_RT_GUARD=1"},
    {"text": "-enable-pretty-printing"}
  ]
}
```

Break on line 30 of `values.blood` and expand `nums` in Variables. If you see the raw fields, compare with the single-session check above.

[Diagnose missing or stale locals →](../troubleshooting/)
