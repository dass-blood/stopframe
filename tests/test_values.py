"""What breakpoints show: right values, or an explicit refusal."""

import shutil
import unittest
from concurrent.futures import ThreadPoolExecutor

from support import binary, compiled, line, needs_gdb, report, stop_at, unknown_runtime, values

FREED = "dropped: its memory has been freed"


@needs_gdb
class Values(unittest.TestCase):
    def assertUnsupported(self, value, reason):
        self.assertIsInstance(value, dict)
        self.assertIn(reason, value.get("unsupported", "(decoded: %r)" % value))

    def test_scalars_strings_structs_and_vecs(self):
        result = stop_at("values", "let t = sum(nums)")
        self.assertEqual(result["status"], "breakpoint")
        self.assertEqual(result["warnings"], [])
        got = values(result)
        self.assertUnsupported(got.pop("maybe"), "opaque in DWARF")
        self.assertUnsupported(got.pop("status"), "opaque in DWARF")
        self.assertEqual(got, {
            "n": 5,
            "seed": "seed",
            "small": "hello",
            "edge": "12345678901234567890123",
            "long": "seed-this string is long enough to live on the heap",
            "count": -42,
            "big": 18000000000000000000,
            "ratio": 2.5,
            "ok": True,
            "p": {"x": -3, "y": 4},
            "order": {"id": 5, "sku": "ABC-1", "at": {"x": 1, "y": 2}, "paid": True},
            "nums": [10, 20, 30],
            "words": ["one", "a rather longer word that will not fit inline"],
        })

    def test_nested_and_composite_types(self):
        result = stop_at("shapes", "let got = slices(")
        got = values(result)
        self.assertUnsupported(got.pop("boxed"), "opaque in DWARF")
        self.assertUnsupported(got.pop("table"), "hash tables")
        self.assertUnsupported(got.pop("units"), "2 elements of size zero")
        self.assertEqual(got, {
            "n": 3,
            "tup": [3, "tuple text"],
            "arr": [1, 2, 3, 4],
            "empty": "",
            "none": {"items": [], "len": 0, "maybe_moved": True},
            "short": "x3",  # built at run time, stored inline
            "job": {"name": "a job name that is long enough: 3", "mode": "Slow",
                    "tags": ["t3", "u"], "pair": {"a": 1, "b": 0.5}},
            "byte": 65,
            "neg": -5,
            "grid": [[1, 2], [3]],
            "floats": [0.5, -1.25],
            "given": [1, 2, 3, 4],
            "pairs": [{"a": 1, "b": 1.5}, {"a": 2, "b": 2.5}],
        })

    def test_slices_and_views(self):
        got = values(stop_at("shapes", "n + pairs.len()"))
        self.assertEqual(got["xs"], [1, 2, 3, 4])
        self.assertEqual(got["text"], "a job name that is long enough: 3")

    def test_limits(self):
        got = values(stop_at("churn", "end + live.len()", "--max-items", "3"))
        self.assertEqual(got["big"], {"items": [0, 1, 2], "len": 5000, "truncated": True})
        got = values(stop_at("values", "let t = sum(nums)", "--max-bytes", "8"))
        self.assertEqual(got["long"], {"text": "seed-thi", "len": 51, "truncated": True})
        self.assertEqual(got["small"], "hello")
        self.assertEqual(got["edge"], {"text": "12345678", "len": 23, "truncated": True})

    def test_names_declared_again(self):
        def marks(text):
            found = stop_at("shadow", text)["frames"][0]["locals"]
            return [(v["name"], v["value"], v.get("shadowed", False)) for v in found
                    if v["name"] in ("n", "count")]

        self.assertEqual(marks("let n = n + 100"), [("n", 5, False)])
        self.assertEqual(marks("sum += count"), [("n", 5, True), ("n", 105, False), ("count", 1, True),
                                                 ("count", 106, True), ("count", 9, False)])
        self.assertEqual(marks("let late = sum"), [("n", 5, True), ("n", 105, False), ("count", 1, True),
                                                   ("count", 106, False)])


@needs_gdb
@unittest.skipUnless(shutil.which("cc"), "needs a C compiler")
class Pointers(unittest.TestCase):
    def test_cycles_end_at_once(self):
        path = compiled("cycle", """
            struct node { struct node *next[6]; };
            static int stop(struct node *ring) { return ring != 0; }
            int main(void) {
                struct node a, b;
                for (int i = 0; i < 6; i++) { a.next[i] = &b; b.next[i] = &a; }
                return stop(&a);
            }
        """)
        cycle = {"unsupported": "cycle", "type": "view node"}
        got = values(report(path, "--break", "cycle.c:3"))
        self.assertEqual(got["ring"], {"next": [{"next": [cycle] * 6}] * 6})

    def test_same_target_twice_is_not_a_cycle(self):
        path = compiled("twice", """
            struct leaf { _Bool ok; };
            struct pair { struct leaf *a, *b; };
            static int stop(struct pair *p) { return p != 0; }
            int main(void) {
                struct leaf l = { 1 };
                struct pair p = { &l, &l };
                return stop(&p);
            }
        """)
        got = values(report(path, "--break", "twice.c:4"))
        self.assertEqual(got["p"], {"a": {"ok": True}, "b": {"ok": True}})

    def test_target_without_a_size(self):
        path = compiled("empty", """
            struct nothing {};
            static int stop(struct nothing *made_up) { return made_up != 0; }
            int main(void) { return stop((struct nothing *) 8); }
        """)
        self.assertEqual(values(report(path, "--break", "empty.c:3"))["made_up"], {})


@needs_gdb
class StaleValues(unittest.TestCase):
    """Blood frees an owner after its last use; DWARF still lists the name."""

    assertUnsupported = Values.assertUnsupported

    def test_dropped_after_last_use(self):
        for options in ((), ("--no-guard",)):
            with self.subTest(options):
                got = values(stop_at("values", "let extra = match maybe", *options))
                for name in ("long", "nums", "words"):
                    self.assertUnsupported(got[name], FREED)
                self.assertEqual((got["small"], got["t"]), ("hello", 60))

    def test_freed_block_stays_recognised_after_many_allocations(self):
        got = values(stop_at("churn", "end + live.len()"))
        self.assertUnsupported(got["stale"], FREED)
        self.assertUnsupported(got["bytes"], FREED)
        self.assertEqual(got["live"], [7, 8, 9])

    def test_moved_values(self):
        got = values(stop_at("moves", "e + other.id"))
        self.assertUnsupported(got["long"], FREED)
        self.assertUnsupported(got["tag"]["seen"], FREED)
        self.assertEqual(got["tag"]["id"], 41)
        got = values(stop_at("shapes", "let t = got + moved"))
        self.assertEqual(got["given"], {"items": [], "len": 0, "maybe_moved": True})

    def test_no_guard_warns_about_what_it_cannot_prove(self):
        result = stop_at("values", "let t = sum(nums)", "--no-guard")
        self.assertEqual(result["heap_check"], "freelist")
        self.assertEqual(values(result)["nums"], [10, 20, 30])
        self.assertTrue(any("may be stale" in w for w in result["warnings"]))

    def test_every_line_shows_the_true_value_or_a_refusal(self):
        truth = {
            "long": "seed-this string is long enough to live on the heap",
            "nums": [10, 20, 30],
            "words": ["one", "a rather longer word that will not fit inline"],
            "edge": "12345678901234567890123",
            "count": -42,
            "t": 60,
            "used": 141,
        }
        path = binary("values")
        numbers = range(line("values", 'let small = "hello"'), line("values", "return used + extra") + 1)
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda n: report(path, "--break", "values.blood:%d" % n), numbers))
        for number, result in zip(numbers, results):
            for name, value in values(result).items():
                if name in truth and value != truth[name]:
                    with self.subTest(line=number, name=name):
                        self.assertUnsupported(value, FREED)


@needs_gdb
class UnknownRuntime(unittest.TestCase):
    def test_strings_are_refused_until_a_layout_is_forced(self):
        path = unknown_runtime("values")
        where = ["--break", "values.blood:%d" % line("values", "let t = sum(nums)")]

        result = report(path, *where)
        got = values(result)
        self.assertEqual(result["layout"], {"version": None, "match": "unknown"})
        for name in ("small", "long", "nums"):
            Values.assertUnsupported(self, got[name], "unrecognised Blood runtime")
        self.assertEqual((got["count"], got["p"]), (-42, {"x": -3, "y": 4}))

        got = values(report(path, "--layout", "0.0.25", *where))
        self.assertEqual((got["small"], got["nums"]), ("hello", [10, 20, 30]))

    def test_trap_registers_are_not_read_until_a_layout_is_forced(self):
        path = unknown_runtime("bounds")
        self.assertEqual(report(path)["trap"], {"kind": "bounds_check", "symbol": "__blood_trap_bounds"})
        self.assertEqual(report(path, "--layout", "0.0.25")["trap"],
                         {"kind": "bounds_check", "symbol": "__blood_trap_bounds", "index": 7, "len": 3})


if __name__ == "__main__":
    unittest.main()
