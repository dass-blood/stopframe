"""Builds the Blood fixtures once per test process and runs stopframe on them."""

import atexit
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
sys.path.insert(0, ROOT)
STOPFRAME = [sys.executable, os.path.join(ROOT, "bin", "stopframe")]
BLOOD = os.environ.get("BLOOD") or shutil.which("blood")

# Most tests debug a real program. Without the tools for that they are skipped;
# STOPFRAME_FULL=1 runs them regardless, so CI cannot pass by skipping.
needs_gdb = unittest.skipUnless(
    os.environ.get("STOPFRAME_FULL")
    or (sys.platform == "linux" and BLOOD and shutil.which("gdb")),
    "needs Linux, gdb and blood")

BUILD_ATTEMPTS = 4
BUILD_TIMEOUT = 30
_build_dir = None


def _build(name):
    """Build one fixture, trying again if the compiler crashes or hangs.

    Blood 0.0.25 does that now and then on arm64 Linux, sometimes several times
    in a row with the same cache. Only the transient shard error is retryable on a normal exit.
    """
    for attempt in range(BUILD_ATTEMPTS):
        # Parallel builds also share object shards unless their caches are isolated.
        store = os.path.join(_build_dir, "%s.store%d" % (name, attempt))
        env = dict(os.environ)
        env["XDG_CACHE_HOME"] = os.path.join(_build_dir, "%s.cache%d" % (name, attempt))
        try:
            done = subprocess.run(
                [BLOOD, "--db", store, "build", name + ".main",
                 "--dev", "--symbols", "-o", os.path.join(_build_dir, name)],
                cwd=FIXTURES, env=env, capture_output=True, text=True, timeout=BUILD_TIMEOUT)
        except subprocess.TimeoutExpired:
            problem = "hung for %d seconds" % BUILD_TIMEOUT
        else:
            if done.returncode == 0:
                return
            problem = "exited %d:\n%s%s" % (done.returncode, done.stdout, done.stderr)
            if done.returncode > 0 and "object changed under the build during compile (shards)" not in problem:
                break
        print("blood build %s %s" % (name, problem), file=sys.stderr)
    raise RuntimeError("building %s failed: blood %s" % (name, problem))


def binary(name):
    global _build_dir
    if _build_dir is None:
        if BLOOD is None:
            raise RuntimeError("blood not found: put it on PATH or set BLOOD")
        _build_dir = tempfile.mkdtemp(prefix="stopframe-tests-")
        atexit.register(shutil.rmtree, _build_dir, ignore_errors=True)
        names = [f[:-6] for f in os.listdir(FIXTURES) if f.endswith(".blood") and f != "package.blood"]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(_build, names))
    return os.path.join(_build_dir, name)


def scratch(name):
    """A path for a derived binary next to the built fixtures."""
    binary(name)
    return os.path.join(_build_dir, name + ".derived")


def line(fixture, text):
    """Number of the only line containing text."""
    with open(os.path.join(FIXTURES, fixture + ".blood")) as f:
        found = [i for i, content in enumerate(f, 1) if text in content]
    if len(found) != 1:
        raise AssertionError("%r is on lines %s of %s" % (text, found, fixture))
    return found[0]


def cli(*args, **kwargs):
    return subprocess.run(STOPFRAME + list(args), capture_output=True, text=True, timeout=60, **kwargs)


def environ(**changes):
    return dict(os.environ, **changes)


def unknown_runtime(name):
    """A copy of a fixture whose runtime hash is not in the layout table."""
    path = scratch(name) + "-unknown"
    with open(binary(name), "rb") as f:
        data = f.read()
    known = b"str_free_val$a33ad74bf3df0b1d"
    if known not in data:
        raise AssertionError("%s has no runtime hash" % name)
    with open(path, "wb") as f:
        f.write(data.replace(known, b"str_free_val$" + b"0" * 16))
    shutil.copymode(binary(name), path)
    return path


def compiled(name, source):
    """A C program with debug info, for what Blood itself does not produce."""
    path = os.path.join(os.path.dirname(scratch("values")), name)
    with open(path + ".c", "w") as f:
        f.write(source)
    subprocess.run(["cc", "-g", "-O0", path + ".c", "-o", path], check=True)
    return path


def wrapped_gdb(name, *options):
    """GDB with more options in front, for STOPFRAME_GDB."""
    path = scratch("values") + "-" + name
    with open(path, "w") as f:
        f.write('#!/bin/sh\nexec gdb %s "$@"\n' % shlex.join(options))
    os.chmod(path, 0o755)
    return path


def other_stopframe():
    """A directory with an unrelated package of the same name, for PYTHONPATH."""
    path = scratch("other_stopframe")
    os.makedirs(os.path.join(path, "stopframe"), exist_ok=True)
    with open(os.path.join(path, "stopframe", "__init__.py"), "w") as f:
        f.write("raise RuntimeError('wrong package')\n")
    return path


def report(path, *options, args=(), **kwargs):
    done = cli("run", path, "--json", *options, "--", *args, **kwargs)
    if done.returncode:
        raise AssertionError("stopframe exited %d: %s" % (done.returncode, done.stderr))
    return json.loads(done.stdout)


def stop_at(fixture, text, *options):
    where = "%s.blood:%d" % (fixture, line(fixture, text))
    return report(binary(fixture), "--break", where, *options)


def values(result, frame=0):
    return {v["name"]: v["value"] for v in result["frames"][frame]["locals"]}
