---
title: Filter a JSON report with jq
sidebar:
  label: Scripting with JSON and jq
description: Keep program output separate, query the stopping frame and fail a script when the expected trap changes.
---

Check the debugger's exit code first, then test what the program did using `status`.

## Capture both streams

Install `jq` and build `./overflow` in `tests/fixtures` using the [quick start](../../quickstart/). Stay there for this guide.

```sh
stopframe run ./overflow --json > report.json 2> program.log
jq -r '.status, .trap.kind, .location.source' report.json
```

Expected output from jq

```text
trap
integer_overflow
let sum = a + b
```

`program.log` receives the program's stdout and stderr plus debugger diagnostics. Check it first if stopframe exits with 2. Keep the report private until you've reviewed arguments and locals for secrets.

## Select the source frame

Use `location.frame` to skip runtime frames. A normal exit has no frames. A stop without source can have a null location.

```sh
jq -r 'select(.location != null) | .frames[.location.frame].locals[]
  | [.name, .type, (.value | tojson)] | join(" ")' report.json
```

Expected rows

```text
a u8 200
b u8 100
label str "adding"
```

Structured values stay visible, including `unsupported` and `maybe_moved`. Use an integer-preserving parser such as Python's `json` for arithmetic on large `u64` values.

## Assert a trap in CI

Run this script with the same toolchain and fixture. A missing executable fails at the first command. A different outcome fails the jq assertion.

```sh
set -e
stopframe run ./overflow --timeout 10 --json > report.json 2> program.log
jq -e '.status == "trap" and .trap.kind == "integer_overflow"
  and .location.line == 6 and (.warnings | length == 0)' report.json
```

For the unmodified fixture, jq prints `true` and returns 0. A timeout can still produce a successful stopframe report, so checking the condition matters.

Remove the files with `rm -f report.json program.log`. See the [JSON schema](../../reference/json/) for other outcomes or [send the same inspection over MCP](../mcp/).
