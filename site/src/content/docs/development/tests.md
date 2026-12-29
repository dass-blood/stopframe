---
title: Run the tests
description: Run the Python-only checks, exercise every debugger fixture or verify a distribution.
---

Run discovery from the repository root. Plain `python3 -m unittest` can find zero tests in this checkout.

## Run available checks

```sh
python3 -m unittest discover -s tests -v
```

Without GDB or Blood, or outside Linux, expect skips. [Layout tests](https://github.com/dass-blood/stopframe/blob/main/tests/test_layouts.py), CLI checks and the MCP protocol tests still run. Inspect the final count and the list of skipped cases.

## Require all debugger tests

On Linux with [all prerequisites](../../installation/) and binutils, put Blood 0.0.25 and GDB on `PATH`. Alternatively set `BLOOD` to the absolute compiler path.

```sh
STOPFRAME_FULL=1 python3 -m unittest discover -s tests -v
```

This forces debugger tests to run even if a tool is missing. Require a passing run without skips for changes to the driver, decoder, memory checks or printers. The [fixture helper](https://github.com/dass-blood/stopframe/blob/main/tests/support.py) uses temporary build directories. It retries compiler crashes and hangs with a fresh store and cache, up to four attempts. A compile error ends the build.

To isolate a moved owner, run the following.

```sh
python3 -m unittest discover -s tests -k test_moved_values
```

Breakpoints in tests use unique source text. Preserve those matches when editing a fixture.

## Build the package

In an active virtual environment with pip, install the packaging tools. Start with a clean `dist` directory.

```sh
python3 -m pip install build twine
python3 -m build
python3 -m twine check --strict dist/*
```

Expect a wheel and source distribution in `dist/`. To check a Linux x86_64 release archive separately, run the following on that target.

```sh
python3 tools/archive.py build linux-x86_64
python3 tools/archive.py check dist/stopframe-*-linux-x86_64.tar.gz
```

[Review the contribution checklist →](../contributing/)
