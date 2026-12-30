---
title: Installation
description: Check GDB and Python, then install from PyPI, Homebrew or Scoop, or run from a clone.
---

Version 0.1.1 is on PyPI, Homebrew and Scoop. Run from a checkout for the shortest path to the example programs.

## Check prerequisites

For local debugging use **Linux x86_64 or arm64**, **Python 3.10+** and **GDB built with Python**. To compile the fixtures, install [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25), Clang 16 or newer and lld. Put the tools on your `PATH`.

Run these checks in a shell.

```sh
python3 --version
gdb --version
gdb -nx -q -batch -ex 'python import sys; print(sys.version)'
blood --version
clang --version
ld.lld --version
```

The third command must print a Python version. GDB embeds its own interpreter. Installing Python in a virtual environment cannot add Python support to GDB. See [missing Python support](../guides/troubleshooting/#gdb-left-no-report) if it fails.

## From PyPI

The [package](https://pypi.org/project/stopframe/) has no dependencies. In an active virtual environment, run the following.

```sh
python3 -m pip install stopframe
stopframe --version
```

Outside one, `pipx install stopframe` or `uv tool install stopframe` puts the command on your `PATH`.

## With Homebrew

The [tap](https://github.com/dass-blood/homebrew-tap) covers macOS and Linux on x86_64 and arm64. It brings its own Python. Install GDB separately.

```sh
brew install dass-blood/tap/stopframe
stopframe --version
```

## With Scoop

On Windows, add the [bucket](https://github.com/dass-blood/scoop-bucket) once, then install.

```powershell
scoop bucket add dass-blood https://github.com/dass-blood/scoop-bucket
scoop install stopframe
stopframe --version
```

Debugging needs Linux. See [platform support](../compatibility/platforms/) for what works on macOS and Windows.

## From source

In an empty directory with Git installed, clone the repository. Add the launcher to the current shell.

```sh
git clone https://github.com/dass-blood/stopframe
cd stopframe
export PATH="$PWD/bin:$PATH"
stopframe --version
```

Expected output for this checkout

```text
stopframe 0.1.1
```

There are no third-party Python runtime dependencies. Keep the launcher beside the package. Close the shell to undo the `PATH` change.

## Install a checkout or a wheel

To install a checkout into a dedicated environment, start in the repository root with Python's `venv` and pip available.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install .
stopframe --version
```

To use a wheel from [Releases](https://github.com/dass-blood/stopframe/releases), download the wheel for the tag you want. In a directory containing just that wheel, with the environment active, run the following.

```sh
python3 -m pip install ./stopframe-*.whl
stopframe --version
```

Check the printed version against the tag. Run `deactivate` when finished.

## Unpack a standalone archive

The [archive builder](https://github.com/dass-blood/stopframe/blob/main/tools/archive.py) bundles the launcher and Python files in a directory. GDB must be able to source the scripts from disk. Keep the whole directory together. You still need Python and GDB.

For example, after downloading the Linux x86_64 archive for v0.1.1 from [Releases](https://github.com/dass-blood/stopframe/releases/tag/v0.1.1), run these commands in the download directory. For arm64, replace `x86_64` with `arm64`.

```sh
tar -xzf stopframe-0.1.1-linux-x86_64.tar.gz
export PATH="$PWD/stopframe-0.1.1-linux-x86_64/bin:$PATH"
stopframe --version
```

The archive omits fixtures. Clone the source to follow the [five-minute quick start](../quickstart/).
