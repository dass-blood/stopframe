---
title: Supported types and DWARF
description: Look up Blood type support, JSON representation and the reasons some values cannot be decoded.
---

For Blood 0.0.25, the decoder combines DWARF fields with the runtime layout. Even a supported type can be unavailable after a move, drop or optimisation.

## Decoding table

| Blood value | JSON when readable | Constraint |
| --- | --- | --- |
| `u8`, `u16`, `u32`, `u64` and signed `i` equivalents | Integer | Keep all 64 bits in the reader |
| `f16`, `f32`, `f64` | Number or [float object](../json/#value-shapes) | Nonfinite values need a wrapper |
| `bool` | Boolean | Byte must be 0 or 1 |
| `str` | String | Inline, static, heap or borrowed. Requires a recognised layout and UTF-8. |
| `view str` | String | Borrowed byte range |
| `Vec<T>` and `buf` | Array | Check layout, field offsets, length, capacity and backing memory |
| `[T]` | Array | Slice pointer and length must be available |
| `[T; N]` | Array | DWARF gives the fixed bounds |
| Sequence of zero-size elements, such as `Vec<()>` | Unsupported unless empty | GDB cannot step through elements without a size |
| Struct | Object keyed by field | A field can itself be unsupported |
| Tuple | Array in field order | DWARF must expose the fields |
| Fieldless enum | Variant name | The tag must match a named variant |
| Typed pointer or view | Decoded target | Null, void and function pointers are refused. A pointer back to a value being decoded gives `cycle`. |
| `Option`, `Result`, other payload enums, `Box<T>` | Unsupported | DWARF supplies size without fields |
| `Map` and `Set` | Unsupported | Fields exist, but the decoder cannot reliably distinguish removed entries |

## Limits inside a value

The decoder starts at depth zero and refuses values deeper than eight. `run` defaults to 32 items per sequence and 512 bytes per string. A shortened result carries its full length. Increase [the CLI limits](../cli/#run) when the prefix is too short.

A local missing from DWARF has no row at all. An unavailable value with a known name can instead have an `unsupported` reason. See [how decoding works](../../concepts/decoding/) and [guard checks](../../concepts/guard/).
