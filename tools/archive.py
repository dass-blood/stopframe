#!/usr/bin/env python3
"""Pack and check the release archives.

    tools/archive.py build linux-x86_64     write dist/stopframe-<version>-linux-x86_64.tar.gz
    tools/archive.py check <archive>        unpack it somewhere else and run it

GDB has to source driver.py and gdb_init.py from disk, so this is a plain
directory with a launcher rather than a single-file zipapp.
"""

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from stopframe import __version__  # noqa: E402

TARGETS = ("linux-x86_64", "linux-arm64", "macos-x86_64", "macos-arm64", "windows-x86_64", "windows-arm64")


def contents(windows):
    package = sorted(f for f in os.listdir(os.path.join(ROOT, "stopframe")) if f.endswith(".py"))
    launchers = ["bin/stopframe"] + (["bin/stopframe.cmd"] if windows else [])
    return ["README.md", "LICENSE"] + launchers + ["stopframe/" + f for f in package]


def build(target):
    windows = target.startswith("windows")
    top = "stopframe-%s-%s" % (__version__, target)
    out = os.path.join(ROOT, "dist", top + (".zip" if windows else ".tar.gz"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if windows:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in contents(windows):
                z.write(os.path.join(ROOT, name), "%s/%s" % (top, name))
        return out

    def clean(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o755 if info.name.endswith("bin/stopframe") else 0o644
        return info

    with tarfile.open(out, "w:gz") as t:
        for name in contents(windows):
            t.add(os.path.join(ROOT, name), "%s/%s" % (top, name), filter=clean)
    return out


def inside(path, folder):
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive, or a relative path
        return False


def check(archive):
    windows = archive.endswith(".zip")
    # realpath: macOS and Windows both hand out temp paths that are aliases.
    with tempfile.TemporaryDirectory(prefix="stopframe-archive-") as tmp:
        tmp = os.path.realpath(tmp)
        if windows:
            with zipfile.ZipFile(archive) as z:
                z.extractall(tmp)
        else:
            with tarfile.open(archive) as t:
                t.extractall(tmp, filter="data")
        top, = os.listdir(tmp)
        launcher = os.path.join(tmp, top, "bin", "stopframe.cmd" if windows else "stopframe")

        def run(*args, **kwargs):
            # Away from the checkout, so nothing is imported from there.
            done = subprocess.run([launcher, *args], cwd=tmp, capture_output=True, text=True,
                                  timeout=60, **kwargs)
            if done.returncode:
                sys.exit("stopframe %s exited %d:\n%s" % (" ".join(args), done.returncode, done.stderr))
            return done.stdout

        version = run("--version").strip()
        if version != "stopframe " + __version__:
            sys.exit("unexpected version: %r" % version)
        source = run("gdb-init").splitlines()[0]
        script = source.removeprefix("source ")
        if not (inside(script, tmp) and os.path.isfile(script)):
            sys.exit("gdb-init points outside the archive: %r" % source)
        reply = json.loads(run("mcp", input='{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}\n'))
        if len(reply["result"]["tools"]) != 2:
            sys.exit("unexpected MCP reply: %r" % reply)
    print("ok: %s" % os.path.basename(archive))


def main():
    parser = argparse.ArgumentParser(description="Pack and check the release archives.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build").add_argument("target", choices=TARGETS)
    commands.add_parser("check").add_argument("archive", nargs="+")
    options = parser.parse_args()
    if options.command == "build":
        print(os.path.relpath(build(options.target)))
    else:
        for archive in options.archive:
            check(archive)


if __name__ == "__main__":
    main()
