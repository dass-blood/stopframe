---
title: Guard allocator and stale values
description: Learn when a pointer still in scope has been freed and what maybe_moved can tell you.
---

An owner can die before its name leaves scope. Blood drops it after its last use. GDB can still find the old pointer in the same block.

## Watch a vector disappear

With the [toolchain installed](../../installation/), run from `tests/fixtures`.

```sh
blood build values.main --dev --symbols -o values
stopframe run ./values --break values.blood:30
stopframe run ./values --break values.blood:31
```

Compare the `nums` lines in the two reports, in order.

```text
     nums: Vec_u64 = [10, 20, 30]
     nums: Vec_u64 = <unsupported: dropped: its memory has been freed>
```

Line 30 calls `sum(nums)`. By line 31 the runtime has dropped the buffer. Move the breakpoint back to the last use to read the original data.

## How the check works

By default, `run` sets `BLOOD_RT_GUARD=1` in the process it starts. The runtime places an inaccessible page after each allocation. When it frees an allocation it makes the block inaccessible too.

For a native connection, stopframe reads `/proc/PID/maps`. It checks that an owned block is readable and writable and ends within 128 bytes of the adjoining guard page. It rejects freed or unmapped memory. If it cannot establish that an owned block is live, guarded inspection refuses the value. Borrowed ranges get a readability check.

Guard pages cost time and at least a page per block. Addresses can eventually be reused. A stale pointer can then point into a new live allocation.

## When to use --no-guard

If the allocator changes the behaviour you need to observe, run `stopframe run ./values --break values.blood:30 --no-guard`. This removes `BLOOD_RT_GUARD` from the program's environment, including a value you exported in your shell.

With the normal allocator, stopframe recognises freed blocks still on the free list. Other unverified blocks may be shown. Check `warnings` for the count. Interactive printers also allow unverified blocks, without that report warning. Attaching GDB cannot change how the process allocated earlier blocks.

## Read maybe_moved

A zero pointer, length and capacity can describe an empty vector or storage left after a move.

```json
{"items":[],"len":0,"maybe_moved":true}
```

The flag records ambiguity. A moved number or inline string can even retain its earlier value. Inspect it before the move to establish what the program used. Remove the example with `rm -f values` or [step through it in GDB](../../guides/gdb/).
