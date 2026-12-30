---
title: Add a Blood version
sidebar:
  label: Runtime fingerprints
description: Extract the runtime symbol hashes and validate a layout for a new compiler version.
---

Use a known fixture to compare runtime symbols, then test the byte encodings. Matching hashes alone cannot establish compatibility.

## Extract the fingerprints

Start at the repository root with the new compiler on `PATH`, the [build prerequisites](../../installation/) and `nm` from binutils. Work in a subshell to keep the repository root as your working directory.

```sh
(
  cd tests/fixtures
  blood build overflow.main --dev --symbols -o overflow
  nm overflow | grep -E 'str_free_val|buf_free_bytes'
  nm overflow | grep __blood_trap_
  rm -f overflow
)
```

Read the 32 hex digits after the final `$` in each runtime symbol. The reference values in [layouts.py](https://github.com/dass-blood/stopframe/blob/main/stopframe/layouts.py) for 0.0.25 are below.

| Name | Fingerprint |
| --- | --- |
| `str_free_val` | `a33ad74bf3df0b1d99e95b1e8d6d1070` |
| `buf_free_bytes` | `651ef464213c4dc5f4181db992a69024` |

The matcher checks every fingerprint it finds. One that disagrees makes the runtime unknown. A binary containing just one of these symbols can match. Check both when reviewing a compiler change.

## Validate a row

1. If both hashes match an existing row, verify the fixtures with that row. Otherwise copy the newest entry in `LAYOUTS` under the new version key. Replace both hashes and update `traps` using the symbol suffixes.
2. Run the [full tests](../tests/). Review assertions that name 0.0.25 directly. For any other difference, build a small program with known values and inspect its bytes.
3. Represent changed encodings with row data where possible. Add cases to [test_layouts.py](https://github.com/dass-blood/stopframe/blob/main/tests/test_layouts.py). Leave older rows intact.
4. Move `DEFAULT` only after the full suite passes. Update the version and both architecture checksums in [ci.yml](https://github.com/dass-blood/stopframe/blob/main/.github/workflows/ci.yml), then update the README and compatibility notes.

[Prepare a focused pull request →](../contributing/)
