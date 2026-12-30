"""Memory layouts of Blood runtime values, keyed by compiler version.

Nothing here imports gdb, so the encodings can be tested on plain bytes.

Blood's DWARF says only "blood" as producer, with no version. The std runtime
symbols do carry a content hash (blood$std.rt.str_free_val$<hash>), and that is
what ties a binary to a row in LAYOUTS.
"""

import re
import struct

MASK64 = (1 << 64) - 1

LAYOUTS = {
    "0.0.25": {
        "fingerprints": {
            "str_free_val": "a33ad74bf3df0b1d99e95b1e8d6d1070",
            "buf_free_bytes": "651ef464213c4dc5f4181db992a69024",
        },
        "str_size": 24,
        # cap word of a str, read as unsigned:
        #   0                      static text, or empty
        #   1 ..< 2^63             heap block owned by this str
        #   0x80.. ..< 0xa0..      inline text, length in the low 5 bits of the top byte
        #   0xb000000000000000     borrowed view of someone else's text
        "str_inline_tags": (0x80, 0xA0),
        "str_inline_max": 23,
        "str_borrowed_cap": 0xB000000000000000,
        "buf_fields": {"ptr": 0, "len": 8, "cap": 16},
        # From here up the cap word of a buf is a runtime sentinel, not a size.
        "buf_cap_limit": 1 << 48,
        # Longest free list the runtime keeps per thread and size class.
        "freelist_max": 256,
        "traps": (
            "arena_out_of_memory",
            "assertion_failed",
            "bounds",
            "bounds_check",
            "buffer_copy_budget_exceeded",
            "callback_off_thread",
            "change_under_view",
            "deadlock",
            "division_by_zero",
            "double_free",
            "empty_read",
            "ensures_violation",
            "heap_budget_exceeded",
            "host_depth_limit",
            "host_memory_limit",
            "host_step_limit",
            "integer_overflow",
            "requires_violation",
            "shift_out_of_bounds",
            "step_budget_exceeded",
            "use_after_free",
            "utf8_boundary",
        ),
    },
}

DEFAULT = "0.0.25"
TRAP_PREFIX = "__blood_trap_"

_FINGERPRINT = re.compile(rb"blood\$std\.rt\.(str_free_val|buf_free_bytes)\$([0-9a-f]{32})\0")
_LONGEST = 128  # more than any match of the above
_CHUNK = 1 << 20


def identify(data):
    """Return (version, how) for the bytes of a binary.

    how is "fingerprint" when a known runtime was found, "unknown" when the
    runtime is there but its hashes match no row, "absent" when there is no
    Blood runtime symbol at all (stripped, or not a Blood program).
    """
    return _match(_digests(data))


def identify_file(path):
    """identify() for a file, without holding all of it in memory."""
    found = set()
    tail = b""
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            data = tail + chunk
            found |= _digests(data)
            # A symbol cut in two is whole in the next round.
            tail = data[-_LONGEST:]
    return _match(found)


def _digests(data):
    """The (symbol, hash) pairs in some bytes."""
    return {(m.group(1).decode(), m.group(2).decode()) for m in _FINGERPRINT.finditer(data)}


def _match(found):
    if not found:
        return None, "absent"
    for version, layout in LAYOUTS.items():
        want = layout["fingerprints"]
        # Every hash has to agree: one that does not means a second runtime.
        if all(want[name] == digest for name, digest in found):
            return version, "fingerprint"
    return None, "unknown"


class BadLayout(Exception):
    """The bytes do not follow the layout, so there is no value to show."""


def split_str(raw, layout):
    """Classify the 24 bytes of a str.

    Returns (kind, inline_bytes, ptr, length, cap) with kind one of "inline",
    "static", "heap" or "borrowed". inline_bytes is set only for "inline".
    """
    if len(raw) != layout["str_size"]:
        raise BadLayout("str is %d bytes, expected %d" % (len(raw), layout["str_size"]))
    ptr, length, cap = struct.unpack("<QQQ", raw)
    if cap == 0:
        return "static", None, ptr, length, cap
    if cap < 1 << 63:
        if cap < length:
            raise BadLayout("str has len %d but cap %d" % (length, cap))
        return "heap", None, ptr, length, cap
    low, high = layout["str_inline_tags"]
    tag = cap >> 56
    if low <= tag < high:
        n = tag & 0x1F
        if n > layout["str_inline_max"]:
            raise BadLayout("inline str claims %d bytes" % n)
        return "inline", raw[:n], None, n, cap
    if cap == layout["str_borrowed_cap"]:
        return "borrowed", None, ptr, length, cap
    raise BadLayout("unknown str tag 0x%016x" % cap)


def freelist_next(ptr, word0):
    """Undo the runtime's free-list link encoding (next ^ (address >> 12))."""
    return (word0 ^ (ptr >> 12)) & MASK64
