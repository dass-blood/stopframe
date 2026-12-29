---
title: How Blood values are decoded
sidebar:
  label: Decoding Blood values
description: Follow a local from DWARF and runtime bytes to a printed value or an unsupported result.
---

stopframe uses DWARF to find a variable and the Blood runtime layout to interpret its bytes. You can have a valid address and still lack enough information to read the value.

## Follow one string

In [overflow.blood](https://github.com/dass-blood/stopframe/blob/main/tests/fixtures/overflow.blood#L5), `label` holds `"adding"`. At the trap, the driver selects the first source frame outside `std.` and walks its lexical blocks. GDB supplies the name, declaration line and type, but no fields for `str`.

The compiler's DWARF producer string carries no version. stopframe scans the executable for runtime fingerprints and looks up a [layout](../../development/fingerprints/). For Blood 0.0.25 it reads a 24-byte string and interprets the last eight bytes as an unsigned capacity word.

| Encoding | What the decoder reads |
| --- | --- |
| Static or empty | Capacity zero. Read the indicated range when nonempty. |
| Heap | Positive capacity below 2⁶³. Check length against capacity, then check the allocation. |
| Inline | Top byte from `0x80` through `0x9f`. Its low five bits encode the length. At most 23 bytes fit inside the value. |
| Borrowed | Capacity `0xb000000000000000`. Check the referenced range for readability. |

A short length alone cannot tell you where a string lives. Once the bytes pass the checks, the decoder reads UTF-8. In the example the text report prints `label: str = "adding"`. A read limit that splits a character drops the incomplete tail. Invalid UTF-8 otherwise yields an unsupported value.

## Follow a collection

A `Vec<T>` wraps a buffer with `ptr`, `len` and `cap`. The decoder checks their offsets, capacity and backing memory before reading elements. A slice carries a pointer and a length. It borrows the range. A `view str` uses the borrowed byte range as text.

Fixed arrays have bounds in DWARF. Structs expose named fields and tuples expose ordered fields. The decoder visits them recursively. For a fieldless enum it looks up the numeric tag and returns the variant name.

## Understand a refusal

An enum with payloads can have a size but no field or variant layout in DWARF. Reading the bytes as a particular variant would be a guess. For `maybe` in [values.blood](https://github.com/dass-blood/stopframe/blob/main/tests/fixtures/values.blood#L28), the JSON value is the following object.

```json
{"unsupported":"opaque in DWARF (16 bytes, no fields)","type":"Option_u64"}
```

Other fields in the same frame can still decode. See the [supported types table](../../reference/types/) for the difference between missing metadata and unsupported containers.

[Check whether an owner is still live →](../guard/)
