"""GDB pretty-printers for Blood values.

    (gdb) source /path/to/stopframe/gdb_init.py

They only act on objfiles that contain a Blood runtime.
"""

import gdb

from . import decode, layouts

_versions = {}
_forced = None
_memory = None  # (pid, Memory)


def _forget_memory(_event=None):
    global _memory
    _memory = None


def _forget_versions(event):
    """Look at a file again when it is loaded, as it may have been rebuilt."""
    loaded = getattr(event, "new_objfile", None)
    if loaded is None:
        _versions.clear()
    else:
        _versions.pop(loaded.filename, None)


def _objfile_layout(filename):
    """The layout for a file, None for an unknown runtime, False if not Blood."""
    if filename not in _versions:
        try:
            version, how = layouts.identify_file(filename)
        except OSError:
            version, how = None, "absent"
        if how == "absent":
            _versions[filename] = False
        else:
            version = _forced or version
            _versions[filename] = layouts.LAYOUTS[version] if version else None
    return _versions[filename]


def _decoder(layout):
    global _memory
    pid = gdb.selected_inferior().pid
    if _memory is None or _memory[0] != pid:
        _memory = pid, decode.process_memory(layout or layouts.LAYOUTS[layouts.DEFAULT])
    limit = gdb.parameter("print elements") or 1 << 20
    return decode.Decoder(layout, _memory[1], max_items=limit, max_bytes=limit)


class _Note:
    """Prints a reason in place of a value."""

    def __init__(self, reason):
        self.reason = reason

    def to_string(self):
        return "<unsupported: %s>" % self.reason


class _Text:
    def __init__(self, text, suffix=""):
        self.text = text
        self.suffix = suffix

    def to_string(self):
        return '"%s"%s' % (_escape(self.text), self.suffix)


class _Sequence:
    def __init__(self, label, ptr, length):
        self.label = label
        self.ptr = ptr
        self.length = length

    def to_string(self):
        return self.label

    def children(self):
        # GDB stops asking once it reaches "print elements".
        for i in range(self.length):
            yield "[%d]" % i, (self.ptr + i).dereference()

    def display_hint(self):
        return "array"


def _escape(text):
    out = []
    for c in text:
        if c in '"\\':
            out.append("\\" + c)
        elif c == "\n":
            out.append("\\n")
        elif c == "\t":
            out.append("\\t")
        elif c.isprintable():
            out.append(c)
        else:
            out.append("\\u{%x}" % ord(c))
    return "".join(out)


def lookup(value):
    t = value.type.strip_typedefs()
    if not decode.is_struct(t):
        return None
    text = decode.is_text(t)
    sequence = decode.is_vec(t) or decode.is_buf(t) or decode.is_span(t)
    if not (text or sequence or decode.is_table(t) or decode.is_opaque(t)):
        return None
    owner = t.objfile or gdb.current_progspace()
    layout = _objfile_layout(owner.filename) if owner.filename else False
    if layout is False:
        return None
    decoder = _decoder(layout)
    try:
        if value.is_optimized_out:
            return None
        if text:
            data, length, moved = decoder.text_bytes(value)
            suffix = " (empty or moved)" if moved else "..." if length > len(data) else ""
            return _Text(decode.utf8(data, length > len(data)), suffix)
        if sequence:
            ptr, length, moved = decoder.sequence(value)
            label = "%s len=%d" % (t.name, length)
            return _Sequence(label + (" (empty or moved)" if moved else ""), ptr, length)
        if decode.is_table(t):
            return _Note("hash tables are not decoded")
        return _Note("%s is opaque in DWARF" % t.name)
    except (decode.Unsupported, layouts.BadLayout, gdb.error) as e:
        return _Note(str(e))


lookup.name = "stopframe"
lookup.enabled = True


def register(layout=None):
    """Install the printers. layout forces a version for unrecognised runtimes."""
    global _forced
    if layout is not None and layout not in layouts.LAYOUTS:
        raise gdb.GdbError("stopframe: no layout for Blood %s" % layout)
    _forced = layout
    _versions.clear()
    _forget_memory()
    if lookup not in gdb.pretty_printers:
        gdb.pretty_printers.insert(0, lookup)
        for event in (gdb.events.stop, gdb.events.cont, gdb.events.memory_changed, gdb.events.exited):
            event.connect(_forget_memory)
        for event in (gdb.events.new_objfile, gdb.events.clear_objfiles):
            event.connect(_forget_versions)
