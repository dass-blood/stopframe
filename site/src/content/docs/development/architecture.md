---
title: Architecture
description: Trace one request from the CLI through GDB, memory checks and decoding to the report.
---

The command line and MCP server share one inspection path. GDB loads a Python driver in a separate process. Interactive printers reuse the decoder without starting another debugger.

## Trace a request

1. [cli.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/cli.py) checks the executable and breakpoints, resolves GDB, identifies the layout and creates a temporary directory. It writes the request there, including the path to `report.json`, and gives GDB its location as `STOPFRAME_REQUEST`.
2. [driver.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/driver.py) reads the request and sets internal breakpoints at the first instruction of each trap symbol, from the layout table or found in the binary. Arguments still occupy registers there. It installs user breakpoints and starts the program.
3. At a stop, the driver walks the stack and collects arguments and locals. [decode.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/decode.py) converts `gdb.Value` objects into Python data. The driver records the first source frame outside `std.` as `location`.
4. The driver writes the report and kills a still-running program. The CLI reads the file, removes the temporary directory and prints text or JSON. Redirect stdout if you need a lasting copy.

## Share the decoder

[layouts.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/layouts.py) holds version fingerprints, trap names and byte layouts. [memory.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/memory.py) checks ranges, guard pages and free lists. Both work without importing GDB, so the tests can feed them bytes directly.

[gdb_init.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/gdb_init.py) registers [printers.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/printers.py). The lookup function limits the printers to object files with Blood runtime symbols. GDB requests children of a sequence as it needs them.

[mcp.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/mcp.py) validates tool arguments and calls `cli.inspect`. It reads program output through a pipe, so it cannot become a protocol response, and keeps the last 4096 bytes in memory.

[Add a runtime fingerprint →](../fingerprints/)
