---
title: Tested versions
description: Check the Blood layout, GDB versions and Python requirements before upgrading.
---

The supported layout is Blood 0.0.25. These versions reflect the [project test record](https://github.com/dass-blood/stopframe/blob/main/README.md) and [passing CI jobs](https://github.com/dass-blood/stopframe/actions/runs/52442835519) reviewed on 29 December 2026.

| Component | Evidence | What to use |
| --- | --- | --- |
| Blood | 0.0.25 in both Linux debugger jobs | [0.0.25 release](https://github.com/anomalyco/blood/releases/tag/v0.0.25) |
| GDB | 15.1, 17.1 and 18.1 reported tested | A build with embedded Python. Older versions remain unverified. |
| Python | 3.10 in the package job, 3.13 in the platform jobs | 3.10+ per [package metadata](https://github.com/dass-blood/stopframe/blob/main/pyproject.toml) |
| Link tools | [Build prerequisites](https://github.com/dass-blood/stopframe/blob/main/CONTRIBUTING.md) | Clang 16+ and lld |

The GDB jobs use the system Python. Your shell and debugger can select different interpreters. Run the [two Python checks](../../installation/#check-prerequisites) if the launcher works but the driver fails.

## Before upgrading Blood

Build the overflow example with debug symbols. Check `layout.match` and the operands, then compare the nested values and stale owner cases in the [full suite](../../development/tests/). A changed runtime can invalidate tag meanings and field offsets. Even unchanged runtime fingerprints cannot prove that every layout stayed compatible.

If the runtime is unknown, prefer the tested compiler until you have [verified a new layout](../../development/fingerprints/).
