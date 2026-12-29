---
title: Five-minute quick start
description: Build the overflow fixture, compare two calls to add_small and recover a report after stripping symbols.
---

Find the two numbers that overflow a `u8`. Then stop at the earlier call to see why it succeeded.

Use [the installation checks](../installation/#check-prerequisites) first. You need Linux x86_64 or arm64, Python 3.10+, GDB with Python, Blood 0.0.25, Clang 16+, lld and Git. The recovery exercise uses GNU `strip` from binutils.

## Build the fixture

Start in an empty directory. If you already have the checkout, start at its root and skip the first two commands.

```sh
git clone https://github.com/dass-blood/stopframe
cd stopframe
export PATH="$PWD/bin:$PATH"
cd tests/fixtures
blood build overflow.main --dev --symbols -o overflow
```

Stay in `tests/fixtures`. Blood reads [overflow.blood](https://github.com/dass-blood/stopframe/blob/main/tests/fixtures/overflow.blood) in the fixture package and writes the executable `./overflow`. Keep the source in place so GDB can show line 6.

## Capture the trap

```sh
stopframe run ./overflow
```

Report on stdout, omitting the final entry frame. Addresses can change.

```text
trap: integer_overflow
  at overflow.blood:6 in overflow.add_small
     let sum = a + b
#0 __blood_trap_integer_overflow  0x55555555ad30
#1 overflow.add_small  overflow.blood:6
     a: u8 = 200
     b: u8 = 100
     label: str = "adding"
#2 overflow.total  overflow.blood:14
     start: u8 = 100
     step: u8 = 100
     once: u8 = 200
#3 overflow.main  overflow.blood:18
```

Frame 0 is the trap handler. In frame 1, `200 + 100` exceeds 255, so `sum` never receives a value. Frame 2 shows where 200 came from. The first call on line 13 returned it as `once`.

## Inspect the successful call

Start a fresh run and break just after the addition. GDB stops **before** line 7 executes.

```sh
stopframe run ./overflow --break overflow.blood:7
```

First frame and headline

```text
breakpoint: overflow.blood:7
  at overflow.blood:7 in overflow.add_small
     if label.len() == 0 { return 0 }
#0 overflow.add_small  overflow.blood:7
     a: u8 = 100
     b: u8 = 100
     label: str = "adding"
     sum: u8 = 200
```

The breakpoint wins because the first call reaches it before the second call traps. Each report ends that run.

## Save the report

```sh
stopframe run ./overflow --json > overflow.json
python3 -c 'import json; r=json.load(open("overflow.json")); print(r["status"], r["location"]["line"])'
```

Expected output from Python

```text
trap 6
```

The report goes to stdout. Program output goes to stderr. stopframe returns 0 for both the trap and the breakpoint because each produced a report.

## Recover missing symbols

Strip a separate copy. Leave the original intact.

```sh
strip -o overflow.stripped overflow
stopframe run ./overflow.stripped
```

Report on stdout, excluding the program's trap output on stderr

```text
exited with code 101
warning: no Blood runtime symbols: stripped, or not a Blood program
warning: no Blood trap symbols found: traps will not be caught
```

The program returned 101. stopframe still returned 0. Without trap symbols, GDB missed the stop. Rebuild from source and retry.

```sh
blood build overflow.main --dev --symbols -o overflow
stopframe run ./overflow
```

Look for `trap: integer_overflow` and the two operands again. For a different symptom, see [troubleshooting](../guides/troubleshooting/).

## Clean up

Keep `overflow` if you're going to [filter the report with jq](../guides/scripting/). Otherwise remove the example files and return to the repository root.

```sh
rm -f overflow overflow.json overflow.stripped
cd ../..
```
