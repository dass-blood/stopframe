---
title: MCP tool reference
description: Input contracts and output envelopes for inspect_trap and inspect_breakpoint over stdio.
---

`stopframe mcp` accepts newline-delimited JSON-RPC on stdin and flushes each response to stdout. Each inspection runs a local binary with the server's permissions. Restrict who can call the tools.

## Protocol

| Method | Contract |
| --- | --- |
| `initialize` | Echoes a supported `params.protocolVersion`. Supports `2025-06-18`, `2025-03-26` and `2024-11-05`. Falls back to the first. Advertises `capabilities.tools` and returns `serverInfo.name` and `serverInfo.version`. |
| `ping` | Empty result object |
| `tools/list` | Returns `result.tools` with each `name`, `description` and `inputSchema` |
| `tools/call` | Supply `params.name` and an `arguments` object in `params` |

Input is UTF-8 in every locale. Blank lines are skipped. An array of requests gets an array of replies, as the 2025-03-26 protocol requires. A line can hold 1 MiB and an array 50 requests. Notifications without `id` receive no reply. EOF or a closed stdout ends the server. See the [connection example](../../guides/mcp/).

## inspect_trap

Start a program and capture its first stop or exit. The result can describe a signal or timeout even when you expected a trap.

| Argument | Type | Required | Default |
| --- | --- | --- | --- |
| `binary` | String path to an executable | Yes | None |
| `args` | Array of strings | No | Empty array |
| `timeout` | Number greater than zero, in seconds | No | 30 |

Example `params` from the fixture directory

```json
{"name":"inspect_trap","arguments":{"binary":"./overflow","timeout":10}}
```

## inspect_breakpoint

Accepts the same three arguments and requires `location`, a single `file:line` string. A trap can win before that line is reached. The CLI's repeatable breakpoint option has no array equivalent here.

```json
{"name":"inspect_breakpoint","arguments":{"binary":"./overflow","location":"overflow.blood:7"}}
```

Both tools reject unknown arguments. Neither exposes allocator, layout or output-size flags.

## Result

`result.isError` is `false` for a report. `result.content` contains one item with `type: "text"`. Parse its `text` as the [JSON report](../json/). The additional `output` string holds the last 4096 bytes of combined captured output, decoded as UTF-8 with replacement. Program stdin comes from the null device.

If the CLI cannot inspect the binary, `isError` is `true` and the text holds a plain error message. A missing file, or a string location that fails `file:line` validation, takes this path.

## Protocol errors

| `error.code` | Cause |
| --- | --- |
| `-32700` | Invalid JSON |
| `-32600` | Request is not an object or lacks a string method, or the batch is empty, or a size limit was passed |
| `-32601` | Unknown method |
| `-32602` | `params` is not an object, invalid parameters, unknown tool, missing or extra argument, or bad value type or range |
| `-32603` | Unexpected failure in the server. The traceback is on its stderr and the session continues. |

For example, calling `inspect_breakpoint` with only `binary` gives `-32602` and `missing argument: location`. Supply a location and retry. Compare the [server implementation](https://github.com/dass-blood/stopframe/blob/main/stopframe/mcp.py) and [protocol tests](https://github.com/dass-blood/stopframe/blob/main/tests/test_front_ends.py).
