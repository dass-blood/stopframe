# Contributing

Bug reports, layouts for new Blood versions and small fixes are all welcome. For anything bigger, open an issue first so we can agree on the shape of it.

## Setup

There is nothing to install. Clone the repo and run `bin/stopframe`. You need Python 3.10 or later, and for the full tests, `gdb` with Python support and `blood` 0.0.25 on Linux. Blood itself needs Clang 16 or later and lld to link programs. A few tests also use `strip` and `objcopy` from binutils.

## Tests

```
python3 -m unittest discover -s tests -v
```

What runs depends on what you have:

- **Without GDB or Blood**, or on macOS and Windows, you get the byte-level tests in `test_layouts.py`, the driver and decoder rules in `test_driver.py`, the MCP protocol and the command line. This takes a couple of seconds. Everything else is reported as skipped.
- **On Linux with both on `PATH`**, the programs in `tests/fixtures` are compiled and debugged for real. This takes under a minute. If `blood` is somewhere else, set `BLOOD=/path/to/blood`.

Set `STOPFRAME_FULL=1` to run everything whether or not the tools are found. CI does this so that a broken GDB install fails instead of skipping. Run the full set before sending changes to `driver.py`, `decode.py`, `printers.py` or `memory.py`, because the quick tests barely touch them.

To run one test:

```
python3 -m unittest discover -s tests -k test_moved_values
```

On arm64 Linux you may see `blood build ... exited -11`. That is the compiler crashing, and the tests build the fixture again. A compile error is not retried.

Tests find breakpoints by searching for source text (`line("values", "let t = sum(nums)")`), so you can add lines to a fixture, but the text a test looks for has to stay unique in the file.

## Where things are

| File | |
|---|---|
| `layouts.py` | Byte layouts and trap names per Blood version. Does not import `gdb`. |
| `memory.py` | Decides whether a heap block is still live. Does not import `gdb`. |
| `decode.py` | Turns `gdb.Value` into plain data. |
| `driver.py` | Runs inside GDB for `stopframe run` and writes the report. |
| `printers.py`, `gdb_init.py` | The pretty-printers for interactive GDB. |
| `cli.py`, `mcp.py` | The front ends. |

`driver.py` and everything it imports run on the Python inside GDB, which may not be the one in your shell.

## Adding a Blood version

Every version needs a row in `LAYOUTS` in `stopframe/layouts.py`.

1. Build a fixture with the new compiler and read the two runtime hashes:

   ```
   cd tests/fixtures
   blood build overflow.main --dev --symbols -o /tmp/overflow
   nm /tmp/overflow | grep -E 'str_free_val|buf_free_bytes'
   ```

   The 32 hex digits after the last `$` are the fingerprints. If both match an existing row, that version is already recognised.

2. Copy the latest row, change the key and the fingerprints, and update `traps` from `nm /tmp/overflow | grep __blood_trap_`.

3. Run the full tests with the new compiler. A few of them name 0.0.25 directly and will need the new version. Any other failure most likely means the layout moved.

4. If it did, work out the new encoding from a program with known values and change the row. Prefer a new key in the row over a version check in the decoder. Add byte-level cases to `test_layouts.py`.

5. Leave the old rows alone, and move `DEFAULT` only once the full tests pass.

6. Update the version and the two checksums in `.github/workflows/ci.yml`, and the versions in the README.

Matching hashes do not prove that everything else stayed the same, so please do run the tests even if step 1 finds a match.

## Adding an architecture

Decoding does not depend on the CPU, except that it assumes 64-bit little-endian. The one CPU-specific part is `BOUNDS_REGISTERS` in `driver.py`, which says where the index and length of a bounds trap are. Without an entry the trap is still reported, just without those two numbers.

## Style

- Show the right value or say why not. A wrong value is worse than `unsupported`, so when a check is not conclusive, refuse.
- No runtime dependencies.
- `ruff check .` must pass. The settings are in `pyproject.toml`. There is no formatter, so match the code around you.
- Comments are for things the code cannot say, mostly facts about Blood's runtime and GDB's quirks.

## Pull requests

- [ ] One change per pull request.
- [ ] `ruff check .` passes.
- [ ] The full tests pass, or you say which part you could not run.
- [ ] A fix comes with a test that failed before it.
- [ ] The README still tells the truth, especially the "What gets decoded" table and the limits.

## Releasing

1. Change `__version__` in `stopframe/__init__.py` and commit it.
2. Tag that commit `v<version>` and push the tag.

The release workflow runs CI, checks that the tag matches, and publishes the wheel, the sdist, an archive per platform and `SHA256SUMS.txt`. Versions like `0.2.0rc1` are marked as prereleases. To rehearse it, run the workflow by hand on `main`: it does everything except publish.
