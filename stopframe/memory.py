"""Decides whether a heap block a variable points at is still allocated.

Blood drops an owner right after its last use, but DWARF keeps the variable in
scope until the end of its block. The pointer left behind is stale, and reading
it gives you whatever the allocator put there. So every owned pointer is
checked before it is followed.

With BLOOD_RT_GUARD=1 the runtime puts each block at the end of its own pages,
follows it with an inaccessible page, and makes the block's pages inaccessible
when it is freed. The page map then answers the question. Without the guard we
can only recognise blocks still sitting on a free list.
"""

import struct

from . import layouts

PAGE = 4096
# Largest gap the guard allocator leaves between a block and its guard page.
GUARD_SLACK = 128

LIVE = "live"
FREED = "freed"
UNVERIFIED = "unverified"
UNMAPPED = "unmapped"


def parse_maps(text):
    """Turn /proc/PID/maps into sorted (start, end, perms) rows."""
    rows = []
    for line in text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 2:
            continue
        lo, hi = parts[0].split("-")
        rows.append((int(lo, 16), int(hi, 16), parts[1]))
    rows.sort()
    return rows


class Memory:
    """read(address, size) -> bytes, raising on failure; maps may be None."""

    def __init__(self, read, maps, layout):
        self._read = read
        self.maps = maps
        self.layout = layout

    def _index(self, addr):
        lo, hi = 0, len(self.maps)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.maps[mid][1] <= addr:
                lo = mid + 1
            else:
                hi = mid
        if lo < len(self.maps) and self.maps[lo][0] <= addr:
            return lo
        return None

    def span(self, addr, size):
        """State of a borrowed range: readable all the way through, or not."""
        if self.maps is None:
            return UNVERIFIED
        end = addr + max(size, 1)
        while addr < end:
            i = self._index(addr)
            if i is None:
                return UNMAPPED
            if "r" not in self.maps[i][2]:
                return FREED
            addr = self.maps[i][1]
        return LIVE

    def block(self, addr, size):
        """State of a heap block of at least `size` bytes starting at addr."""
        state = self.span(addr, size)
        if state in (FREED, UNMAPPED):
            return state
        if state == LIVE and self._guarded(addr, size):
            return LIVE
        if self._on_freelist(addr):
            return FREED
        return UNVERIFIED

    def _guarded(self, addr, size):
        i = self._index(addr + max(size, 1) - 1)
        _, end, perms = self.maps[i]
        # Read-only parts of a program can have such a gap after them too.
        if "w" not in perms:
            return False
        if end - (addr + size) > GUARD_SLACK or i + 1 >= len(self.maps):
            return False
        start, _, perms = self.maps[i + 1]
        return start == end and perms.startswith("---")

    def _on_freelist(self, addr):
        # A free block holds {encoded next, depth}; the block it links to has
        # depth - 1, and the last one has depth 1 and no next.
        depth = None
        while True:
            try:
                word0, count = struct.unpack("<QQ", self._read(addr, 16))
            except Exception:
                return False
            if not 1 <= count <= self.layout["freelist_max"]:
                return False
            if depth is not None and count != depth - 1:
                return False
            nxt = layouts.freelist_next(addr, word0)
            if count == 1:
                return nxt == 0
            if nxt == 0 or nxt % 8:
                return False
            addr, depth = nxt, count

    def read(self, addr, size):
        return self._read(addr, size) if size else b""
