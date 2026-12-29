---
title: Why use stopframe?
sidebar:
  label: Overview
description: See what the Blood runtime, GDB and stopframe each tell you about the same overflow.
---

A Blood trap tells you which operation failed. stopframe shows you the values that reached it.

## Read the evidence

Consider [overflow.blood](https://github.com/dass-blood/stopframe/blob/main/tests/fixtures/overflow.blood). The same addition runs twice. The first call succeeds and the second traps. The runtime identifies the line in its first message.

```text
blood trap: integer_overflow in fixtures:overflow.add_small at overflow.blood:6
```

At the trap, frame 1 in GDB 18.1 has both arguments. Its output from `info args` and `info locals` also shows a limit of the debug information.

```text
a = 200 '\310'
b = 100 'd'
label = {<No data fields>}
```

Blood describes `str` as a block of bytes in DWARF. GDB needs help interpreting it. stopframe recognises the runtime, reads the bytes and prints this part of the report.

```text
#1 overflow.add_small  overflow.blood:6
     a: u8 = 200
     b: u8 = 100
     label: str = "adding"
#2 overflow.total  overflow.blood:14
     start: u8 = 100
     step: u8 = 100
     once: u8 = 200
```

The caller already added 100 to 100. Passing `once` into the second call makes the result 300, beyond the `u8` maximum of 255.

## Choose a way to inspect

| Task | Start here |
| --- | --- |
| Capture the first stop and end the run | [Five-minute quick start](../quickstart/) |
| Step through a live process | [Interactive GDB](../guides/gdb/) |
| Filter reports or test a condition | [JSON and jq](../guides/scripting/) |
| Inspect a program from a client | [MCP over stdio](../guides/mcp/) |

Each run executes the program with your permissions. It can write files or contact services before it stops. Only run binaries you trust.

[Check your tools and install stopframe →](../installation/)
