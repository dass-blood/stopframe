---
title: Connect an MCP client
sidebar:
  label: MCP integration
description: Start the stdio server, discover both tools and inspect a trap or breakpoint with JSON-RPC.
---

Configure a local stdio client to launch `stopframe` with one argument, `mcp`. The tools execute binaries with your permissions. Limit access to trusted clients and programs. There is no sandbox.

## Check the connection

Use the [installed launcher](../../installation/) and `jq` in a shell. Each JSON-RPC message must fit on one line. The server exits when stdin closes.

```sh
stopframe mcp <<'END' | jq -r '.result.tools[]?.name'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26"}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
END
```

Expected tool names

```text
inspect_trap
inspect_breakpoint
```

## Inspect two stops

Build the [overflow example](../../quickstart/) first. Run in `tests/fixtures`. The following direct calls exercise the server in a fresh process. For a client running elsewhere, give it an absolute binary path.

```sh
stopframe mcp <<'END' | jq -r '.result.content[0].text | fromjson | [.status, .location.line] | @csv'
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"inspect_trap","arguments":{"binary":"./overflow"}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"inspect_breakpoint","arguments":{"binary":"./overflow","location":"overflow.blood:7"}}}
END
```

Expected rows

```text
"trap",6
"breakpoint",7
```

Each call starts a new process. The default timeout is 30 seconds. The program cannot read the protocol stream. Its output tail appears inside the report.

## Handle failures

In a client, check the top-level `error` first, then `result.isError`. Parse `result.content[0].text` as a JSON report only on success. A trap is a successful inspection.

[Look up tool inputs, responses and errors →](../../reference/mcp/)
