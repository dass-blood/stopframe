---
title: Platform support
description: Separate full Linux debugging from the launcher and archive checks on macOS and Windows.
---

Use Linux x86_64 or arm64 for full debugging. Both run the Blood fixtures under GDB in [CI](https://github.com/dass-blood/stopframe/actions/runs/52442835519). Evidence reviewed 29 December 2026.

## Test matrix

| Platform | Architectures | What passed | Debugging status |
| --- | --- | --- | --- |
| Linux | x86_64, arm64 | Platform checks and live GDB runs with Blood | Tested |
| macOS | x86_64, arm64 | Python tests without a debugger and archive checks | Untested, no Linux guard check |
| Windows | x86_64, arm64 | Python tests without a debugger and archive checks | Untested, no Linux guard check |

All six [platform jobs](https://github.com/dass-blood/stopframe/blob/main/.github/workflows/ci.yml) check the command line, layout logic and MCP protocol. They unpack the archive and check the version, printer path and tool list. Windows archives include `bin/stopframe.cmd`. Passing these checks says nothing about launching a Blood program under GDB on those hosts.

## Why Linux matters

Local heap checks read `/proc/PID/maps` on a native GDB connection. macOS and Windows lack that Linux interface. A remote connection also skips the map. Guarded inspection can then refuse owned values that it cannot verify. `--no-guard` weakens the check. It does not establish support for another platform.

## Other architectures

The layouts assume 64-bit little-endian data. On x86_64 the bounds handler gets the index and length from `rsi` and `rdx`. On arm64 it uses `x1` and `x2`. An unlisted architecture has no register mapping, so the driver omits those two fields even if it catches the trap. No other architecture has a verified debugging path here.

[Check tested versions →](../versions/)
