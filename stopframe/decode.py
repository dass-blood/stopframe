"""Turns gdb.Value objects from a Blood program into plain data.

Every value comes back as something json.dumps accepts. Whatever cannot be
decoded with certainty comes back as {"unsupported": reason, "type": name}.
"""

import math

import gdb

from . import layouts, memory

INTS = ("u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64", "usize", "isize")
FLOATS = ("f16", "f32", "f64")


class Unsupported(Exception):
    pass


def unsupported(reason, type_name):
    return {"unsupported": reason, "type": type_name}


def type_name(t):
    if t.name:
        return t.name
    t = t.strip_typedefs()
    if t.code == gdb.TYPE_CODE_PTR:
        return "view " + type_name(t.target())
    if t.code == gdb.TYPE_CODE_ARRAY:
        low, high = t.range()
        return "[%s; %d]" % (type_name(t.target()), high - low + 1)
    if t.code == gdb.TYPE_CODE_STRUCT and t.sizeof == 0:
        return "()"
    return str(t)


def field_names(t):
    return [f.name for f in t.fields()]


def is_struct(t):
    return t.code == gdb.TYPE_CODE_STRUCT


def is_str(t):
    return is_struct(t) and t.name == "str" and not t.fields()


def is_buf(t):
    return is_struct(t) and t.name == "buf" and field_names(t) == ["ptr", "len", "cap"]


def is_vec(t):
    return (
        is_struct(t)
        and (t.name or "").startswith("Vec_")
        and field_names(t) == ["items"]
        and is_buf(t.fields()[0].type.strip_typedefs())
    )


def is_span(t):
    """A borrowed {ptr, len}: "slice" for [T], "view" for view str."""
    return is_struct(t) and t.name in ("slice", "view") and field_names(t) == ["ptr", "len"]


def is_text(t):
    """str, or the {ptr to u8, len} that view str compiles to."""
    if is_str(t):
        return True
    return is_span(t) and t.name == "view" and type_name(t.fields()[0].type.target()) == "u8"


def is_table(t):
    return (
        is_struct(t)
        and (t.name or "").startswith(("Map_", "Set_"))
        and "growth_left" in field_names(t)
    )


def is_opaque(t):
    return is_struct(t) and not t.fields() and t.sizeof > 0 and t.name != "str"


def raw_bytes(value):
    if hasattr(value, "bytes"):  # GDB 15 and later
        return bytes(value.bytes)
    if value.address is None:
        raise Unsupported("value is not in memory")
    size = value.type.sizeof
    return bytes(gdb.selected_inferior().read_memory(int(value.address), size))


def process_memory(layout):
    """Memory for the selected inferior, with its page map if it is local."""
    inferior = gdb.selected_inferior()
    maps = None
    try:
        if inferior.connection is not None and inferior.connection.type == "native":
            # The paths in it are bytes in no particular encoding, and not needed.
            with open("/proc/%d/maps" % inferior.pid, encoding="ascii", errors="replace") as f:
                maps = memory.parse_maps(f.read())
    except OSError:
        pass
    return memory.Memory(lambda a, n: bytes(inferior.read_memory(a, n)), maps, layout)


class Decoder:
    """layout is None when the binary's runtime version is not recognised.

    require_guard refuses heap blocks that cannot be proven live; it is on
    when stopframe started the program with the guard allocator.
    """

    def __init__(self, layout, mem, require_guard=False, max_items=32, max_bytes=512, max_depth=8):
        self.layout = layout
        self.mem = mem
        self.require_guard = require_guard
        self.max_items = max_items
        self.max_bytes = max_bytes
        self.max_depth = max_depth
        self.unverified = 0
        self._following = set()  # (address, type) of each pointer above the current value

    def decode(self, value, depth=0):
        name = "?"
        try:
            t = value.type.strip_typedefs()
            name = type_name(value.type)
            if value.is_optimized_out:
                raise Unsupported("optimized out")
            return self._decode(value, t, depth)
        except Unsupported as e:
            return unsupported(str(e), name)
        except layouts.BadLayout as e:
            return unsupported(str(e), name)
        except gdb.MemoryError as e:
            return unsupported("unreadable memory: %s" % e, name)
        except gdb.error as e:
            return unsupported(str(e), name)

    def _decode(self, value, t, depth):
        if depth > self.max_depth:
            raise Unsupported("nested too deeply")
        code = t.code
        if code == gdb.TYPE_CODE_BOOL:
            byte = raw_bytes(value)[0]
            if byte > 1:
                raise Unsupported("bool holds byte 0x%02x" % byte)
            return byte == 1
        if code == gdb.TYPE_CODE_INT and t.name in INTS:
            return int(value)
        if code in (gdb.TYPE_CODE_CHAR, gdb.TYPE_CODE_INT) and t.name == "char":
            return character(int(value), t.sizeof)
        if code == gdb.TYPE_CODE_FLT and t.name in FLOATS:
            number = float(value)
            # JSON has no spelling for these.
            return number if math.isfinite(number) else {"float": str(number)}
        if code == gdb.TYPE_CODE_ENUM:
            number = int(value)
            for f in t.fields():
                if f.enumval == number:
                    return f.name
            raise Unsupported("tag %d names no variant" % number)
        if code == gdb.TYPE_CODE_ARRAY:
            low, high = t.range()
            return self._items(high - low + 1, lambda i: value[low + i], depth)
        if code == gdb.TYPE_CODE_PTR:
            return self._pointee(value, t, depth)
        if is_struct(t):
            return self._struct(value, t, depth)
        raise Unsupported("no decoder for this type")

    def _struct(self, value, t, depth):
        if is_text(t):
            return self.text(value)
        if is_vec(t) or is_buf(t) or is_span(t):
            ptr, length, moved = self.sequence(value)
            out = self._items(length, lambda i: (ptr + i).dereference(), depth)
            return {"items": out, "len": 0, "maybe_moved": True} if moved else out
        if is_table(t):
            raise Unsupported("hash tables are not decoded")
        if is_opaque(t):
            raise Unsupported("opaque in DWARF (%d bytes, no fields)" % t.sizeof)
        fields = t.fields()
        if t.name == "tuple":
            return [self.decode(value[f], depth + 1) for f in fields]
        return {f.name: self.decode(value[f], depth + 1) for f in fields}

    def _pointee(self, value, t, depth):
        target = t.target().strip_typedefs()
        if target.code in (gdb.TYPE_CODE_FUNC, gdb.TYPE_CODE_VOID):
            raise Unsupported("raw pointer")
        addr = int(value)
        if addr == 0:
            raise Unsupported("null pointer")
        if target.sizeof:  # nothing is read otherwise, and the address may be made up
            self._need_readable(addr, target.sizeof)
        key = addr, type_name(target)
        if key in self._following:
            raise Unsupported("cycle")
        self._following.add(key)
        try:
            return self.decode(value.dereference(), depth + 1)
        finally:
            self._following.remove(key)

    def _items(self, length, get, depth):
        shown = [self.decode(get(i), depth + 1) for i in range(min(length, self.max_items))]
        if length > len(shown):
            return {"items": shown, "len": length, "truncated": True}
        return shown

    def _need_layout(self):
        if self.layout is None:
            raise Unsupported("unrecognised Blood runtime version")
        return self.layout

    def _need_readable(self, addr, size):
        state = self.mem.span(addr, size)
        if state == memory.FREED:
            raise Unsupported("dropped: its memory has been freed")
        if state == memory.UNMAPPED:
            raise Unsupported("points at unmapped memory")

    def _need_block(self, addr, size):
        state = self.mem.block(addr, size)
        if state == memory.FREED:
            raise Unsupported("dropped: its memory has been freed")
        if state == memory.UNMAPPED:
            raise Unsupported("points at unmapped memory")
        if state == memory.UNVERIFIED:
            if self.require_guard:
                raise Unsupported("heap block is outside the guard heap, so it may be stale")
            self.unverified += 1

    def sequence(self, value):
        """(element pointer, length, maybe_moved) of a Vec, buf, slice or view."""
        layout = self._need_layout()
        t = value.type.strip_typedefs()
        if is_vec(t):
            value = value["items"]
            t = value.type.strip_typedefs()
        ptr = value["ptr"]
        if ptr.is_optimized_out or value["len"].is_optimized_out:
            raise Unsupported("optimized out")
        addr, length = int(ptr), int(value["len"])
        size = ptr.type.strip_typedefs().target().sizeof
        if length and not size:
            raise Unsupported("%d elements of size zero" % length)
        if is_span(t):
            if length:
                self._need_readable(addr, length * size)
            return ptr, length, False
        for f in t.fields():
            if f.bitpos != layout["buf_fields"][f.name] * 8:
                raise Unsupported("buf fields are not where this version puts them")
        cap = int(value["cap"])
        if cap >= layout["buf_cap_limit"]:
            raise Unsupported("buf has sentinel capacity 0x%x" % cap)
        if cap == 0:
            if length:
                self._need_readable(addr, length * size)
            return ptr, length, addr == 0 and length == 0
        if cap < length:
            raise Unsupported("buf has len %d but cap %d" % (length, cap))
        self._need_block(addr, cap * size)
        return ptr, length, False

    def text_bytes(self, value):
        """(bytes shown, full length, maybe_moved) of a str or view str."""
        layout = self._need_layout()
        t = value.type.strip_typedefs()
        if is_span(t):
            ptr, length, _ = self.sequence(value)
            return self.mem.read(int(ptr), min(length, self.max_bytes)), length, False
        kind, inline, addr, length, cap = layouts.split_str(raw_bytes(value), layout)
        if kind == "inline":
            return inline[:self.max_bytes], length, False
        if kind == "heap":
            self._need_block(addr, cap)
        elif length:
            self._need_readable(addr, length)
        shown = self.mem.read(addr, min(length, self.max_bytes))
        return shown, length, kind == "static" and addr == 0 and length == 0

    def text(self, value):
        data, length, moved = self.text_bytes(value)
        text = utf8(data, length > len(data))
        if moved:
            return {"text": text, "len": 0, "maybe_moved": True}
        if length > len(data):
            return {"text": text, "len": length, "truncated": True}
        return text


def character(number, size):
    """One byte of ASCII or a code point, whichever fits the size."""
    number &= (1 << 8 * size) - 1
    if number > (0x10FFFF if size > 1 else 0x7F) or 0xD800 <= number < 0xE000:
        raise Unsupported("char holds 0x%x" % number)
    return chr(number)


def utf8(data, cut):
    """Decode text, forgiving a character split by our own length limit."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        if cut and e.reason == "unexpected end of data":
            return data[: e.start].decode("utf-8")
        raise Unsupported("not UTF-8: %s" % data[:32].hex()) from None
